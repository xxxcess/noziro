"""Validate the independent Embedded and Assistant pack inventory."""
import json
import re

from products import require, version

TARGETS = {'x86_64-unknown-linux-gnu', 'x86_64-apple-darwin', 'aarch64-apple-darwin'}
PRODUCTS = {'embedded', 'assistant'}
PACKAGE_FIELDS = set('product version revision target signature bytes sha256 unpacked_bytes files'.split())
FILE_FIELDS = set('owner bytes sha256 executable version'.split())


def read(path, channel):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), 'Duplicate pack metadata key')
        return result

    return inventory(json.loads(path.read_bytes(), object_pairs_hook=unique), channel)


def validate_files(item):
    files = item['files']
    require(isinstance(files, dict) and 0 < len(files) <= 4096, 'Invalid pack file count')
    linux = item['target'] == 'x86_64-unknown-linux-gnu'
    host = 'bin/argos-api-host' if linux else 'Contents/MacOS/argos-api-host'
    resources = 'share/fleetworks/resources/' if linux else 'Contents/Resources/'
    embedded = {host, resources + 'models/dense/analysis-deep-sets.json',
                resources + 'models/vigil/v1.json'}
    assistant = resources + 'inbox-qa-pack/'
    worker = assistant + 'bin/fleetworks-assistant-bert'
    source = ('share/fleetworks/' if linux else resources) + 'fleetworks-manifest.json'
    executables = {host, worker, worker + '-listener'}
    folded = sorted(name.casefold() + '/' for name in files)
    require(not any(b.startswith(a) for a, b in zip(folded, folded[1:])), 'Ambiguous pack file')
    total = 0
    for name, row in files.items():
        parts = name.split('/')
        require(re.fullmatch(r'[a-zA-Z0-9_.+/-]+', name)
                and not {'', '.', '..'}.intersection(parts),
                'Invalid pack path')
        require(set(row) == FILE_FIELDS and row['owner'] == item['product']
                and row['version'] == item['version'] and row['executable'] is (name in executables)
                and type(row['bytes']) is int and row['bytes'] > 0
                and re.fullmatch('[0-9a-f]{64}', row['sha256']), 'Invalid pack file receipt')
        if item['product'] == 'assistant':
            require(name == source or name.startswith(assistant), 'Invalid Assistant file')
        else:
            require(name in embedded or name.startswith(resources + 'datasets/'), 'Invalid Embedded file')
        total += row['bytes']
    if item['product'] == 'embedded':
        require(host in files, 'Missing Embedded host')
    else:
        require({source, assistant + 'manifest.json', worker} <= files.keys()
                and files[source]['bytes'] <= 256 * 1024, 'Invalid Assistant manifest or worker')
    require(type(item['unpacked_bytes']) is int and 0 < total == item['unpacked_bytes'] <= 4 << 30,
            'Invalid unpacked pack size')


def inventory(data, channel):
    require(set(data) == {'format', 'channel', 'packages'} and data['format'] == 1
            and data['channel'] == channel and isinstance(data['packages'], list)
            and len(data['packages']) == len(PRODUCTS) * len(TARGETS), 'Incomplete pack inventory')
    packages = {}
    first = data['packages'][0]
    version(first['version'], channel)
    require(re.fullmatch('[0-9a-f]{40}', first['revision'])
            and (channel == 'stable' or first['version'].endswith('.g' + first['revision'])),
            'Invalid pack revision')
    for item in data['packages']:
        require(set(item) == PACKAGE_FIELDS and item['product'] in PRODUCTS and item['target'] in TARGETS
                and item['version'] == first['version'] and item['revision'] == first['revision'],
                'Mixed or unknown pack release')
        name = f"{item['product']}-{item['version']}-{item['target']}.zip"
        require(item['signature'] == name and len(name) <= 200 and name not in packages
                and type(item['bytes']) is int and 0 < item['bytes'] <= 2 << 30
                and re.fullmatch('[0-9a-f]{64}', item['sha256']), 'Invalid pack target')
        validate_files(item)
        packages[name] = item
    return packages
