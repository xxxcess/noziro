import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import distribute as d


class Distribution(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = dict(channel='stable', tag='v1.0.0', prerelease=False,
                         version='1.0.0', head='c'*40, native=True, native_linux=True)
        self.files = {}
        for target in (*d.MAC, d.LINUX):
            base = 'Fleetworks-1.0.0-cccccccccccc-12.1-' + target
            name = base + ('.zip' if target in d.MAC else '.tar.gz')
            self.files[name] = b'test package'
            self.files[name+'.sha256'] = hashlib.sha256(self.files[name]).hexdigest().encode()
            self.files[base+'.manifest.json'] = json.dumps(dict(target=target, version='1.0.0',
                dirty=False, profile='release', revision='c'*40)).encode()
        self.inv = dict(format=2, plan=self.plan, assets={k:hashlib.sha256(v).hexdigest() for k,v in self.files.items()})
        self.release = dict(tag_name='v1.0.0', prerelease=False, draft=False,
            assets=[{'name':k} for k in [*self.files,'release.json']])
        for k,v in self.files.items():
            (self.root/k).write_bytes(v)

    def test_all_targets(self):
        selected = d.selection(self.release,self.inv)
        self.assertEqual(len(selected),3)
        for target,files in selected:
            self.assertEqual(d.verify(self.root,self.inv,target,files)['bytes'],12)

    def test_reject_prerelease(self):
        self.release['prerelease']=True
        self.assertRaises(ValueError,d.selection,self.release,self.inv)

    def test_partial(self):
        self.release['assets'].pop(0)
        self.assertRaises(ValueError,d.selection,self.release,self.inv)

    def test_corrupt(self):
        target, files = d.selection(self.release,self.inv)[0]
        (self.root/files[0]).write_bytes(b'corrupted')
        self.assertRaises(ValueError,d.verify,self.root,self.inv,target,files)

    def test_dirty_manifest(self):
        target, files = d.selection(self.release,self.inv)[0]
        path=self.root/files[2]
        path.write_text(json.dumps(dict(json.loads(path.read_text()),dirty=True)))
        self.inv['assets'][files[2]]=d.digest(path)
        self.assertRaises(ValueError,d.verify,self.root,self.inv,target,files)

    def test_draft_publish_and_no_repeat(self):
        published=[]
        dest=self.root/'catalog.json'
        def fetch(repo,tag,folder,names):
            for name in names:
                (folder/name).write_bytes(json.dumps(self.inv).encode() if name=='release.json' else self.files[name])
        def gh(*args):
            if args[0]=='api':
                return published[0]['record']
            if args[1]=='create':
                paths=[p for p in args if isinstance(p,Path)]
                published.append(dict(tag_name='v1.0.0', draft=True, prerelease=False,
                    record=next(p.read_text() for p in paths if p.name=='desktop.json'),
                    assets=[dict(name=p.name,digest='sha256:'+d.digest(p),id=1,size=p.stat().st_size) for p in paths]))
            elif args[1]=='edit':
                published[0]['draft']=False
            else:
                raise AssertionError(args)
        with patch.dict(d.os.environ,GITHUB_REPOSITORY=d.DEST,GITHUB_SHA='b'*40),patch.object(d,'CATALOG',dest),patch.object(d,'api',side_effect=lambda p: published if d.DEST in p else [self.release]),patch.object(d,'gh',side_effect=gh),patch.object(d,'fetch',side_effect=fetch):
            d.main()
            d.main()
            self.assertEqual(len(published),1)
            self.assertEqual(len(json.loads(dest.read_text())['packages']),3)
