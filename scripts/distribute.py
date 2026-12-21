"""Mirror the combined desktop and independently authenticated product channels."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import pin_suite
from packs import read as read_packs
from products import inventory as product_inventory, require, version

UPSTREAM = 'xxxcess/argos-osint'
DEST = 'xxxcess/noziro'
MAC = ('aarch64-apple-darwin', 'x86_64-apple-darwin')
LINUX = 'x86_64-unknown-linux-gnu'
CATALOG = Path('site/catalog/index.json')
INVENTORIES = {'products.json': 1024 * 1024, 'packs.json': 8 * 1024 * 1024}


def gh(*args):
    return subprocess.check_output(['gh', *map(str, args)], text=True)


def api(endpoint):
    return json.loads(gh('api', endpoint))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def selection(release, inventory):
    plan = inventory['plan']
    tag = release['tag_name']
    require(re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag) and
            release['draft'] is False and release['prerelease'] is False and
            inventory['format'] == 2 and plan['channel'] == 'stable' and
            plan['prerelease'] is False and plan['tag'] == tag and
            tag == 'v' + plan['version'] and re.fullmatch('[a-f0-9]{40}', plan['head']),
            'Expected matching stable inventory')
    targets = list(MAC) if plan['native'] is True else []
    if plan.get('native_linux') is True:
        targets.append(LINUX)
    hashes = inventory['assets']
    listed = [item['name'] for item in release['assets']]
    output = []
    for target in targets:
        ext = '.tar.gz' if target == LINUX else '.zip'
        pattern = 'Fleetworks-' + re.escape(plan['version']) + r'-[a-zA-Z0-9._-]+-' + re.escape(target + ext)
        names = [key for key in hashes if re.fullmatch(pattern, key)]
        require(len(names) == 1, 'Missing or ambiguous desktop archive for ' + target)
        archive = names[0]
        files = [archive, archive + '.sha256', archive.removesuffix(ext) + '.manifest.json']
        for name in files:
            require(listed.count(name) == 1 and re.fullmatch('[0-9a-f]{64}', hashes[name]),
                    'Invalid or missing asset ' + name)
        output.append((target, files))
    return output


def verify(folder, inventory, target, names):
    for name in names:
        require(digest(folder / name) == inventory['assets'][name], 'Inventory mismatch ' + name)
    archive, checksum, manifest = names
    expected = inventory['assets'][archive]
    require((folder / checksum).read_text().split()[:1] == [expected], 'Checksum mismatch')
    meta = json.loads((folder / manifest).read_text())
    plan = inventory['plan']
    require(meta['target'] == target and meta['revision'] == plan['head'] and
            meta['version'] == plan['version'] and meta['profile'] == 'release' and
            meta['dirty'] is False, 'Invalid native manifest')
    return dict(name=archive, target=target, sha256=expected, bytes=(folder / archive).stat().st_size)


def fetch(repo, tag, folder, files):
    gh('release', 'download', tag, '--repo', repo, '--dir', folder,
       *[arg for name in files for arg in ('--pattern', name)])


def catalog(release):
    if not release:
        return {'format': 1, 'packages': []}
    record = next(a for a in release['assets'] if a['name'] == 'desktop.json')
    data = json.loads(gh('api', 'repos/'+DEST+'/releases/assets/'+str(record['id']),
                         '-H', 'Accept: application/octet-stream'))
    require(data['tag'] == release['tag_name'] and data['format'] == 1, 'Catalog mismatch')
    assets = {a['name']: a for a in release['assets']}
    for item in data['packages']:
        asset = assets[item['name']]
        require(asset['digest'] == 'sha256:'+item['sha256'] and asset['size'] == item['bytes'],
                'Published asset mismatch')
    return data


def releases(repo):
    page = 1
    while True:
        batch = api(f'repos/{repo}/releases?per_page=100&page={page}')
        yield from batch
        if len(batch) < 100:
            break
        page += 1


def stable(repo):
    eligible = [r for r in releases(repo) if not r['draft'] and not r['prerelease']
                and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', r['tag_name'])]
    return sorted(eligible, key=lambda r: tuple(map(int, r['tag_name'][1:].split('.'))), reverse=True)


def identities(release):
    files = {a['name']: (a['digest'], a['size']) for a in release['assets']}
    require(len(files) == len(release['assets']), 'Duplicate release asset')
    return files


def publish(folder, tag, title, notes, preview=False, *, immutable=False):
    """Resume only byte-identical drafts. Public tags are never edited."""
    files = {p.name: ('sha256:' + digest(p), p.stat().st_size) for p in folder.iterdir()}
    require(files, 'No assets')

    def lookup():
        return next((r for r in releases(DEST) if r['tag_name'] == tag), None)

    draft = lookup()
    if draft is None:
        gh('release', 'create', tag, '--repo', DEST, '--target', os.environ['GITHUB_SHA'],
           '--draft', '--title', title, '--notes', notes,
           *(['--prerelease'] if preview else []), *sorted(folder.iterdir()))
    else:
        current = identities(draft)
        require(draft['prerelease'] is preview and current.items() <= files.items(),
                'Conflicting release ' + tag)
        if not draft['draft']:
            require(current == files and (not immutable or draft.get('immutable') is True),
                    'Incomplete or mutable public release ' + tag)
            return
        missing = sorted(files.keys() - current.keys())
        if missing:
            gh('release', 'upload', tag, '--repo', DEST, *(folder / name for name in missing))
    draft = lookup()
    require(draft and draft['draft'] and draft['prerelease'] is preview and
            identities(draft) == files, 'Upload mismatch ' + tag)
    gh('release', 'edit', tag, '--repo', DEST, '--draft=false')
    published = lookup()
    require(published and not published['draft'] and published['prerelease'] is preview
            and identities(published) == files and (not immutable or published.get('immutable') is True),
            'Publication mismatch or mutable release ' + tag)


def verify_checkpoint(previous, bootstrap):
    """Bind the rollback floor to the pinned signer, even after the old roles expire.

    This authenticates historical comparisons only. Freshness is checked separately
    by Updater on every refresh and every redeploy.
    """
    from tuf.api.metadata import Metadata

    root = Metadata.from_file(str(bootstrap))
    root.verify_delegate('root', root)
    chain = sorted(previous.glob('*.root.json'), key=lambda p: int(p.name.split('.')[0]))
    require(chain and chain[0].name == f'{root.signed.version}.root.json'
            and digest(chain[0]) == digest(bootstrap), 'Checkpoint does not start at the pinned root')
    for path in chain[1:]:
        successor = Metadata.from_file(str(path))
        require(successor.signed.version == root.signed.version + 1
                and path.name == f'{successor.signed.version}.root.json', 'Incomplete root history')
        root.verify_delegate('root', successor)
        successor.verify_delegate('root', successor)
        root = successor

    roles = {}
    for role in ('timestamp', 'snapshot', 'targets'):
        metadata = Metadata.from_file(str(previous / (role + '.json')))
        root.verify_delegate(role, metadata)
        roles[role] = metadata.signed
    for name, reference in (('snapshot', roles['timestamp'].snapshot_meta),
                            ('targets', roles['snapshot'].meta['targets.json'])):
        require(reference.version == roles[name].version, 'Checkpoint role version mismatch')
        reference.verify_length_and_hashes((previous / (name + '.json')).read_bytes())
    for name in INVENTORIES:
        path = previous / name
        target = roles['targets'].targets.get(name)
        require(path.exists() == (target is not None), 'Incomplete checkpoint inventory ' + name)
        if target is not None:
            target.verify_length_and_hashes(path.read_bytes())


def restore(channel, cache, previous, root, *, packs_only=False):
    """Rebuild the TUF client's rollback state even on a fresh hosted runner."""
    prefix = 'catalog-' + channel + '-'
    records = [r for r in releases(DEST) if not r['draft']
               and re.fullmatch(prefix + r'[1-9][0-9]*', r['tag_name'])
               and (not packs_only or any(a['name'] == 'packs.json' for a in r['assets']))]
    if not records:
        return None
    record = max(records, key=lambda r: int(r['tag_name'][len(prefix):]))
    require(record.get('immutable') is True, 'Mutable metadata checkpoint')
    files = identities(record)
    roles = {'products.json', 'timestamp.json', 'targets.json', 'snapshot.json'}
    require(roles <= files.keys() and all(re.fullmatch(r'[1-9][0-9]*\.root\.json', name)
                                       for name in files.keys() - roles - INVENTORIES.keys()),
            'Invalid metadata archive')
    for name in files.keys() & INVENTORIES.keys():
        require(0 < files[name][1] <= INVENTORIES[name], 'Oversized checkpoint inventory')
    previous.mkdir()
    fetch(DEST, record['tag_name'], previous, sorted(files))
    for name, identity in files.items():
        path = previous / name
        require(('sha256:' + digest(path), path.stat().st_size) == identity, 'Archive digest mismatch')
        if name not in INVENTORIES:
            folder = cache / 'root_history' if name.endswith('.root.json') else cache
            folder.mkdir(exist_ok=True)
            shutil.copyfile(path, folder / name)
    verify_checkpoint(previous, root)
    require(prefix + str(signed(previous / 'timestamp.json')['version']) == record['tag_name'],
            'Mismatched checkpoint')
    data = json.loads((previous / 'products.json').read_text())
    product_inventory(data, channel)
    return data


def signed(path):
    return json.loads(path.read_text())['signed']


def authenticate(channel, root, cache, checkpoint, previous, fetcher=None):
    from tuf.ngclient import Updater

    base = 'https://xxxcess.github.io/argos-osint/tuf/' + channel + '/'
    updater = Updater(str(cache), base + 'metadata/', target_base_url=base + 'targets/',
                      bootstrap=root.read_bytes(), fetcher=fetcher)
    updater.refresh()
    require(not signed(cache / 'targets.json').get('delegations'), 'Top-level suite targets required')
    checkpoint.mkdir()
    for name, limit in INVENTORIES.items():
        listing = updater.get_targetinfo(name)
        if name == 'packs.json' and listing is None:
            continue
        require(listing is not None and 0 < listing.length <= limit
                and set(listing.hashes) == {'sha256'}, 'Missing or invalid inventory target ' + name)
        updater.download_target(listing, str(checkpoint / name))
    for role in ('targets', 'timestamp', 'snapshot'):
        current = cache / (role + '.json')
        prior = previous / current.name
        if prior.exists():
            before, after = signed(prior)['version'], signed(current)['version']
            require(after > before or (after == before and digest(prior) == digest(current)),
                    'Metadata rollback or conflict')
        shutil.copyfile(current, checkpoint / current.name)
    # Only export roots the verifier actually traversed.
    start, end = signed(root)['version'], signed(cache / 'root.json')['version']
    for number in range(start, end + 1):
        name = f'{number}.root.json'
        shutil.copyfile(cache / 'root_history' / name, checkpoint / name)
    return updater, json.loads((checkpoint / 'products.json').read_text())


def render_feed(checkpoint, site, channel, packages):
    metadata = site / 'tuf' / channel / 'metadata'
    targets = metadata.parent / 'targets'
    metadata.mkdir(parents=True)
    targets.mkdir()
    expires = []
    for path in checkpoint.iterdir():
        if path.name in INVENTORIES:
            shutil.copyfile(path, targets / path.name)
            shutil.copyfile(path, targets / (digest(path) + '.' + path.name))
            continue
        role = signed(path)
        if path.name in ('snapshot.json', 'targets.json'):
            shutil.copyfile(path, metadata / (str(role['version']) + '.' + path.name))
        shutil.copyfile(path, metadata / path.name)
        if not path.name.endswith('.root.json'):
            expires.append(role['expires'])
    root = max(checkpoint.glob('*.root.json'), key=lambda p: int(p.name.split('.')[0]))
    expires.append(signed(root)['expires'])
    shutil.copyfile(root, metadata / 'root.json')
    display = dict(format=3, channel=channel, expires=min(expires), packages=packages)
    name = 'products.json' if channel == 'stable' else 'products-' + channel + '.json'
    (site / 'catalog' / name).write_text(json.dumps(display, indent=2) + '\n')


def checkpoint_fetcher(previous):
    """Run the same TUF verifier over the last deployment without upstream access."""
    from tuf.api.exceptions import DownloadHTTPError
    from tuf.ngclient.fetcher import FetcherInterface

    class Checkpoint(FetcherInterface):
        def _fetch(self, url):
            name = url.rsplit('/', 1)[-1]
            if name == 'timestamp.json':
                yield (previous / name).read_bytes()
            elif match := re.fullmatch(r'(?:([0-9]+)\.)?(snapshot|targets)\.json', name):
                role = previous / (match[2] + '.json')
                if match[1] and match[1] != str(signed(role)['version']):
                    raise DownloadHTTPError('Missing role version', 404)
                yield role.read_bytes()
            elif match := re.fullmatch(r'(?:[0-9a-f]{64}\.)?((?:products|packs)\.json)', name):
                yield (previous / match[1]).read_bytes()
            else:
                raise DownloadHTTPError('Missing from checkpoint', 404)

    return Checkpoint()


def source_receipts(group):
    """Map the selected platform targets to native_payload's build receipts."""
    receipts = {}
    for item in group.values():
        product = item['product']
        if item['os'] == 'macos':
            target = item['arch'] + '-apple-darwin'
            bundle = {'venture': 'Venture', 'vigil': 'Vigil', 'bbk': 'BBK'}[product] + '.app'
        else:
            target = LINUX
            bundle = 'fleetworks-' + ('desktop' if product == 'venture' else product)
        name = f'{target}-{bundle}.inventory.json'
        receipts.setdefault(name, (target, []))[1].append(item)
    return receipts


def verify_source(folder, release, group):
    """Bind an approved TUF promotion to the original engineering build."""
    first = next(iter(group.values()))
    product, channel = first['product'], first['channel']
    tag = 'v' + first['version']
    branch = 'main' if channel == 'stable' else channel
    receipts = source_receipts(group)
    assets = identities(release)
    names = ['release.json', 'products.json', *receipts]
    require(all(name in assets and 0 < assets[name][1] <= 4 * 1024 * 1024 for name in names),
            'Missing or oversized engineering provenance')
    folder.mkdir()
    fetch(UPSTREAM, tag, folder, names)
    for name in names:
        path = folder / name
        require(assets[name] == ('sha256:' + digest(path), path.stat().st_size),
                'Engineering metadata digest mismatch')
    evidence = json.loads((folder / 'release.json').read_text())
    plan = evidence['plan']
    require(evidence['format'] == 2 and plan['publish'] is True and plan['event'] == 'push'
            and plan['ref'] == 'refs/heads/' + branch and plan['channel'] == channel
            and plan['prerelease'] is (channel != 'stable') and plan['tag'] == tag
            and plan['version'] == first['version'] and plan['head'] == first['revision']
            and product in plan['products'], 'Unapproved engineering release plan')
    for name in names[1:] + [item['signature'] for item in group.values()]:
        require(assets[name][0] == 'sha256:' + evidence['assets'][name],
                'Engineering asset differs from release plan')
    source = product_inventory(json.loads((folder / 'products.json').read_text()), channel)
    for platform, item in group.items():
        require(product in source and dict(source[product][platform], rollout=item['rollout']) == item,
                'Signed package differs from engineering inventory')
    for name, (target, items) in receipts.items():
        receipt = json.loads((folder / name).read_text())
        require(plan['product_receipts'][name] == evidence['assets'][name]
                and receipt['profile'] == 'release' and receipt['format'] == 1
                and receipt['target'] == target and receipt['product'] == product
                and receipt['revision'] == first['revision'] and receipt['version'] == first['version']
                and receipt['packages'] == {item['signature']: {'bytes': item['bytes'], 'sha256': item['sha256']}
                                            for item in items}, 'Unapproved build receipt')
        if target in MAC:
            require(re.fullmatch(r'[A-Z0-9]{10}', plan['team']) and receipt['notarized_team'] == plan['team'],
                    'Missing macOS team approval')


def verify_packs(channel, root, checkpoint, previous, updater, upstream, redeploy):
    path = checkpoint / 'packs.json'
    if not path.exists():
        return set()
    packs = read_packs(path, channel)
    first = next(iter(packs.values()))
    prior = previous / 'packs.json'
    if not prior.exists() and previous.exists():
        # A signed omission revokes access but cannot reset the version floor.
        history = previous.parent / 'pack-history'
        cache = previous.parent / 'pack-cache'
        cache.mkdir()
        restore(channel, cache, history, root, packs_only=True)
        prior = history / 'packs.json'
    if prior.exists():
        previous_packs = read_packs(prior, channel)
        old = next(iter(previous_packs.values()))
        require(packs == previous_packs or version(first['version'], channel) > version(old['version'], channel),
                'Pack rollback or conflicting version')
    expected = {}
    for name, item in packs.items():
        target = updater.get_targetinfo(name)
        require(target is not None and target.length == item['bytes']
                and target.hashes == {'sha256': item['sha256']}, 'Untrusted pack ' + name)
        expected[name] = ('sha256:' + item['sha256'], item['bytes'])
    # Large ZIP files stay on the immutable engineering release. Venture verifies
    # their actual bytes against these signed targets when the user opts in.
    if not redeploy:
        tag = 'v' + first['version']
        release = upstream.get(tag)
        require(release and release.get('immutable') is True and release['prerelease'] is (channel != 'stable')
                and expected.items() <= identities(release).items(), 'Missing, changed or mutable pack release')
        require(api(f'repos/{UPSTREAM}/commits/{tag}')['sha'] == first['revision'], 'Pack release tag mismatch')
    return set(packs)


def verify_retained(channel, groups, checkpoint, previous, prior, destination, pack_names):
    """Allow explicit rollback targets only while their original bytes are authorized."""
    current = signed(checkpoint / 'targets.json')['targets']
    listed = {item['signature'] for group in groups.values() for item in group.values()}
    retained = current.keys() - listed - INVENTORIES.keys() - pack_names
    if not retained:
        return
    require(prior, 'Rollback targets require a prior verified checkpoint')
    old_targets = signed(previous / 'targets.json')['targets']
    old_groups = product_inventory(prior, channel)
    for name in retained:
        match = re.fullmatch(r'(bbk|vigil)-(.+)-(x86_64-unknown-linux-gnu|(?:x86_64|aarch64)-apple-darwin)\.zip', name)
        require(match and name in old_targets and old_targets[name] == current[name],
                'Unrecognized or changed rollback target')
        product, older, _ = match.groups()
        require(product in old_groups and product in groups, 'Unknown rollback product')
        prior_release = next(iter(old_groups[product].values()))
        active = next(iter(groups[product].values()))
        require(version(older, channel) < version(active['version'], channel)
                and prior_release['schema'] == active['schema'], 'Incompatible rollback target')
        release = destination.get(f'{product}-v{older}')
        target = current[name]
        require(release and release.get('immutable') is True and release['prerelease'] is (channel != 'stable')
                and identities(release).get(name) == ('sha256:' + target['hashes']['sha256'], target['length']),
                'Missing or conflicting rollback package')


def mirror(channel, root, folder, site, fetcher=None, *, redeploy=False):
    cache, previous, checkpoint = folder / 'cache', folder / 'previous', folder / 'checkpoint'
    cache.mkdir()
    prior = restore(channel, cache, previous, root)
    if redeploy:
        require(prior, 'No checkpoint for ' + channel)
        fetcher = checkpoint_fetcher(previous)
    updater, data = authenticate(channel, root, cache, checkpoint, previous, fetcher)
    groups = product_inventory(data, channel, prior)
    upstream = {} if redeploy else {r['tag_name']: r for r in releases(UPSTREAM) if not r['draft']}
    destination = {r['tag_name']: r for r in releases(DEST) if not r['draft']}
    pack_names = verify_packs(channel, root, checkpoint, previous, updater, upstream, redeploy)
    verify_retained(channel, groups, checkpoint, previous, prior, destination, pack_names)
    preview = channel != 'stable'
    approved = {(p['product'], p['version']) for p in prior['packages']} if prior else set()
    jobs = []
    packages = []
    for product, group in groups.items():
        first = next(iter(group.values()))
        source = 'v' + first['version']
        tag = product + '-' + source
        expected = {}
        for item in group.values():
            name = item['signature']
            target = updater.get_targetinfo(name)
            require(target is not None and target.length == item['bytes']
                    and target.hashes == {'sha256': item['sha256']}, 'Untrusted package ' + name)
            expected[name] = ('sha256:' + item['sha256'], item['bytes'])
            packages.append(dict(item, mirror_url=f'https://github.com/{DEST}/releases/download/{tag}/{name}'))
        if tag in destination:
            require(destination[tag]['prerelease'] is preview and destination[tag].get('immutable') is True
                    and identities(destination[tag]) == expected,
                    'Conflicting published package ' + tag)
            if (product, first['version']) in approved:
                continue
        require(source in upstream and upstream[source]['prerelease'] is preview
                and expected.items() <= identities(upstream[source]).items(), 'Missing release assets')
        require(api(f'repos/{UPSTREAM}/commits/{source}')['sha'] == first['revision'],
                'Engineering release tag mismatch')
        verify_source(folder / ('evidence-' + product), upstream[source], group)
        # An interrupted sync can leave a public tag without a verified channel checkpoint.
        if tag in destination:
            continue
        stage = folder / product
        stage.mkdir()
        fetch(UPSTREAM, source, stage, sorted(expected))
        require({p.name for p in stage.iterdir()} == expected.keys(), 'Unexpected download set')
        for name in expected:
            with (stage / name).open('rb') as stream:
                updater.get_targetinfo(name).verify_length_and_hashes(stream)
        jobs.append((stage, tag, f'Fleetworks {product} {source}', first['notes'], preview))
    # Finish validating all bytes before publishing. A partially published set is
    # harmless until the authenticated checkpoint and Pages deployment succeed.
    for job in jobs:
        publish(*job, immutable=True)
    tag = 'catalog-' + channel + '-' + str(signed(checkpoint / 'timestamp.json')['version'])
    if not redeploy:
        publish(checkpoint, tag, 'Fleetworks ' + channel + ' metadata', 'Verified TUF checkpoint.', True, immutable=True)
    render_feed(checkpoint, site, channel, packages)


def main():
    require(os.environ['GITHUB_REPOSITORY'] == DEST, 'Wrong repository')
    redeploy = os.environ.get('REDEPLOY') == 'true'
    previous = next(iter(stable(DEST)), None)
    last = catalog(previous)
    for release in ([] if redeploy else stable(UPSTREAM)):
        tag = release['tag_name']
        if previous and tuple(map(int, tag[1:].split('.'))) <= tuple(map(int, last['tag'][1:].split('.'))):
            break
        if not any(a['name'] == 'release.json' for a in release['assets']):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            fetch(UPSTREAM, tag, folder, ['release.json'])
            inventory = json.loads((folder/'release.json').read_text())
            selected = selection(release, inventory)
            if not selected:
                continue
            packages = []
            for target, names in selected:
                fetch(UPSTREAM, tag, folder, names)
                packages.append(verify(folder, inventory, target, names))
            data = dict(format=1, tag=tag, revision=inventory['plan']['head'], packages=packages)
            (folder/'desktop.json').write_text(json.dumps(data, indent=2)+'\n')
            source = 'https://github.com/'+UPSTREAM+'/releases/tag/'+tag
            publish(folder, tag, 'Fleetworks Desktop '+tag,
                    'Combined macOS and/or Linux desktop archives. These may be unsigned. '
                    'See the [original release]('+source+') for notes and the full source inventory.')
            last = data
            break
    for channel in ('stable', 'dev', 'nightly'):
        root = Path('trust') / (channel + '.root.json')
        if root.exists():
            with tempfile.TemporaryDirectory() as tmp:
                mirror(channel, root, Path(tmp), CATALOG.parent.parent, redeploy=redeploy)
        else:
            prefix = 'catalog-' + channel + '-'
            require(not any(r['tag_name'].startswith(prefix) for r in releases(DEST)),
                    'Missing pinned root for existing channel ' + channel)
    suite = CATALOG.with_name('venture-nightly.json')
    if suite.is_file():
        previews = () if redeploy else tuple(releases(UPSTREAM))
        pin_suite.sync(suite, previews, redeploy)
        pin_suite.sync_platforms(suite.with_name(pin_suite.PLATFORMS.name), previews, redeploy)
    CATALOG.write_text(json.dumps(last, indent=2)+'\n')
    print('Public desktop catalog:', last.get('tag','no stable native inventory'))


if __name__ == '__main__':
    main()
