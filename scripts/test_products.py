"""Exercise a local, signed TUF repository and fake GitHub assets without network access."""
import copy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from securesystemslib.signer import CryptoSigner
from tuf.api import exceptions
from tuf.api.metadata import MetaFile, Metadata, Root, Snapshot, TargetFile, Targets, Timestamp
from tuf.ngclient.fetcher import FetcherInterface

import distribute as d
from products import inventory, targets


def packages(product, version='1.0.0', channel='stable'):
    result = []
    source = 'https://github.com/xxxcess/argos-osint/releases/'
    for os, arch, ext in sorted(targets(product)):
        system = 'apple-darwin' if os == 'macos' else 'unknown-linux-gnu'
        name = f'{product}-{version}-{arch}-{system}.{ext}'
        result.append(dict(product=product, version=version, channel=channel,
                           os=os, arch=arch, format=ext, revision='b' * 40,
                           url=source + 'download/v' + version + '/' + name, bytes=len(name),
                           unpacked_bytes=900, staging_bytes=1200, signature=name,
                           sha256=hashlib.sha256(name.encode()).hexdigest(),
                           minimum_os='14.0' if os == 'macos' else 'glibc 2.39', launcher_min='1.0.0', launcher_max='2.0.0',
                           protocol_min=1, protocol_max=1, schema=1, dependencies=[],
                           notes=source + 'tag/v' + version, rollout='active'))
    return result


def packs(version='2.0.0'):
    packages = []
    for target in (*d.MAC, d.LINUX):
        linux = target == d.LINUX
        host = 'bin/argos-api-host' if linux else 'Contents/MacOS/argos-api-host'
        prefix = ('share/fleetworks/resources/' if linux else 'Contents/Resources/') + 'inbox-qa-pack/'
        manifest = ('share/fleetworks/' if linux else 'Contents/Resources/') + 'fleetworks-manifest.json'
        worker = prefix + 'bin/fleetworks-assistant-bert'
        for product, paths in [('embedded', [host]), ('assistant', [worker, prefix + 'manifest.json', manifest])]:
            files = {p: dict(owner=product, bytes=1, sha256='e'*64, version=version,
                             executable=p in (host, worker)) for p in paths}
            name = f'{product}-{version}-{target}.zip'
            packages.append(dict(product=product, version=version, revision='b'*40, target=target,
                                 signature=name, bytes=len(name), sha256=hashlib.sha256(name.encode()).hexdigest(),
                                 unpacked_bytes=len(files), files=files))
    return dict(format=1, channel='stable', packages=packages)


class InventoryTests(unittest.TestCase):
    def test_per_product(self):
        old = dict(format=3, packages=packages('venture', '3.2.1') + packages('bbk'))
        updated = dict(format=3, packages=packages('venture', '3.2.1') + packages('bbk', '1.1.0'))
        self.assertEqual(set(inventory(updated, 'stable', old)), {'venture', 'bbk'})
        self.assertRaises(ValueError, inventory, old, 'stable', updated)
        self.assertRaises(ValueError, inventory, dict(format=3, packages=packages('bbk')), 'stable', old)
        changed = copy.deepcopy(old)
        changed['packages'][0]['sha256'] = '1' * 64
        self.assertRaises(ValueError, inventory, changed, 'stable', old)
        changed['packages'][0].update(old['packages'][0], rollout='paused')
        inventory(changed, 'stable', old)

    def test_complete_targets_and_dependencies(self):
        venture, bbk = packages('venture'), packages('bbk')
        for item in bbk:
            item['dependencies'] = ['venture']
        inventory(dict(format=3, packages=venture + bbk), 'stable')
        for bad in (bbk + venture, venture[1:], venture + venture, bbk, []):
            self.assertRaises(ValueError, inventory, dict(format=3, packages=bad), 'stable')
        venture[-1]['rollout'] = 'paused'
        self.assertRaises(ValueError, inventory, dict(format=3, packages=venture + bbk), 'stable')

    def test_channels_and_identity(self):
        for channel in ('dev', 'nightly'):
            data = dict(format=3, packages=packages('vigil', '1.0.0-' + channel + '.4.g' + 'b'*40, channel))
            inventory(data, channel)
            self.assertRaises(ValueError, inventory, data, 'stable')
        for field, value in [('url', 'https://example.com/pkg.zip'), ('signature', '../bad.zip'),
                             ('bytes', True), ('protocol_min', 10), ('channel', 'dev'), ('os', 'windows')]:
            data = dict(format=3, packages=packages('bbk'))
            data['packages'][0][field] = value
            self.assertRaises(ValueError, inventory, data, 'stable')

    def test_pagination_and_order(self):
        rows = [dict(tag_name='v1.0.0', draft=False, prerelease=False)] * 100
        with patch.object(d, 'api', side_effect=[rows, [dict(rows[0], tag_name='v10.0.0')]]) as api:
            self.assertEqual(d.stable('owner/repo')[0]['tag_name'], 'v10.0.0')
            self.assertTrue(api.call_args.args[0].endswith('page=2'))


class MemoryFeed(FetcherInterface):
    def __init__(self):
        self.files = {}

    def _fetch(self, url):
        name = url.split('/')[-1]
        if name not in self.files:
            raise exceptions.DownloadHTTPError('absent', 404)
        yield self.files[name]


def asset(name, content):
    return dict(name=name, digest='sha256:' + hashlib.sha256(content).hexdigest(), size=len(content))


class MirrorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / 'pinned.root.json'
        self.feed = MemoryFeed()
        self.keys = {role: CryptoSigner.generate_ed25519()
                     for role in ('root', 'targets', 'snapshot', 'timestamp')}
        self.expires = datetime.now(timezone.utc) + timedelta(days=1)
        self.root.write_bytes(self.make_root())
        self.dest = {}
        self.source = {}
        self.immutable = True
        self.inventory = dict(format=3, packages=packages('bbk'))
        self.sign()
        self.start(patch.dict(d.os.environ, GITHUB_SHA='a'*40))
        self.start(patch.object(d, 'api', side_effect=self.api))
        self.start(patch.object(d, 'gh', side_effect=self.gh))
        self.start(patch.object(d, 'fetch', side_effect=self.fetch))

    def start(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def make_root(self, version=1, previous=None):
        root = Metadata(Root(version=version, expires=self.expires))
        for name, key in self.keys.items():
            root.signed.add_key(key.public_key, name)
        root.sign(self.keys['root'])
        if previous:
            root.sign(previous, append=True)
        return root.to_bytes()

    def sign(self, version=1, expired=False, retained=None, packs=None):
        targets = Metadata(Targets(version=version, expires=self.expires))
        self.source = {}
        data = json.dumps(self.inventory).encode()
        for package in self.inventory['packages']:
            name = package['signature']
            targets.signed.targets[name] = TargetFile.from_data(name, name.encode())
            tag = 'v' + package['version']
            self.source.setdefault(tag, {})[name] = name.encode()
        self.release_metadata()
        if packs is not None:
            raw = json.dumps(packs).encode()
            entry = TargetFile.from_data('packs.json', raw)
            self.feed.files[entry.hashes['sha256'] + '.packs.json'] = raw
            targets.signed.targets['packs.json'] = entry
            for item in packs['packages']:
                name = item['signature']
                targets.signed.targets[name] = TargetFile.from_data(name, name.encode())
                self.source.setdefault('v' + item['version'], {})[name] = name.encode()
        for name, content in (retained or {}).items():
            targets.signed.targets[name] = TargetFile.from_data(name, content)
        listing = TargetFile.from_data('products.json', data)
        self.feed.files[listing.hashes['sha256'] + '.products.json'] = data
        targets.signed.targets['products.json'] = listing
        targets.sign(self.keys['targets'])
        self.feed.files[f'{version}.targets.json'] = targets.to_bytes()
        snapshot = Metadata(Snapshot(version=version, expires=self.expires))
        snapshot.signed.meta['targets.json'] = MetaFile.from_data(version, targets.to_bytes(), ['sha256'])
        snapshot.sign(self.keys['snapshot'])
        self.feed.files[f'{version}.snapshot.json'] = snapshot.to_bytes()
        expires = self.expires - timedelta(days=2) if expired else self.expires
        timestamp = Metadata(Timestamp(version=version, expires=expires))
        timestamp.signed.snapshot_meta = MetaFile.from_data(version, snapshot.to_bytes(), ['sha256'])
        timestamp.sign(self.keys['timestamp'])
        self.feed.files['timestamp.json'] = timestamp.to_bytes()

    def release_metadata(self):
        for tag, files in self.source.items():
            items = [item for item in self.inventory['packages'] if 'v' + item['version'] == tag]
            channel = items[0]['channel']
            groups = inventory(dict(format=3, packages=items), channel)
            plan = dict(channel=channel, publish=True, event='push', products=list(groups),
                        ref='refs/heads/' + ('main' if channel == 'stable' else channel),
                        prerelease=channel != 'stable', tag=tag, version=tag[1:], head=items[0]['revision'],
                        team='ABCDEF1234', product_receipts={})
            for product, group in groups.items():
                for name, (target, selected) in d.source_receipts(group).items():
                    receipt = dict(format=1, profile='release', product=product, target=target,
                                   revision=plan['head'], version=plan['version'], notarized_team=plan['team'],
                                   packages={p['signature']: dict(bytes=p['bytes'], sha256=p['sha256'])
                                             for p in selected})
                    files[name] = json.dumps(receipt).encode()
                    plan['product_receipts'][name] = hashlib.sha256(files[name]).hexdigest()
            files['products.json'] = json.dumps(dict(format=3, packages=[dict(p, rollout='paused')
                                                                        for p in items])).encode()
            hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
            files['release.json'] = json.dumps(dict(format=2, plan=plan, assets=hashes)).encode()

    def api(self, endpoint):
        if '/commits/' in endpoint:
            return {'sha': 'b' * 40}
        if d.DEST in endpoint:
            return list(self.dest.values())
        return [dict(tag_name=tag, draft=False, prerelease=False, immutable=self.immutable,
                     assets=[asset(k, v) for k, v in files.items()]) for tag, files in self.source.items()]

    def fetch(self, repo, tag, folder, names):
        files = self.source[tag] if repo == d.UPSTREAM else self.dest[tag]['files']
        for name in names:
            (folder / name).write_bytes(files[name])

    def gh(self, command, op, tag, *args):
        self.assertEqual(command, 'release')
        if op == 'create':
            self.assertNotIn(tag, self.dest)
            self.dest[tag] = dict(tag_name=tag, draft=True, prerelease='--prerelease' in args,
                                  assets=[], files={})
        release = self.dest[tag]
        self.assertTrue(release['draft'])
        if op == 'edit':
            release['draft'] = False
            release['immutable'] = True
            return
        self.assertIn(op, ['create', 'upload'])
        for path in (p for p in args if isinstance(p, Path)):
            self.assertNotIn(path.name, release['files'])
            release['files'][path.name] = path.read_bytes()
            release['assets'].append(asset(path.name, path.read_bytes()))

    def sync(self, redeploy=False):
        folder = Path(tempfile.mkdtemp(dir=self.base))
        site = folder / 'site'
        (site / 'catalog').mkdir(parents=True)
        d.mirror('stable', self.root, folder, site, self.feed, redeploy=redeploy)
        return site

    def test_redeploy_rotate_and_rollback(self):
        site = self.sync()
        self.assertEqual(set(self.dest), {'bbk-v1.0.0', 'catalog-stable-1'})
        before = (site / 'catalog/products.json').read_bytes()
        self.assertEqual((self.sync() / 'catalog/products.json').read_bytes(), before)
        self.assertEqual(len(self.dest), 2)
        old = self.keys['root']
        self.keys['root'] = CryptoSigner.generate_ed25519()
        self.feed.files['2.root.json'] = self.make_root(2, old)
        self.inventory['packages'] += packages('venture', '2.0.0')
        self.sign(2)
        site = self.sync()
        self.assertEqual(len(self.dest), 4)
        self.assertTrue((site / 'tuf/stable/metadata/2.root.json').exists())
        self.assertTrue((site / 'tuf/stable/metadata/1.root.json').exists())
        self.sign(1)
        self.assertRaises(exceptions.BadVersionNumberError, self.sync)
        self.assertEqual(len(self.dest), 4)

    def test_recovery_without_source(self):
        site = self.sync()
        self.feed.files.clear()
        self.source.clear()
        with patch.object(d, 'gh', side_effect=AssertionError('Unexpected mutation')):
            recovered = self.sync(redeploy=True)
        for path in site.rglob('*.json'):
            self.assertEqual(path.read_bytes(), (recovered / path.relative_to(site)).read_bytes())
        self.dest.pop('bbk-v1.0.0')
        self.assertRaises(ValueError, self.sync, redeploy=True)

    def test_single_product_update_retains_prior_rollback_only_in_signed_targets(self):
        self.inventory['packages'] += packages('vigil', '3.0.0')
        self.sign()
        self.sync()
        previous = copy.deepcopy(self.dest)
        retained = self.inventory['packages'][0]['signature']
        self.inventory['packages'] = packages('bbk', '2.0.0') + packages('vigil', '3.0.0')
        self.sign(2, retained={retained: retained.encode()})
        # The unchanged product need not remain available at engineering.
        self.source.pop('v3.0.0')
        site = self.sync()
        self.assertEqual(self.dest['vigil-v3.0.0'], previous['vigil-v3.0.0'])
        self.assertEqual(self.dest['bbk-v1.0.0'], previous['bbk-v1.0.0'])
        displayed = json.loads((site / 'catalog/products.json').read_text())['packages']
        self.assertEqual({(p['product'], p['version']) for p in displayed},
                         {('vigil', '3.0.0'), ('bbk', '2.0.0')})
        self.assertNotIn(retained, {p['signature'] for p in displayed})
        for deployment in (site, self.sync(redeploy=True)):
            targets = d.signed(deployment / 'tuf/stable/metadata/targets.json')['targets']
            self.assertIn(retained, targets)
        # Revocation removes authorization even when the old binary still exists.
        self.sign(3)
        latest = self.sync()
        self.assertNotIn(retained, d.signed(latest / 'tuf/stable/metadata/targets.json')['targets'])
        self.sign(4, retained={retained: retained.encode()})
        self.assertRaises(ValueError, self.sync)
        self.assertNotIn('catalog-stable-4', self.dest)

    def test_rollback_conflict_or_schema_change_prevents_publication(self):
        self.sync()
        retained = self.inventory['packages'][0]['signature']
        self.inventory['packages'] = packages('bbk', '2.0.0')
        self.sign(2, retained={retained: b'changed bytes'})
        self.assertRaises(ValueError, self.sync)
        for item in self.inventory['packages']:
            item['schema'] = 2
        self.sign(2, retained={retained: retained.encode()})
        self.assertRaises(ValueError, self.sync)
        self.assertNotIn('bbk-v2.0.0', self.dest)
        self.assertNotIn('catalog-stable-2', self.dest)

    def test_interrupted_deployment_recovers_after_checkpoint(self):
        old_site = self.sync()
        prior = (old_site / 'catalog/products.json').read_bytes()
        self.inventory['packages'] = packages('bbk', '1.2.0')
        self.sign(2)
        with patch.object(d, 'render_feed', side_effect=OSError('staging disk full')):
            self.assertRaises(OSError, self.sync)
        self.assertIn('catalog-stable-2', self.dest)
        self.assertEqual((old_site / 'catalog/products.json').read_bytes(), prior)
        self.source.clear()
        self.feed.files.clear()
        with patch.object(d, 'gh', side_effect=AssertionError('Unexpected publication')):
            site = self.sync(redeploy=True)
        entries = json.loads((site / 'catalog/products.json').read_text())['packages']
        self.assertEqual({p['version'] for p in entries}, {'1.2.0'})

    def test_checkpoint_requires_authenticated_inventory_and_fresh_timestamp(self):
        self.sync()
        release = self.dest['catalog-stable-1']

        def replace(name, data):
            release['files'][name] = data
            record = next(a for a in release['assets'] if a['name'] == name)
            record.update(asset(name, data))

        # A matching GitHub digest alone cannot establish the rollback floor.
        original = release['files']['products.json']
        replace('products.json', json.dumps(dict(format=3, packages=packages('bbk', '0.9.0'))).encode())
        self.assertRaises(exceptions.LengthOrHashMismatchError, self.sync, redeploy=True)
        replace('products.json', original)
        self.sign(expired=True)
        replace('timestamp.json', self.feed.files['timestamp.json'])
        self.assertRaises(exceptions.ExpiredMetadataError, self.sync, redeploy=True)
        # A fresh update can advance past expired historical metadata.
        self.sign(2)
        self.sync()
        self.assertIn('catalog-stable-2', self.dest)

    def test_pack_metadata_only_and_offline_redeploy(self):
        inventory = packs()
        self.sign(packs=inventory)
        with patch.object(d, 'fetch', wraps=self.fetch) as downloads:
            site = self.sync()
            for call in downloads.call_args_list:
                self.assertFalse(any(name.startswith(('assistant-', 'embedded-')) for name in call.args[3]))
        self.assertEqual(set(self.dest), {'bbk-v1.0.0', 'catalog-stable-1'})
        self.assertEqual({p['product'] for p in json.loads((site / 'catalog/products.json').read_text())['packages']},
                         {'bbk'})
        self.assertFalse(list(site.rglob('*.zip')))
        self.feed.files.clear()
        self.source.clear()
        for deployment in (site, self.sync(redeploy=True)):
            targets = deployment / 'tuf/stable/targets'
            data = (targets / 'packs.json').read_bytes()
            self.assertEqual(json.loads(data), inventory)
            self.assertEqual(data, (targets / (hashlib.sha256(data).hexdigest() + '.packs.json')).read_bytes())
            self.assertEqual(data, self.dest['catalog-stable-1']['files']['packs.json'])

    def test_packs_independent_of_app_rollback_and_revocation(self):
        self.sync()
        retained = self.inventory['packages'][0]['signature']
        self.inventory['packages'] = packages('bbk', '1.1.0')
        self.sign(2, packs=packs(), retained={retained: retained.encode()})
        site = self.sync()
        self.assertIn(retained, d.signed(site / 'tuf/stable/metadata/targets.json')['targets'])
        self.sign(3, packs=packs('1.9.0'))
        self.assertRaisesRegex(ValueError, 'Pack rollback', self.sync)
        self.sign(4)
        self.assertFalse((self.sync() / 'tuf/stable/targets/packs.json').exists())
        self.sign(5, packs=packs('1.9.0'))
        self.assertRaisesRegex(ValueError, 'Pack rollback', self.sync)
        self.sign(6, packs=packs('2.1.0'))
        self.sync()

    def test_pack_source_and_digest_failures_leave_prior_deployment_intact(self):
        self.sync()
        inventory = packs()
        first = inventory['packages'][0]
        self.sign(2, packs=inventory)
        self.source['v2.0.0'][first['signature']] = b'altered'
        self.assertRaisesRegex(ValueError, 'pack release', self.sync)
        self.sign(2, packs=inventory)
        with patch.object(self, 'immutable', False):
            self.assertRaisesRegex(ValueError, 'mutable pack release', self.sync)
        self.sign(2, packs=inventory)
        first['sha256'] = '0'*64
        self.sign(2, packs=inventory)
        self.assertRaisesRegex(ValueError, 'Untrusted pack', self.sync)
        self.sign(2, retained={first['signature']: b'orphan'})
        self.assertRaisesRegex(ValueError, 'rollback target', self.sync)
        self.assertNotIn('catalog-stable-2', self.dest)

    def test_pack_metadata_corruption_and_bad_file_receipts(self):
        self.sign(packs=packs())
        listing = next(k for k in self.feed.files if k.endswith('.packs.json'))
        self.feed.files[listing] = b'invalid'
        self.assertRaises(exceptions.LengthOrHashMismatchError, self.sync)
        invalid = packs()
        invalid['packages'].pop()
        self.sign(packs=invalid)
        self.assertRaisesRegex(ValueError, 'Incomplete pack', self.sync)
        for field, bad in [('owner', 'assistant'), ('executable', False), ('bytes', 2**32 + 1)]:
            invalid = packs()
            first = invalid['packages'][0]
            next(iter(first['files'].values()))[field] = bad
            self.sign(packs=invalid)
            self.assertRaises(ValueError, self.sync)
        invalid = packs()
        files = invalid['packages'][0]['files']
        files['../bin/argos-api-host'] = next(iter(files.values()))
        self.sign(packs=invalid)
        self.assertRaisesRegex(ValueError, 'Invalid pack path', self.sync)
        self.assertFalse(self.dest)

    def test_bad_signer_expiry(self):
        self.sign(expired=True)
        self.assertRaises(exceptions.ExpiredMetadataError, self.sync)
        self.keys['targets'] = CryptoSigner.generate_ed25519()
        self.sign()
        self.assertRaises(exceptions.UnsignedMetadataError, self.sync)
        self.assertFalse(self.dest)

    def test_tamper(self):
        def damage(repo, tag, folder, names):
            self.fetch(repo, tag, folder, names)
            if names[0].endswith('.zip'):
                (folder / names[0]).write_bytes(b'bad')
        with patch.object(d, 'fetch', side_effect=damage):
            self.assertRaises(exceptions.LengthOrHashMismatchError, self.sync)
        self.assertFalse(self.dest)

    def test_unsigned_preview_and_untrusted_release_origin_are_rejected(self):
        files = self.source['v1.0.0']
        original = files['release.json']
        for key, value in (('publish', False), ('event', 'pull_request'), ('ref', 'refs/heads/nightly'),
                           ('head', '9' * 40), ('products', ['venture'])):
            evidence = json.loads(original)
            evidence['plan'][key] = value
            files['release.json'] = json.dumps(evidence).encode()
            self.assertRaises(ValueError, self.sync)
        # Even a pinned, digest-matching preview receipt cannot authorize release.
        evidence = json.loads(original)
        name = next(iter(evidence['plan']['product_receipts']))
        files[name] = json.dumps(dict(json.loads(files[name]), profile='preview')).encode()
        digest = hashlib.sha256(files[name]).hexdigest()
        evidence['plan']['product_receipts'][name] = digest
        evidence['assets'][name] = digest
        files['release.json'] = json.dumps(evidence).encode()
        self.assertRaisesRegex(ValueError, 'Unapproved build receipt', self.sync)
        self.assertFalse(self.dest)

    def test_published_orphan_must_still_pass_provenance(self):
        self.sync()
        self.dest.pop('catalog-stable-1')
        files = self.source['v1.0.0']
        original = files.pop('release.json')
        self.assertRaises(ValueError, self.sync)
        self.assertNotIn('catalog-stable-1', self.dest)
        files['release.json'] = original
        self.sync()
        self.assertIn('catalog-stable-1', self.dest)

    def test_source_allows_rollout_change_only(self):
        files = self.source['v1.0.0']
        evidence = json.loads(files['release.json'])
        source = json.loads(files['products.json'])
        source['packages'][0]['minimum_os'] = 'glibc 2.17'
        files['products.json'] = json.dumps(source).encode()
        evidence['assets']['products.json'] = hashlib.sha256(files['products.json']).hexdigest()
        files['release.json'] = json.dumps(evidence).encode()
        self.assertRaisesRegex(ValueError, 'differs from engineering inventory', self.sync)
        self.assertFalse(self.dest)

    def test_missing_target_and_wrong_commit(self):
        self.source['v1.0.0'].pop(self.inventory['packages'][0]['signature'])
        self.assertRaises(ValueError, self.sync)
        self.sign()
        with patch.object(d, 'api', side_effect=lambda endpoint:
                          {'sha': '1'*40} if '/commits/' in endpoint else self.api(endpoint)):
            self.assertRaises(ValueError, self.sync)
        self.assertFalse(self.dest)

    def test_block_mutable_assets(self):
        self.sync()
        self.dest['bbk-v1.0.0']['immutable'] = False
        self.assertRaises(ValueError, self.sync)
        self.dest['bbk-v1.0.0']['immutable'] = True
        self.dest['catalog-stable-1']['immutable'] = False
        self.assertRaises(ValueError, self.sync, redeploy=True)

    def test_resume_and_conflict(self):
        tag = 'bbk-v1.0.0'
        path = self.base / self.inventory['packages'][0]['signature']
        path.write_bytes(b'bad')
        self.gh('release', 'create', tag, path)
        self.assertRaises(ValueError, self.sync)
        self.assertTrue(self.dest[tag]['draft'])
        self.dest.clear()
        path.write_bytes(path.name.encode())
        self.gh('release', 'create', tag, path)
        self.sync()
        self.assertFalse(self.dest[tag]['draft'])
        self.assertEqual(len(self.dest[tag]['assets']), 3)
