"""Watch a running Nightly between scheduled ticks. Never approve an installer here."""
import subprocess
import time

import pin_suite
from check_venture_updates import pending


def active():
    url = (pin_suite.API + '/actions/workflows/venture-nightly.yml/runs'
           '?branch=nightly&event=push&per_page=20')
    return any(run['status'] != 'completed' for run in pin_suite.remote(url)['workflow_runs'])


def watch():
    # Limit retries for a broken candidate, but never delay a sibling.
    sent = {}
    deadline = time.monotonic() + 5 * 3600
    while time.monotonic() < deadline:
        running = active()
        releases = pin_suite.remote(pin_suite.API + '/releases?per_page=20')
        now = time.monotonic()
        candidates = [r for r in releases if now >= sent.get(r['tag_name'], 0)]
        live = pin_suite.latest_platforms(pin_suite.PLATFORMS)['platforms']
        tags = [r['tag_name'] for r in candidates if pending([r], live)]
        if tags:
            subprocess.run(['gh', 'workflow', 'run', 'distribute.yml', '--repo',
                            'xxxcess/noziro', '--ref', 'master'], check=True)
            sent.update((tag, now + 600) for tag in tags)
        if not running:
            return
        time.sleep(45)


if __name__ == '__main__':
    watch()
