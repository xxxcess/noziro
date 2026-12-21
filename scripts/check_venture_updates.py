"""Cheap poll for public Venture tags. Only the distribution job approves downloads."""
import json
import sys

import pin_suite


def pending(releases, current):
    for release in releases:
        if (release['draft'] or not release['prerelease']
                or release['author']['login'] != 'github-actions[bot]'):
            continue
        tag = release['tag_name']
        for target in pin_suite.TARGETS:
            prefix = pin_suite.prefix(target)
            if not tag.startswith(prefix):
                continue
            try:
                number = pin_suite.build(tag[len(prefix):])
            except ValueError:
                continue
            if target not in current or number > pin_suite.validate(current[target], target):
                return True
    return False


if __name__ == '__main__':
    live = pin_suite.latest_platforms(pin_suite.PLATFORMS)['platforms']
    print('pending=' + str(pending(json.load(sys.stdin), live)).lower())
