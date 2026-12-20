"""Pull only stable native desktop archives from the Fleetworks release publisher."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

UPSTREAM = 'xxxcess/argos-osint'
DEST = 'xxxcess/noziro'
MAC = ('aarch64-apple-darwin', 'x86_64-apple-darwin')
LINUX = 'x86_64-unknown-linux-gnu'
CATALOG = Path('site/catalog/index.json')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def gh(*args):
    return subprocess.check_output(['gh', *map(str, args)], text=True)


def api(endpoint):
    return json.loads(gh('api', endpoint))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def selection(release, inventory):
    plan = inventory['plan']
    tag = release['tag_name']
    require(re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag) and
            release['draft'] is False and release['prerelease'] is False and
            inventory['format'] == 2 and plan['channel'] == 'stable' and
            plan['prerelease'] is False and plan['tag'] == tag and
            tag == 'v' + plan['version'] and re.fullmatch('[a-f0-9]{40}', plan['head']),
            'Expected matching stable inventory')
    targets = list(MAC) if plan['native'] is True else []
    if plan.get('native_linux') is True:
        targets.append(LINUX)
    hashes = inventory['assets']
    listed = [item['name'] for item in release['assets']]
    output = []
    for target in targets:
        ext = '.tar.gz' if target == LINUX else '.zip'
        pattern = 'Fleetworks-' + re.escape(plan['version']) + r'-[a-zA-Z0-9._-]+-' + re.escape(target + ext)
        names = [key for key in hashes if re.fullmatch(pattern, key)]
        require(len(names) == 1, 'Missing or ambiguous desktop archive for ' + target)
        archive = names[0]
        files = [archive, archive + '.sha256', archive.removesuffix(ext) + '.manifest.json']
        for name in files:
            require(listed.count(name) == 1 and re.fullmatch('[0-9a-f]{64}', hashes[name]),
                    'Invalid or missing asset ' + name)
        output.append((target, files))
    return output


def verify(folder, inventory, target, names):
    for name in names:
        require(digest(folder / name) == inventory['assets'][name], 'Inventory mismatch ' + name)
    archive, checksum, manifest = names
    expected = inventory['assets'][archive]
    require((folder / checksum).read_text().split()[:1] == [expected], 'Checksum mismatch')
    meta = json.loads((folder / manifest).read_text())
    plan = inventory['plan']
    require(meta['target'] == target and meta['revision'] == plan['head'] and
            meta['version'] == plan['version'] and meta['profile'] == 'release' and
            meta['dirty'] is False, 'Invalid native manifest')
    return dict(name=archive, target=target, sha256=expected, bytes=(folder / archive).stat().st_size)


def fetch(repo, tag, folder, files):
    gh('release', 'download', tag, '--repo', repo, '--dir', folder,
       *[arg for name in files for arg in ('--pattern', name)])


def catalog(release):
    if not release:
        return {'format': 1, 'packages': []}
    record = next(a for a in release['assets'] if a['name'] == 'desktop.json')
    data = json.loads(gh('api', 'repos/'+DEST+'/releases/assets/'+str(record['id']),
                         '-H', 'Accept: application/octet-stream'))
    require(data['tag'] == release['tag_name'] and data['format'] == 1, 'Catalog mismatch')
    assets = {a['name']: a for a in release['assets']}
    for item in data['packages']:
        asset = assets[item['name']]
        require(asset['digest'] == 'sha256:'+item['sha256'] and asset['size'] == item['bytes'],
                'Published asset mismatch')
    return data


def stable(repo):
    releases = api('repos/'+repo+'/releases?per_page=100')
    return [r for r in releases if not r['draft'] and not r['prerelease']
            and re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', r['tag_name'])]


def main():
    require(os.environ['GITHUB_REPOSITORY'] == DEST, 'Wrong repository')
    previous = next(iter(stable(DEST)), None)
    last = catalog(previous)
    for release in stable(UPSTREAM):
        tag = release['tag_name']
        if previous and tuple(map(int, tag[1:].split('.'))) <= tuple(map(int, last['tag'][1:].split('.'))):
            break
        if not any(a['name'] == 'release.json' for a in release['assets']):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            fetch(UPSTREAM, tag, folder, ['release.json'])
            inventory = json.loads((folder/'release.json').read_text())
            selected = selection(release, inventory)
            if not selected:
                continue
            packages = []
            for target, names in selected:
                fetch(UPSTREAM, tag, folder, names)
                packages.append(verify(folder, inventory, target, names))
            data = dict(format=1, tag=tag, revision=inventory['plan']['head'], packages=packages)
            (folder/'desktop.json').write_text(json.dumps(data, indent=2)+'\n')
            source = 'https://github.com/'+UPSTREAM+'/releases/tag/'+tag
            gh('release', 'create', tag, '--repo', DEST, '--target', os.environ['GITHUB_SHA'],
               '--draft', '--title', 'Fleetworks Desktop '+tag,
               '--notes', 'Combined macOS and/or Linux desktop archives. These may be unsigned. '
               'See the [original release]('+source+') for notes and the full source inventory.',
               *sorted(folder.iterdir()))
            draft = next(
                r for r in api('repos/'+DEST+'/releases?per_page=100') if r['tag_name']==tag and r['draft'])
            remote = {a['name']:a['digest'] for a in draft['assets']}
            require(remote == {p.name:'sha256:'+digest(p) for p in folder.iterdir()}, 'Upload mismatch')
            gh('release', 'edit', tag, '--repo', DEST, '--draft=false')
            last = data
            break
    CATALOG.write_text(json.dumps(last, indent=2)+'\n')
    print('Public desktop catalog:', last.get('tag','no stable native inventory'))


if __name__ == '__main__':
    main()
