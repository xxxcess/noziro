import unittest

from check_venture_updates import pending
import pin_suite


class UpdateProbe(unittest.TestCase):
    def test_progress_is_independent_and_legacy_tags_do_not_trigger(self):
        arm, intel, _ = pin_suite.TARGETS
        revision = 'a' * 40
        value = '1.0.1-nightly.8.g' + revision
        arm_tag = pin_suite.prefix(arm) + value
        asset = dict(target=arm, name=f'Venture-{value}-{arm}.dmg', sha256='3' * 64, bytes=123)
        current = {arm: dict(format=1, version=value, channel='nightly',
                             revision=revision, packages=[asset])}
        release = dict(author={'login': 'github-actions[bot]'}, draft=False, prerelease=True, tag_name=arm_tag)
        self.assertTrue(pending([release], {}))
        self.assertFalse(pending([release], current))
        self.assertTrue(pending([release, dict(release, tag_name=pin_suite.prefix(intel) + value)], current))
        self.assertTrue(pending([dict(release, tag_name=arm_tag.replace('.8.', '.9.'))], current))
        for tag in (arm_tag.replace('.8.', '.7.'), pin_suite.PREFIX + value, arm_tag + '-bad'):
            self.assertFalse(pending([dict(release, tag_name=tag)], current))
        for changes in (dict(author={'login': 'anonymous'}), dict(draft=True), dict(prerelease=False)):
            self.assertFalse(pending([dict(release, **changes)], {}))
