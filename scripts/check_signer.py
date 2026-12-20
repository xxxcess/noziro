"""Optional offline compatibility check against the adjacent engineering checkout.

Run with PYTHONPATH=../argos-osint/scripts python3 scripts/check_signer.py
All signing material is ephemeral. GitHub and Pages are simulated locally.
"""
import hashlib
import json
import unittest

import fleetworks_sign
from test_products import MirrorTests, packages


class EngineeringIntegration(MirrorTests):
    def engineering(self, number, previous=None, retain=()):
        (self.base / 'stable.root.json').write_bytes(self.root.read_bytes())
        for role, key in self.keys.items():
            if role != 'root':
                path = self.base / (key.public_key.keyid + '.pem')
                path.write_bytes(key.private_bytes)
                path.chmod(0o600)
        inventory = self.base / 'products.json'
        inventory.write_text(json.dumps(self.inventory, sort_keys=True) + '\n')
        # Populate the mock release assets, then replace the fixture signatures
        # with the actual engineering signer's output.
        self.sign(number)
        for assets in self.source.values():
            for name, data in assets.items():
                (self.base / name).write_bytes(data)
        output = self.base / f'engineering-{number}'
        fleetworks_sign.prepare('stable', self.base, hashlib.sha256(inventory.read_bytes()).hexdigest(),
                                self.base, number, output, trust=self.base, previous=previous, retain=retain)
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
        self.engineering(2, prior, retain)
        self.feed.files.clear()
        self.source.clear()
        site = self.sync(redeploy=True)
        self.assertEqual(set(self.dest), {'venture-v3.1.0', 'vigil-v3.0.0', 'bbk-v1.0.0', 'bbk-v2.0.0',
                                          'catalog-stable-1', 'catalog-stable-2'})
        self.assertEqual(len(json.loads((site / 'catalog/products.json').read_text())['packages']), 10)


if __name__ == '__main__':
    unittest.main(defaultTest='EngineeringIntegration.test_signed_rollback')
