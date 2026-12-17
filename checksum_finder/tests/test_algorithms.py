"""Four-digest hashing, legacy database compatibility, and coverage boundaries."""
import hashlib, json, sqlite3, tempfile, unittest, uuid
from pathlib import Path
from unittest.mock import patch, Mock
from checksum_finder import catalogue as cat, config, exports, duplicates
from checksum_finder.cli import run_search, parser
from checksum_finder.hashing import hash_many, hash_file, detect, ALGORITHMS, validate_algorithms
from checksum_finder.search import Criteria, live, verify

class Algorithms(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name); self.root=self.base/'files'; self.root.mkdir()
        self.a=self.root/'a'; self.a.write_bytes(b'abc'); self.b=self.root/'b'; self.b.write_bytes(b'abc')
        self.p=self.base/'db.sqlite'; self.cfg=config.DEFAULTS|{'database':str(self.p)}
        self.expected={a:hashlib.new(a,b'abc',usedforsecurity=False).hexdigest() for a in ALGORITHMS}
    def initialize(self):
        cat.initialize(self.p)
        with cat.connect(self.p) as (db,m):
            self.cfg['database_uuid']=m['uuid']; cat.add_root(db,self.root,'test')
    def legacy(self):
        with sqlite3.connect(self.p) as db:
            db.executescript(cat.SCHEMA)
            self.cfg['database_uuid']=str(uuid.uuid4())
            db.executemany('INSERT INTO metadata VALUES (?,?)',[('uuid',self.cfg['database_uuid']),('schema','1'),('created',cat.now())])
            st=self.root.stat(); db.execute('INSERT INTO locations(path,label,identity,status) VALUES (?,?,?,?)',(str(self.root),'test',cat.root_identity(st),'indexed'))
            for p in (self.a,self.b):
                s=p.stat(); db.execute('INSERT INTO files VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',(1,p.name,p.name,'',s.st_size,s.st_mtime_ns,s.st_ctime_ns,str(s.st_dev),str(s.st_ino),self.expected['sha256'],cat.now(),cat.now(),'indexed'))
    def scan(self,**kw):
        with cat.connect(self.p) as (db,m): return cat.index_root(db,cat.roots(db)[0],self.cfg,**kw)
    def test_known_vectors(self):
        self.assertEqual(hash_many(self.a),self.expected)
        self.assertEqual(hash_many(self.a,algorithms=('md5',)),{'md5':self.expected['md5']})
        self.a.write_bytes(b''); self.assertEqual(hash_many(self.a),{a:hashlib.new(a,b'',usedforsecurity=False).hexdigest() for a in ALGORITHMS})
        self.a.write_bytes(b'xyz'*(1024*1024)); self.assertEqual(hash_many(self.a),{a:hashlib.new(a,self.a.read_bytes(),usedforsecurity=False).hexdigest() for a in ALGORITHMS})
    def test_single_open(self):
        import os
        with patch('checksum_finder.hashing.os.open',wraps=os.open) as op:
            self.assertEqual(hash_many(self.a),self.expected); self.assertEqual(op.call_count,1)
    def test_detect_and_reject(self):
        for a,d in self.expected.items():
            self.assertEqual(detect(d.upper()),a); self.assertEqual(Criteria(sha=d.upper()).sha,d)
        for bad in ('g'*32,'a'*31,'a'*65,'','a '*32): self.assertRaises(ValueError,detect,bad)
        for bad in ([],['md5','md5'],['sha3'],[[]],'md5'): self.assertRaises(ValueError,validate_algorithms,bad)
    def test_live_four_algorithms(self):
        for a,d in self.expected.items():
            rows,errors=live([self.root],Criteria(sha=d)); self.assertFalse(errors); self.assertEqual(len(rows),2)
            for r in rows:
                self.assertEqual(getattr(r,a),d); self.assertTrue(all(getattr(r,b) is None for b in ALGORITHMS if b!=a))
    def test_catalogue_four_algorithms(self):
        self.initialize(); self.assertEqual(self.scan()['hashed'],2); self.assertEqual(self.scan()['reused'],2)
        with cat.connect(self.p,readonly=True) as (db,m):
            self.assertEqual(m['schema'],'2'); self.assertEqual(cat.info(db)['algorithm_counts'],dict.fromkeys(ALGORITHMS,2))
            for a,d in self.expected.items(): self.assertEqual(len(cat.search(db,Criteria(sha=d))),2)
    def test_migration_preserves_data_and_backup(self):
        self.legacy()
        with cat.connect(self.p,readonly=True) as (db,m):
            self.assertEqual(m['schema'],'1'); self.assertEqual(len(cat.search(db,Criteria(sha=self.expected['sha256']))),2); self.assertEqual(cat.unhashed_count(db,'md5'),2)
        self.assertFalse(list(self.base.glob('*.bak')))
        with cat.connect(self.p,self.cfg['database_uuid']) as (db,m):
            self.assertEqual(m['schema'],'2'); self.assertEqual(len(cat.search(db,Criteria(sha=self.expected['sha256']))),2)
            self.assertEqual(cat.info(db)['algorithm_counts']['md5'],0)
        backups=list(self.base.glob('*.bak')); self.assertEqual(len(backups),1)
        with cat.connect(backups[0],readonly=True) as (db,m): self.assertEqual(m['schema'],'1'); self.assertEqual(m['uuid'],self.cfg['database_uuid']); self.assertEqual(cat.info(db)['files'],2)
        self.assertEqual(self.scan()['hashed'],2); self.assertEqual(self.scan()['reused'],2)
        self.assertEqual(len(list(self.base.glob('*.bak'))),1)
    def test_migration_backup_failure(self):
        self.legacy()
        with patch('checksum_finder.catalogue.backup',side_effect=OSError('simulated')):
            with self.assertRaises(OSError):
                with cat.connect(self.p): pass
        with cat.connect(self.p,readonly=True) as (db,m): self.assertEqual(m['schema'],'1'); self.assertEqual(cat.info(db)['files'],2)
    def test_incomplete_coverage_report(self):
        self.legacy(); rows,errs=run_search(parser().parse_args(['catalogue','search','--checksum',self.expected['md5']]),self.cfg)
        self.assertFalse(rows); self.assertIn('2 records lack MD5',errs[0][1])
    def test_incremental_subset_and_stale_digests(self):
        self.initialize(); self.cfg['algorithms']=['sha256']; self.scan(); self.assertEqual(self.scan()['reused'],2)
        self.cfg['algorithms']=['md5']; self.assertEqual(self.scan()['hashed'],2)
        with cat.connect(self.p,readonly=True) as (db,m):
            self.assertEqual(cat.info(db)['algorithm_counts'],{'md5':2,'sha1':0,'sha256':2,'sha512':0})
        self.a.write_bytes(b'changed'); self.scan()
        with cat.connect(self.p,readonly=True) as (db,m):
            r=cat.search(db,Criteria(name='a',exact=True))[0]; self.assertIsNone(r.sha256); self.assertEqual(r.md5,hashlib.md5(b'changed',usedforsecurity=False).hexdigest())
            self.assertEqual(cat.unhashed_count(db,'sha256'),1); self.assertTrue(duplicates.groups(db)[1])
    def test_offline_backfill(self):
        self.legacy(); self.root.rename(self.base/'offline'); self.assertTrue(self.scan()['errors'])
        with cat.connect(self.p,readonly=True) as (db,m):
            self.assertEqual(len(cat.search(db,Criteria(sha=self.expected['sha256']))),2); self.assertEqual(cat.unhashed_count(db,'sha512'),2)
    def test_verification_updates_all_digests(self):
        r=live([self.root],Criteria(sha=self.expected['md5']))[0][0]; self.a.write_bytes(b'new')
        v=verify(r); self.assertIn('differs',v.status); self.assertEqual({a:getattr(v,a) for a in ALGORITHMS},hash_many(self.a))
    def test_exports(self):
        r=verify(live([self.root],Criteria(name='a'))[0][0]);
        p=exports.export(self.base/'json','json',[r]); self.assertEqual({a:json.loads(p.read_text())[0][a] for a in ALGORITHMS},self.expected)
        for a in ALGORITHMS:
            p=exports.export(self.base/a,'manifest' if a=='sha256' else 'manifest-'+a,[r]); self.assertEqual(p.read_text().split()[0],self.expected[a])
    def test_tui_new_algorithms(self):
        try: from checksum_finder.tui import Screen,result_detail,TABS
        except ImportError: self.skipTest('curses unavailable')
        self.assertEqual(TABS[0],'Checksum'); screen=Screen(Mock()); screen.progress=Mock()
        with patch('checksum_finder.tui.config.load',return_value=self.cfg):
            for a,d in self.expected.items():
                screen.load_search(['search','--root',str(self.root),'--checksum',d]); self.assertEqual(len(screen.view.items),2)
                self.assertIn(d,result_detail(screen.selected().result))

if __name__=='__main__': unittest.main()
