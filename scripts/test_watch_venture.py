import unittest
from unittest.mock import patch, call

import watch_venture as watcher


class WatchTests(unittest.TestCase):
    @patch.object(watcher.time, 'sleep')
    @patch.object(watcher.subprocess, 'run')
    @patch.object(watcher.pin_suite, 'latest_platforms', return_value={'platforms': {}})
    @patch.object(watcher.pin_suite, 'remote')
    def test_each_platform_dispatches_once_even_on_final_tick(self, remote, live, run, sleep):
        def release(target):
            return dict(tag_name=watcher.pin_suite.prefix(target) + '1.0.1-nightly.42.g' + 'a'*40,
                        author={'login': 'github-actions[bot]'}, draft=False, prerelease=True)

        a, b, c = map(release, watcher.pin_suite.TARGETS)
        busy = {'workflow_runs': [{'status': 'in_progress'}]}
        done = {'workflow_runs': [{'status': 'completed'}]}
        remote.side_effect = [busy, [a], busy, [a], busy, [b,a], done, [c,b,a]]
        watcher.watch()
        self.assertEqual(run.call_args_list, [call(['gh', 'workflow', 'run', 'distribute.yml',
                                                    '--repo', 'xxxcess/noziro', '--ref', 'master'],
                                                   check=True)] * 3)
        self.assertEqual(sleep.call_count, 3)
