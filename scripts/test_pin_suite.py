import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pin_suite as suite


def preview(number=7):
    revision = 'b' * 40
    value = f'1.0.1-nightly.{number}.g{revision}'
    packages = []
    for target, ext in suite.TARGETS.items():
        name = f'Venture-{value}-{target}.{ext}'
        packages.append(dict(name=name, target=target, bytes=len(name), sha256=sha(name.encode())))
    return dict(format=1, version=value, channel='nightly', revision=revision,
                published_at='2026-12-20T16:00:00Z', packages=packages)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class SuitePreview(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'catalog.json'
        suite.write(self.path, preview(5))
        self.data = preview()
        self.tag = suite.PREFIX + self.data['version']
        self.manifest = json.dumps({k: v for k, v in self.data.items() if k != 'published_at'}).encode()
        archives = [dict(name=p['name'], state='uploaded', size=p['bytes'], digest='sha256:' + p['sha256'])
                    for p in self.data['packages']]
        assets = archives + [dict(name='suite.json', digest='sha256:' + sha(self.manifest), size=len(self.manifest))]
        self.release = dict(tag_name=self.tag, draft=False, prerelease=True, published_at=self.data['published_at'],
                            author=dict(login='github-actions[bot]'), assets=assets)
        self.run = dict(head_branch='nightly', event='push', run_number=7, conclusion='success',
                        head_sha=self.data['revision'], head_repository=dict(full_name=suite.REPO),
                        path='.github/workflows/venture-nightly.yml')
        self.live = preview(6)
        self.start(patch.object(suite, 'remote', side_effect=self.api))
        self.start(patch.object(suite, 'read', return_value=self.manifest))
        self.download = self.start(patch.object(suite, 'archive_identity',
                                                side_effect=lambda url: sha(url.split('/')[-1].encode())))

    def start(self, mock):
        self.addCleanup(mock.stop)
        return mock.start()

    def api(self, url):
        if url == suite.LIVE:
            return self.live
        if url == suite.API + '/releases/tags/' + self.tag:
            return self.release
        if url == suite.API + '/commits/' + self.tag:
            return dict(sha=self.data['revision'])
        base = (suite.API + '/actions/runs?event=push&branch=nightly&status=success&head_sha='
                + self.data['revision'] + '&per_page=100&page=')
        if url == base + '1':
            return dict(workflow_runs=[dict(self.run, path='other.yml')] * 100)
        self.assertEqual(url, base + '2')
        return dict(workflow_runs=[self.run])

    def test_sync_and_pin(self):
        suite.sync(self.path, [dict(self.release, tag_name='v1.0.2')] * 105 + [self.release])
        self.assertEqual(json.loads(self.path.read_text()), self.data)
        self.assertEqual(self.download.call_count, 3)
        suite.sync(self.path, [self.release])
        self.assertEqual(self.download.call_count, 3)
        self.live = preview(9)
        suite.sync(self.path, [], redeploy=True)
        self.assertEqual(json.loads(self.path.read_text()), self.live)

    def test_reject_downgrade_conflict_and_incomplete(self):
        self.assertRaises(ValueError, suite.verify, self.tag, preview(8))
        conflict = preview()
        conflict['packages'][0]['sha256'] = 'c'*64
        self.assertRaises(ValueError, suite.verify, self.tag, conflict)
        conflict['packages'].pop()
        self.assertRaises(ValueError, suite.validate, conflict)
        self.release['assets'].pop(0)
        self.assertRaises(ValueError, suite.verify, self.tag)

    def test_untrusted_workflow_and_changed_assets(self):
        for key, bad in [('event', 'pull_request'), ('head_sha', 'a'*40), ('head_branch', 'dev'),
                         ('run_number', 8), ('conclusion', 'failure'), ('path', '.github/workflows/other.yml')]:
            with patch.dict(self.run, {key: bad}):
                self.assertRaises(ValueError, suite.verify, self.tag)
        with patch.dict(self.release, prerelease=False):
            self.assertRaises(ValueError, suite.verify, self.tag)
        self.download.side_effect = lambda url: '0'*64
        self.assertRaises(ValueError, suite.sync, self.path, [self.release])
        self.assertEqual(json.loads(self.path.read_text()), preview(5))
