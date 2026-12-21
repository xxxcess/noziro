"""Verify a public Venture preview and write only the direct-download catalog."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from products import require, version

REPO = 'xxxcess/argos-osint'
API = 'https://api.github.com/repos/' + REPO
DOWNLOAD = 'https://github.com/' + REPO + '/releases/download/'
PREFIX = 'venture-suite-v'
WORKFLOW = 'venture-nightly.yml'
TARGETS = {'aarch64-apple-darwin': 'dmg', 'x86_64-apple-darwin': 'dmg', 'x86_64-unknown-linux-gnu': 'run'}
CATALOG = Path('site/catalog/venture-nightly.json')
LIVE = 'https://xxxcess.github.io/noziro/catalog/venture-nightly.json'
EMPTY = {'format': 1, 'packages': []}


def read(url, limit=8 << 20):
    with urlopen(Request(url, headers={'User-Agent': 'Noziro-distribution'}), timeout=60) as response:
        body = response.read(limit + 1)
    require(len(body) <= limit, 'Oversized preview metadata')
    return body


def remote(url):
    return json.loads(read(url))


def archive_identity(url):
    with urlopen(Request(url, headers={'User-Agent': 'Noziro-distribution'}), timeout=120) as response:
        return hashlib.file_digest(response, 'sha256').hexdigest()


def build(value):
    return version(value, 'nightly')[-1]


def validate(data):
    number = build(data['version'])
    require(data['format'] == 1 and data['channel'] == 'nightly'
            and data['version'].endswith('.g' + data['revision'])
            and re.fullmatch('[a-f0-9]{40}', data['revision']), 'Invalid nightly identity')
    packages = data['packages']
    require(len(packages) == len(TARGETS) and {p['target'] for p in packages} == TARGETS.keys(),
            'Incomplete Venture suite')
    for item in packages:
        target = item['target']
        name = f"Venture-{data['version']}-{target}.{TARGETS[target]}"
        require(item['name'] == name and type(item['bytes']) is int and 0 < item['bytes'] <= 2**31
                and re.fullmatch('[a-f0-9]{64}', item['sha256']), 'Invalid Venture archive')
    return number


def successful_runs(revision):
    # The workflow lives on nightly and may not exist on the default branch.
    page = 1
    while True:
        runs = remote(API + '/actions/runs?event=push&branch=nightly&status=success&head_sha='
                      + revision + f'&per_page=100&page={page}')['workflow_runs']
        yield from runs
        if len(runs) < 100:
            return
        page += 1


def verify(tag, previous=EMPTY):
    require(tag.startswith(PREFIX), 'Expected Venture suite tag')
    value = tag[len(PREFIX):]
    number = build(value)
    release = remote(API + '/releases/tags/' + tag)
    require(release['tag_name'] == tag and release['draft'] is False and release['prerelease'] is True
            and release['author']['login'] == 'github-actions[bot]' and release['published_at'],
            'Expected published Actions prerelease')
    assets = {a['name']: a for a in release['assets']}
    require(len(assets) == len(release['assets']) and 'suite.json' in assets, 'Missing or duplicate suite assets')
    base = DOWNLOAD + tag + '/'
    raw = read(base + 'suite.json', 64 * 1024)
    require(assets['suite.json']['digest'] == 'sha256:' + hashlib.sha256(raw).hexdigest()
            and assets['suite.json']['size'] == len(raw), 'Suite manifest mismatch')
    data = json.loads(raw)
    require(validate(data) == number and data['version'] == value, 'Wrong preview version')
    revision = data['revision']
    require(remote(API + '/commits/' + tag)['sha'] == revision, 'Wrong release revision')
    require(any(run['head_sha'] == revision and run['head_branch'] == 'nightly'
                and run['path'] == '.github/workflows/' + WORKFLOW and run['run_number'] == number
                and run['event'] == 'push' and run['conclusion'] == 'success'
                and (run['head_repository'] or {}).get('full_name') == REPO
                for run in successful_runs(revision)), 'No successful Nightly suite workflow')
    record = dict(format=1, channel='nightly', version=value, revision=revision,
                  published_at=release['published_at'], packages=data['packages'])
    datetime.fromisoformat(record['published_at'])
    newer(record, previous)
    for item in record['packages']:
        name = item['name']
        asset = assets.get(name)
        require(asset and asset['state'] == 'uploaded' and asset['size'] == item['bytes']
                and asset['digest'] == 'sha256:' + item['sha256'], 'Published archive mismatch')
        if record != previous:
            require(archive_identity(base + name) == item['sha256'], 'Downloaded archive mismatch')
    return record


def newer(candidate, prior):
    if not prior['packages']:
        return candidate
    require(candidate == prior or validate(candidate) > validate(prior), 'Refusing preview rollback or conflict')
    return candidate


def latest(path):
    pinned = json.loads(path.read_text())
    if pinned != EMPTY:
        validate(pinned)
    try:
        live = remote(LIVE)
    except HTTPError as error:
        if error.code != 404:
            raise
        return pinned
    if live == EMPTY:
        return pinned
    if pinned != EMPTY and validate(pinned) > validate(live):
        return pinned
    validate(live)
    return newer(live, pinned)


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def sync(path, releases, redeploy=False):
    previous = latest(path)
    eligible = [r['tag_name'] for r in releases if r['tag_name'].startswith(PREFIX)
                and not r['draft'] and r['prerelease']]
    if previous['packages']:
        eligible.append(PREFIX + previous['version'])
    if eligible and not redeploy:
        tags = {tag for tag in eligible}
        winning = max(build(tag[len(PREFIX):]) for tag in tags)
        chosen = [tag for tag in tags if build(tag[len(PREFIX):]) == winning]
        require(len(chosen) == 1, 'Conflicting Nightly builds')
        previous = verify(chosen[0], previous)
    write(path, previous)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    args = parser.parse_args()
    write(CATALOG, verify(args.tag, latest(CATALOG)))
