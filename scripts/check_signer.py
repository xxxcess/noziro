"""Optional offline compatibility check against the adjacent engineering checkout.

Run with PYTHONPATH=../argos-osint/scripts python3 scripts/check_signer.py
All signing material is ephemeral. GitHub and Pages are simulated locally.
"""
import hashlib
import json
import unittest

from test_fleetworks_sign import pack_fixture
import fleetworks_products as engineering
import fleetworks_sign
from test_products import MirrorTests, packages


class EngineeringIntegration(MirrorTests):
    def release_metadata(self):
        """Exercise engineering receipt names and inventory generation on every target."""
        for tag, files in self.source.items():
            output = self.base / ('source-' + tag)
            output.mkdir(exist_ok=True)
            selected = sorted({item['product'] for item in self.inventory['packages']
                               if item['version'] == tag[1:]})
            plan = dict(publish=True, event='push', ref='refs/heads/main', channel='stable',
                        tag=tag, version=tag[1:], head='b'*40, prerelease=False, products=selected,
                        team='ABCDEF1234', product_receipts={}, previous_products=dict(format=3, packages=[]))
            for product in selected:
                for target in engineering.NATIVE_TARGETS:
                    mac = target in engineering.DARWIN_NATIVE_TARGETS
                    binary = ('Contents/MacOS/' if mac else 'bin/') + engineering.PRODUCTS[product]
                    package_names = [name for name in files if name.startswith(product + '-') and target in name]
                    for name in package_names:
                        (output / name).write_bytes(files[name])
                    receipt = dict(format=1, profile='release', target=target, product=product,
                                   revision=plan['head'], version=plan['version'], models=[],
                                   notarized_team=plan['team'] if mac else None,
                                   bundle_id=engineering.BUNDLE_IDS[product] if mac else None,
                                   files={binary: dict(owner=product, version=plan['version'], bytes=900)},
                                   packages={n: dict(bytes=len(files[n]), sha256=hashlib.sha256(files[n]).hexdigest())
                                             for n in package_names})
                    name = target + '-' + engineering.candidate.native_manifest_name(target, product=product)
                    path = output / name
                    path.write_text(json.dumps(receipt))
                    plan['product_receipts'][name] = engineering.candidate.sha256(path)
            payload = engineering.product_payload(plan, output)
            files.update({name: path.read_bytes() for name, path in payload.items()})
            assets = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
            files['release.json'] = json.dumps(dict(format=2, plan=plan, assets=assets)).encode()

    def signed_packs(self):
        """Use the engineering splitter to construct all six archive targets."""
        folders = pack_fixture(self.base, '4.0.0', 'b' * 40)
        release = self.source['v4.0.0'] = {}
        for folder in folders:
            release.update({path.name: path.read_bytes() for path in folder.glob('*.zip')})
        data, _ = fleetworks_sign.pack_targets('stable', folders)
        return dict(pack_dirs=folders, approved_packs_digest=hashlib.sha256(data).hexdigest())

    def engineering(self, number, previous=None, retain=(), packs=False):
        (self.base / 'stable.root.json').write_bytes(self.root.read_bytes())
        for role, key in self.keys.items():
            if role != 'root':
                path = self.base / (key.public_key.keyid + '.pem')
                path.write_bytes(key.private_bytes)
                path.chmod(0o600)
        # Populate the mock release assets, then replace the fixture signatures
        # with the actual engineering signer's output.
        self.sign(number)
        approved = []
        for assets in self.source.values():
            for item in json.loads(assets['products.json'])['packages']:
                self.assertEqual(item['rollout'], 'paused')
                approved.append(dict(item, rollout='active'))
                name = item['signature']
                (self.base / name).write_bytes(assets[name])
        inventory = self.base / 'products.json'
        inventory.write_text(json.dumps(dict(format=3, packages=approved), sort_keys=True) + '\n')
        output = self.base / f'engineering-{number}'
        fleetworks_sign.prepare('stable', self.base, hashlib.sha256(inventory.read_bytes()).hexdigest(),
                                self.base, number, output, trust=self.base, previous=previous, retain=retain,
                                **(self.signed_packs() if packs else {}))
        self.feed.files = {p.name: p.read_bytes() for p in output.rglob('*.json')}
        site = self.sync()
        for path in output.rglob('*.json'):
            self.assertEqual(path.read_bytes(), (site / 'tuf/stable' / path.relative_to(output)).read_bytes())
        return output / 'metadata/targets.json'

    def test_signed_rollback(self):
        unchanged = packages('venture', '3.1.0') + packages('vigil', '3.0.0')
        retain = [item['signature'] for item in self.inventory['packages']]
        self.inventory['packages'] += unchanged
        prior = self.engineering(1)
        self.inventory['packages'] = packages('bbk', '2.0.0') + unchanged
        self.engineering(2, prior, retain, packs=True)
        self.feed.files.clear()
        self.source.clear()
        site = self.sync(redeploy=True)
        self.assertEqual(set(self.dest), {'venture-v3.1.0', 'vigil-v3.0.0', 'bbk-v1.0.0', 'bbk-v2.0.0',
                                          'catalog-stable-1', 'catalog-stable-2'})
        self.assertEqual(len(json.loads((site / 'tuf/stable/targets/packs.json').read_text())['packages']), 6)
        self.assertFalse(list(site.rglob('*.zip')))
        self.assertEqual(len(json.loads((site / 'catalog/products.json').read_text())['packages']), 10)


if __name__ == '__main__':
    unittest.main(defaultTest='EngineeringIntegration.test_signed_rollback')
