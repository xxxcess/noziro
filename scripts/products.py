"""Fleetworks product inventory format 3. Validate before using any URLs or filenames."""
import re

TRIPLE = r'(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)'
FIELDS = set('product version channel os arch format revision url bytes unpacked_bytes staging_bytes '
             'sha256 signature minimum_os launcher_min launcher_max protocol_min protocol_max '
             'schema dependencies notes rollout'.split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def version(value, channel='stable'):
    require(channel in ('stable', 'dev', 'nightly'), 'Invalid channel')
    tail = '' if channel == 'stable' else rf'-{channel}\.([1-9]\d*)\.g[0-9a-f]{{40}}'
    match = re.fullmatch(f'({TRIPLE}){tail}', value, flags=re.ASCII)
    require(match, 'Invalid product version')
    return (*map(int, match[1].split('.')), *map(int, match.groups()[1:]))


def targets(product):
    mac, linux = ('dmg', ['deb', 'run']) if product == 'venture' else ('zip', ['zip'])
    return {('macos', 'aarch64', mac), ('macos', 'x86_64', mac),
            *(('linux', 'x86_64', ext) for ext in linux)}


def platform(item):
    return item['os'], item['arch'], item['format']


def inventory(data, channel, previous=None):
    """Require one complete release per product, in dependency order."""
    require(set(data) == {'format', 'packages'} and data['format'] == 3
            and isinstance(data['packages'], list) and data['packages'], 'Invalid product inventory')
    groups = {}
    names = set()
    for item in data['packages']:
        require(set(item) == FIELDS, 'Invalid package fields')
        product, name = item['product'], item['signature']
        require(product in ('venture', 'bbk', 'vigil') and item['channel'] == channel,
                'Unexpected product or channel')
        version(item['version'], channel)
        require(re.fullmatch('[0-9a-f]{40}', item['revision']) and
                (channel == 'stable' or item['version'].endswith('.g' + item['revision'])),
                'Invalid source revision')
        system = 'apple-darwin' if item['os'] == 'macos' else 'unknown-linux-gnu'
        expected = f"{product}-{item['version']}-{item['arch']}-{system}.{item['format']}"
        require(platform(item) in targets(product) and len(name) <= 200 and name == expected
                and name not in names, 'Invalid package name')
        names.add(name)
        release = 'https://github.com/xxxcess/argos-osint/releases/'
        require(item['url'] == release + 'download/v' + item['version'] + '/' + name
                and item['notes'] == release + 'tag/v' + item['version'], 'Invalid release URL')
        minimum = (r'glibc ' if item['os'] == 'linux' else '') + r'[0-9]+(?:\.[0-9]+){1,2}'
        require(re.fullmatch(r'[0-9a-f]{64}', item['sha256']) and
                item['rollout'] in ('paused', 'active') and
                re.fullmatch(minimum, item['minimum_os']), 'Invalid package details')
        for field in ('bytes', 'unpacked_bytes', 'staging_bytes', 'protocol_min', 'protocol_max', 'schema'):
            require(type(item[field]) is int and 0 < item[field] <= 2**53 - 1, 'Invalid ' + field)
        require(version(item['launcher_min']) <= version(item['launcher_max']) and
                item['protocol_min'] <= item['protocol_max'], 'Invalid compatibility range')
        deps = item['dependencies']
        require(isinstance(deps, list) and len(set(deps)) == len(deps)
                and product not in deps and set(deps) <= groups.keys(), 'Invalid dependency order')
        group = groups.setdefault(product, {})
        require(platform(item) not in group, 'Duplicate product target')
        if group:
            first = next(iter(group.values()))
            require(all(first[k] == item[k] for k in ('version', 'revision', 'dependencies', 'schema')),
                    'Mixed product release')
        group[platform(item)] = item

    for product, group in groups.items():
        require(group.keys() == targets(product), 'Incomplete target set for ' + product)
        for item in group.values():
            for dep in item['dependencies']:
                require(item['rollout'] != 'active' or any(
                    candidate['rollout'] == 'active' and key[:2] == platform(item)[:2]
                    for key, candidate in groups[dep].items()), 'Unavailable dependency')
    if previous:
        for old in previous['packages']:
            require(old['product'] in groups, 'Missing previously published product')
            new = groups[old['product']][platform(old)]
            require(version(new['version'], channel) >= version(old['version'], channel)
                    and new['schema'] >= old['schema'], 'Product rollback')
            if version(new['version'], channel) == version(old['version'], channel):
                require(all(old[k] == new[k] for k in FIELDS - {'rollout'}),
                        'Existing product version changed')
    return groups
