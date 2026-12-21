import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import HTTPRedirectHandler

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


class MetadataAccess(unittest.TestCase):
    @patch.object(suite, 'urlopen')
    def test_workflow_token_only_reaches_upstream_api(self, transport):
        transport.return_value.__enter__.return_value.read.return_value = b'{}'
        with patch.dict(suite.os.environ, GH_TOKEN='test-token'):
            suite.remote(suite.API + '/actions/runs?event=push')
            request = transport.call_args.args[0]
            self.assertEqual(request.get_header('Authorization'), 'Bearer test-token')
            redirect = HTTPRedirectHandler().redirect_request(
                request, None, 302, 'Found', {}, 'https://example.org/download')
            self.assertFalse(redirect.has_header('Authorization'))
            for url in (suite.LIVE_PLATFORMS, suite.LIVE, suite.DOWNLOAD + 'tag/suite.json',
                        suite.API + '-other/releases', 'https://example.org/' + suite.API):
                with self.subTest(url=url):
                    suite.read(url)
                    self.assertFalse(transport.call_args.args[0].has_header('Authorization'))

    @patch.object(suite, 'urlopen')
    def test_public_metadata_still_works_without_a_token(self, transport):
        transport.return_value.__enter__.return_value.read.return_value = b'{}'
        with patch.dict(suite.os.environ, GH_TOKEN=''):
            self.assertEqual(suite.remote(suite.API + '/releases'), {})
        self.assertFalse(transport.call_args.args[0].has_header('Authorization'))


class PreviewFixture(unittest.TestCase):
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
        self.read = self.start(patch.object(suite, 'read', return_value=self.manifest))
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


class SuitePreview(PreviewFixture):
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


def single(target, number=7):
    data = preview(number)
    data['packages'] = [p for p in data['packages'] if p['target'] == target]
    return data


class PlatformPreview(PreviewFixture):
    target, sibling, other = suite.TARGETS

    def setUp(self):
        super().setUp()
        self.path = self.path.with_name('venture-platforms.json')
        self.live = dict(format=1, platforms={})
        self.data = single(self.target)
        self.tag = 'venture-platform-' + self.target + '-v' + self.data['version']
        self.release.update(tag_name=self.tag)
        self.release['assets'] = [asset for asset in self.release['assets']
                                  if asset['name'] in ('suite.json', self.data['packages'][0]['name'])]
        for asset in self.release['assets']:
            asset.update(state='uploaded', uploader=dict(login='github-actions[bot]'))
        self.set_manifest(self.data)
        self.run.update(id=123, name='Venture Nightly', conclusion=None)
        self.job = dict(run_id=123, head_sha=self.data['revision'], name='Publish / ' + self.target,
                        status='completed', conclusion='success')
        self.jobs = [self.job]

    def set_manifest(self, record):
        self.read.return_value = json.dumps(record).encode()
        self.release['assets'][-1].update(size=len(self.read.return_value),
                                          digest='sha256:' + sha(self.read.return_value))

    def api(self, url):
        if url == suite.LIVE_PLATFORMS:
            if isinstance(self.live, Exception):
                raise self.live
            return self.live
        if url.startswith(suite.API + '/actions/runs?'):
            self.assertNotIn('status=', url)
            return super().api(url.replace('&head_sha=', '&status=success&head_sha='))
        if url == suite.API + '/actions/runs/123/jobs?per_page=100&page=1':
            return dict(jobs=[dict(self.job, name='Installer / ' + self.target)] * 100)
        if url == suite.API + '/actions/runs/123/jobs?per_page=100&page=2':
            return dict(jobs=self.jobs)
        return super().api(url)

    def test_pin_and_advance_without_successful_siblings(self):
        self.live = suite.HTTPError(suite.LIVE_PLATFORMS, 404, 'Missing', {}, None)
        with patch.object(suite, 'PLATFORMS', self.path):
            suite.pin(self.tag)
        self.assertEqual(json.loads(self.path.read_text()), dict(format=1, platforms={self.target: self.data}))
        self.assertEqual(self.download.call_count, 1)
        self.run.update(conclusion='failure')
        self.job.update(name='Reusable / Publish / ' + self.target)
        self.assertEqual(suite.verify(self.tag, self.data, self.target), self.data)
        self.assertEqual(self.download.call_count, 1)

    def test_exact_publication_required(self):
        for key, bad in [('name', 'Other Publish / ' + self.target), ('name', 'Publish / ' + self.sibling),
                         ('name', self.job['name'] + ' extra'), ('run_id', 124), ('head_sha', 'a'*40),
                         ('conclusion', 'failure'), ('status', 'in_progress')]:
            with self.subTest(key=key), patch.dict(self.job, {key: bad}):
                self.assertRaises(ValueError, suite.verify, self.tag, target=self.target)
        for key, bad in [('head_repository', dict(full_name='fork/repo')), ('name', 'Unrelated'),
                         ('event', 'pull_request'), ('run_number', 1), ('head_branch', 'dev')]:
            with self.subTest(key=key), patch.dict(self.run, {key: bad}):
                self.assertRaises(ValueError, suite.verify, self.tag, target=self.target)
        self.jobs.clear()
        self.assertRaises(ValueError, suite.verify, self.tag, target=self.target)
        self.download.assert_not_called()

    def test_corrupt_or_wrong_target(self):
        for subject, key, bad in [(self.release, 'author', dict(login='other')),
                                  (self.release['assets'][0], 'uploader', dict(login='other')),
                                  (self.release['assets'][0], 'digest', 'sha256:' + 'b'*64),
                                  (self.release['assets'][1], 'size', 0)]:
            with patch.dict(subject, {key: bad}):
                self.assertRaises(ValueError, suite.verify, self.tag, target=self.target)
        for record in [preview(), single(self.sibling), single(self.target, 8)]:
            self.set_manifest(record)
            self.assertRaises(ValueError, suite.verify, self.tag, target=self.target)
        self.download.assert_not_called()

    @patch('builtins.print')
    def test_stale_corrupt_and_missing_targets_preserve_pins(self, warning):
        self.live['platforms'][self.target] = single(self.target, 5)
        suite.write(self.path, dict(format=1, platforms={self.sibling: single(self.sibling, 6)}))
        self.download.side_effect = lambda url: '0'*64
        stale = dict(self.release, tag_name=suite.prefix(self.sibling) + preview(4)['version'])
        suite.sync_platforms(self.path, [self.release, stale])
        warning.assert_called_once_with(f'::warning::Skipped {self.target} Nightly 7 (ValueError)')
        self.assertEqual(json.loads(self.path.read_text())['platforms'],
                         {self.target: single(self.target, 5), self.sibling: single(self.sibling, 6)})
        self.assertRaises(ValueError, suite.verify, self.tag, single(self.target, 8), self.target)

    @patch('builtins.print')
    def test_invalid_sibling_does_not_block_advance(self, warning):
        bad = dict(self.release, tag_name=suite.prefix(self.sibling) + preview()['version'])
        with patch.object(suite, 'remote', side_effect=lambda url: dict(bad, author=dict(login='other'))
                          if url.endswith('/' + bad['tag_name']) else self.api(url)):
            suite.sync_platforms(self.path, iter([bad, self.release]))
        warning.assert_called_once_with(f'::warning::Skipped {self.sibling} Nightly 7 (ValueError)')
        self.assertEqual(json.loads(self.path.read_text())['platforms'], {self.target: self.data})

    def test_redeploy_merges_latest_by_target_and_rejects_conflict(self):
        suite.write(self.path, dict(format=1, platforms={self.target: self.data, self.sibling: single(self.sibling, 6)}))
        self.live['platforms'] = {self.target: single(self.target, 5), self.sibling: single(self.sibling, 8)}
        suite.sync_platforms(self.path, [self.release], redeploy=True)
        self.assertEqual(json.loads(self.path.read_text())['platforms'],
                         {self.target: self.data, self.sibling: single(self.sibling, 8)})
        self.live['platforms'][self.target] = dict(self.data, published_at='2026-01-01T00:00:00Z')
        self.assertRaises(ValueError, suite.latest_platforms, self.path)
        self.live['platforms'][self.target] = single(self.other, 9)
        self.assertRaises(ValueError, suite.latest_platforms, self.path)
        self.live = suite.HTTPError(suite.LIVE_PLATFORMS, 503, 'Unavailable', {}, None)
        self.assertRaises(suite.HTTPError, suite.latest_platforms, self.path)
        self.download.assert_not_called()
