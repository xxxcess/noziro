"""Verify a public Venture preview and write only the direct-download catalog."""
import argparse
from datetime import datetime
import hashlib
from http.client import HTTPException
import json
import os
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
PLATFORMS = CATALOG.with_name('venture-platforms.json')
LIVE_PLATFORMS = LIVE.rsplit('/', 1)[0] + '/' + PLATFORMS.name
EMPTY = {'format': 1, 'packages': []}


def read(url, limit=8 << 20):
    request = Request(url, headers={'User-Agent': 'Noziro-distribution'})
    # Shared runners can exhaust GitHub's anonymous API quota. Scope the
    # workflow credential to the original upstream metadata request only.
    if url.startswith(API + '/') and (token := os.environ.get('GH_TOKEN')):
        request.add_unredirected_header('Authorization', 'Bearer ' + token)
    with urlopen(request, timeout=60) as response:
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


def validate(data, target=None):
    number = build(data['version'])
    require(type(data['format']) is int and data['format'] == 1 and data['channel'] == 'nightly'
            and data['version'].endswith('.g' + data['revision'])
            and re.fullmatch('[a-f0-9]{40}', data['revision']), 'Invalid nightly identity')
    packages = data['packages']
    expected = {target} if target else TARGETS.keys()
    require(isinstance(packages, list) and len(packages) == len(expected)
            and {p['target'] for p in packages} == expected,
            'Incomplete Venture suite')
    for item in packages:
        triple = item['target']
        name = f"Venture-{data['version']}-{triple}.{TARGETS[triple]}"
        require(item['name'] == name and type(item['bytes']) is int and 0 < item['bytes'] <= 2**31
                and re.fullmatch('[a-f0-9]{64}', item['sha256']), 'Invalid Venture archive')
    return number


def workflow_runs(revision, target):
    # The workflow lives on nightly and may not exist on the default branch.
    page = 1
    while True:
        status = '' if target else '&status=success'
        runs = remote(API + f'/actions/runs?event=push&branch=nightly{status}&head_sha='
                      + revision + f'&per_page=100&page={page}')['workflow_runs']
        yield from runs
        if len(runs) < 100:
            return
        page += 1


def published(run, target):
    if not target:
        return run['conclusion'] == 'success'
    if run['name'] != 'Venture Nightly':
        return False
    # Sibling jobs can still be running, or have failed. GitHub returns the
    # latest execution of each job by default, including on selective retries.
    expected = 'Publish / ' + target
    page = 1
    while True:
        jobs = remote(API + f"/actions/runs/{run['id']}/jobs?per_page=100&page={page}")['jobs']
        for job in jobs:
            if (job['name'] == expected or job['name'].endswith(' / ' + expected)) and (
                    job['run_id'] == run['id'] and job['head_sha'] == run['head_sha']
                    and job['status'] == 'completed' and job['conclusion'] == 'success'):
                return True
        if len(jobs) < 100:
            return False
        page += 1


def prefix(target):
    return f'venture-platform-{target}-v' if target else PREFIX


def verify(tag, previous=EMPTY, target=None):
    require(target is None or target in TARGETS, 'Unknown platform')
    require(tag.startswith(prefix(target)), 'Expected Venture suite tag')
    value = tag[len(prefix(target)):]
    number = build(value)
    release = remote(API + '/releases/tags/' + tag)
    require(release['tag_name'] == tag and release['draft'] is False and release['prerelease'] is True
            and release['author']['login'] == 'github-actions[bot]' and release['published_at'],
            'Expected published Actions prerelease')
    assets = {a['name']: a for a in release['assets']}
    require(len(assets) == len(release['assets']) and 'suite.json' in assets, 'Missing or duplicate suite assets')
    if target:
        require(all(a['state'] == 'uploaded' and a['uploader']['login'] == 'github-actions[bot]'
                    for a in assets.values()), 'Expected published Actions assets')
    base = DOWNLOAD + tag + '/'
    raw = read(base + 'suite.json', 64 * 1024)
    require(assets['suite.json']['digest'] == 'sha256:' + hashlib.sha256(raw).hexdigest()
            and assets['suite.json']['size'] == len(raw), 'Suite manifest mismatch')
    data = json.loads(raw)
    require(validate(data, target) == number and data['version'] == value, 'Wrong preview version')
    revision = data['revision']
    require(remote(API + '/commits/' + tag)['sha'] == revision, 'Wrong release revision')
    require(any(run['head_sha'] == revision and run['head_branch'] == 'nightly'
                and run['path'] == '.github/workflows/' + WORKFLOW and run['run_number'] == number
                and run['event'] == 'push'
                and (run['head_repository'] or {}).get('full_name') == REPO
                and published(run, target)
                for run in workflow_runs(revision, target)), 'No successful Nightly publication')
    record = dict(format=1, channel='nightly', version=value, revision=revision,
                  published_at=release['published_at'], packages=data['packages'])
    check_timestamp(record, target)
    newer(record, previous, target)
    for item in record['packages']:
        name = item['name']
        asset = assets.get(name)
        require(asset and asset['state'] == 'uploaded' and asset['size'] == item['bytes']
                and asset['digest'] == 'sha256:' + item['sha256'], 'Published archive mismatch')
        if record != previous:
            require(archive_identity(base + name) == item['sha256'], 'Downloaded archive mismatch')
    return record


def check_timestamp(record, target):
    timestamp = record['published_at']
    datetime.fromisoformat(timestamp)
    if target:
        require(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z', timestamp),
                'Invalid platform publication time')


def newer(candidate, prior, target=None):
    if not prior['packages']:
        return candidate
    require(candidate == prior or validate(candidate, target) > validate(prior, target),
            'Refusing preview rollback or conflict')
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


def latest_platforms(path):
    # Recover independently from Pages even if this checkout has no pins yet.
    catalogs = [json.loads(path.read_text())] if path.is_file() else []
    try:
        catalogs.append(remote(LIVE_PLATFORMS))
    except HTTPError as error:
        if error.code != 404:
            raise
    result = {}
    for catalog in catalogs:
        require(type(catalog['format']) is int and catalog['format'] == 1
                and isinstance(catalog['platforms'], dict), 'Invalid platform catalog')
        for target, record in catalog['platforms'].items():
            require(target in TARGETS, 'Unknown platform')
            number = validate(record, target)
            check_timestamp(record, target)
            if target not in result or number >= validate(result[target], target):
                result[target] = newer(record, result.get(target, EMPTY), target)
    return dict(format=1, platforms=result)


def sync_platforms(path, releases, redeploy=False):
    catalog = latest_platforms(path)
    platforms = catalog['platforms']
    if redeploy:
        return write(path, catalog)
    releases = tuple(releases)
    for target in TARGETS:
        previous = platforms.get(target, EMPTY)
        floor = validate(previous, target) if previous != EMPTY else 0
        candidates = {}
        for release in releases:
            tag = release['tag_name']
            if not tag.startswith(prefix(target)) or release['draft'] or not release['prerelease']:
                continue
            try:
                number = build(tag[len(prefix(target)):])
            except ValueError:
                continue
            if number > floor:
                candidates.setdefault(number, set()).add(tag)
        # An incomplete or damaged release must not suppress a sibling platform.
        for number in sorted(candidates, reverse=True):
            tags = candidates[number]
            try:
                require(len(tags) == 1, 'Conflicting Nightly builds')
                platforms[target] = verify(next(iter(tags)), previous, target)
                break
            except (ValueError, KeyError, TypeError, OSError, HTTPException, RecursionError) as error:
                print(f'::warning::Skipped {target} Nightly {number} ({type(error).__name__})')
    write(path, catalog)


def pin(tag):
    for target in TARGETS:
        if tag.startswith(prefix(target)):
            catalog = latest_platforms(PLATFORMS)
            platforms = catalog['platforms']
            platforms[target] = verify(tag, platforms.get(target, EMPTY), target)
            write(PLATFORMS, catalog)
            return
    write(CATALOG, verify(tag, latest(CATALOG)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    args = parser.parse_args()
    pin(args.tag)
