import hashlib, os, sqlite3, subprocess, sys, tempfile, unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch
from checksum_finder import catalogue as cat, config
from checksum_finder.hashing import hash_file, Cancelled
from checksum_finder.search import Criteria, live, reference, verify

class FinderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name); self.root=self.base/'files'; self.root.mkdir()
        self.a=self.root/'Example.ZIP'; self.a.write_bytes(b'abc'); self.b=self.root/'copy.bin'; self.b.write_bytes(b'abc'); self.c=self.root/'empty'; self.c.touch()
        self.sub=self.root/'sub'; self.sub.mkdir(); (self.sub/'other.txt').write_bytes(b'xyz')
        self.sha=hashlib.sha256(b'abc').hexdigest(); self.dbpath=self.base/'db.sqlite'
        self.cfg=config.DEFAULTS|{'database':str(self.dbpath),'workers':2}
        cat.initialize(self.dbpath); self.ctx=cat.connect(self.dbpath); self.db,self.meta=self.ctx.__enter__(); cat.add_root(self.db,self.root,'test')
    def tearDown(self): self.ctx.__exit__(None,None,None); self.tmp.cleanup()
    def scan(self,**kwargs): return cat.index_root(self.db,cat.roots(self.db)[0],self.cfg,**kwargs)
    def query(self,**kwargs): return cat.search(self.db,Criteria(**kwargs))
    def test_vectors(self):
        self.assertEqual(hash_file(self.a),self.sha); self.assertEqual(hash_file(self.c),hashlib.sha256(b'').hexdigest())
        self.a.write_bytes(b'a'*(3*1024*1024+1)); self.assertEqual(hash_file(self.a),hashlib.sha256(self.a.read_bytes()).hexdigest())
    def test_changed_before(self):
        s=self.a.stat(); self.a.write_bytes(b'new size'); self.assertRaises(OSError,hash_file,self.a,s)
    def test_reference(self):
        c=reference(Criteria(),self.a); self.assertEqual(c.size,3); self.assertEqual(c.sha,self.sha)
        r,e=live([self.root],c); self.assertEqual(len(r),2); self.assertFalse(e)
    def test_manual_no_hash(self):
        with patch('checksum_finder.search.hash_file',side_effect=AssertionError): self.assertEqual(len(live([self.root],Criteria(name='example'))[0]),1)
    def test_criteria(self):
        for c,n in [(Criteria(name='example.zip',exact=True),1),(Criteria(name='example.zip',exact=True,case_sensitive=True),0),(Criteria(glob='*.ZIP'),1),(Criteria(ext='zip',min_size=3,max_size=3),1),(Criteria(path_contains='sub',size=3),1),(Criteria(size=0),1),(Criteria(after='2999-01-01'),0)]: self.assertEqual(len(live([self.root],c)[0]),n)
    def test_invalid(self):
        for kw in ({'sha':'abc'},{'size':-1},{'min_size':5,'max_size':1},{'after':'no'}): self.assertRaises(ValueError,Criteria,**kw)
    def test_multiple_parallel(self):
        for w in (1,4): self.assertEqual(len(live([self.root,self.sub],Criteria(sha=self.sha),workers=w)[0]),2)
    def test_nonrecursive(self): self.assertEqual(len(live([self.root],Criteria(),recursive=False)[0]),3)
    def test_exclude(self): self.assertEqual(len(live([self.root],Criteria(),exclude=['sub','*.bin'])[0]),2)
    def test_links(self):
        try: (self.root/'link').symlink_to(self.a); (self.root/'loop').symlink_to(self.root,target_is_directory=True)
        except OSError: self.skipTest('symlinks unavailable')
        self.assertEqual(len(live([self.root],Criteria())[0]),4); self.assertRaises(OSError,hash_file,self.root/'link')
    def test_missing_live(self): self.assertTrue(live([self.base/'absent'],Criteria())[1])
    def test_index_cache(self):
        self.assertEqual(self.scan()['hashed'],4); self.assertEqual(self.scan()['reused'],4); self.assertEqual(self.scan(force=True)['hashed'],4)
        self.assertEqual(len(self.query(sha=self.sha)),2); self.assertIn('cached',self.query(sha=self.sha)[0].status)
    def test_incremental(self):
        self.scan(); self.a.rename(self.root/'renamed'); self.b.write_bytes(b'changed'); self.c.unlink(); (self.root/'new').write_bytes(b'abc')
        r=self.scan(); self.assertEqual(r['hashed'],3); self.assertEqual(r['reused'],1); self.assertEqual(cat.info(self.db)['missing'],2); self.assertEqual(len(self.query(sha=self.sha)),2)
    def test_unavailable(self):
        self.scan(); self.root.rename(self.base/'offline'); self.assertTrue(self.scan()['errors']); self.assertEqual(len(self.query(sha=self.sha)),2); self.assertIn('unavailable',self.query(sha=self.sha)[0].status)
        self.root.mkdir(); self.assertTrue(self.scan()['errors']); self.assertEqual(cat.info(self.db)['missing'],0)
    def test_cancel_rollback(self):
        self.scan(); self.a.unlink(); ev=Event(); ev.set(); self.assertRaises(Cancelled,self.scan,stop=ev); self.assertEqual(cat.info(self.db)['missing'],0)
    def test_partial_scan(self):
        self.scan(); self.a.unlink()
        def fake_walk(root,recursive,exclude,protected,error,stop):
            error(root,OSError('simulated access error')); yield self.b,self.b.stat()
        with patch('checksum_finder.catalogue.walk',fake_walk): self.assertTrue(self.scan()['errors'])
        self.assertEqual(cat.info(self.db)['missing'],0); self.assertEqual(cat.info(self.db)['uncertain'],3)
    def test_error_invalidates_changed_hash(self):
        self.scan(); self.a.write_bytes(b'changed')
        with patch('checksum_finder.catalogue.hash_many',side_effect=OSError('simulated')): self.scan()
        r=self.query(name='example')[0]; self.assertIsNone(r.sha256); self.assertIn('uncertain',r.status)
    def test_verification(self):
        self.scan(); r=self.query(name='example')[0]; self.a.write_bytes(b'changed'); self.assertIn('differs',verify(r).status)
    def test_db_identity(self):
        with self.assertRaises(ValueError):
            with cat.connect(self.dbpath,'bad'): pass
        self.assertRaises(FileExistsError,cat.initialize,self.dbpath)
        with self.assertRaises(OSError):
            with cat.connect(self.base/'no.sqlite'): pass
        self.assertFalse((self.base/'no.sqlite').exists())
    def test_overlap(self): self.assertRaises(ValueError,cat.add_root,self.db,self.sub,'sub')
    def test_protected(self):
        p=self.root/'catalogue.sqlite'; cat.initialize(p); self.cfg['database']=str(p)
        self.scan(); self.assertFalse(self.query(name='catalogue.sqlite'))
    def test_concurrent_writer(self):
        with cat.connect(self.dbpath) as (other,_):
            other.execute('PRAGMA busy_timeout=10')
            with cat.transaction(self.db): self.assertRaises(sqlite3.OperationalError,cat.add_root,other,self.base,'another')
    def test_config(self):
        with patch('checksum_finder.config.config_path',return_value=self.base/'config'/'config.json'):
            config.save(self.cfg|{'database_uuid':self.meta['uuid']}); self.assertEqual(config.load()['workers'],2)
    def test_catalogue_filters(self):
        self.scan(); self.assertEqual(len(self.query(ext='zip',size=3)),1); self.assertEqual(len(self.query(name='EXAMPLE')),1); self.assertEqual(len(self.query(name='EXAMPLE',case_sensitive=True)),0)
    def test_cli_legacy(self):
        env=os.environ|{'XDG_CONFIG_HOME':str(self.base/'config')}
        p=subprocess.run([sys.executable,'main.py','--root',str(self.root),'--sha',self.sha],capture_output=True,text=True,env=env); self.assertEqual(p.returncode,0,p.stderr); self.assertEqual(len(p.stdout.splitlines()),2)
    def test_cli_interactive(self):
        p=subprocess.run([sys.executable,'main.py'],input='12\n0\n',capture_output=True,text=True); self.assertEqual(p.returncode,0); self.assertIn('Checksum Finder 0.2.0',p.stdout)
if __name__=='__main__': unittest.main()
