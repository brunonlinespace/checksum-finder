import csv, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch
from checksum_finder import catalogue as cat, config, duplicates, exports, actions
from checksum_finder.hashing import Cancelled, hash_file, hash_many
from checksum_finder.search import Criteria, verify, live

class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.base=Path(self.tmp.name)
        self.root=self.base/'root'; self.root.mkdir(); self.a=self.root/'a'; self.a.write_bytes(b'abc'); self.b=self.root/'b'; self.b.write_bytes(b'abc')
        self.path=cat.initialize(self.base/'db.sqlite'); self.cfg=config.DEFAULTS|{'database':str(self.path),'workers':2}
        self.ctx=cat.connect(self.path); self.db,self.meta=self.ctx.__enter__(); cat.add_root(self.db,self.root,'archive'); self.scan()
    def tearDown(self): self.ctx.__exit__(None,None,None); self.tmp.cleanup()
    def scan(self,**kw): return cat.index_root(self.db,cat.roots(self.db)[0],self.cfg,**kw)
    def results(self): return cat.search(self.db,Criteria())
    def test_offline_without_refresh(self):
        self.root.rename(self.base/'offline'); rows=self.results(); self.assertEqual(len(rows),2); self.assertEqual(rows[0].availability,'unavailable'); self.assertIn('unavailable now',rows[0].status)
    def test_replaced_root_guard(self):
        r=self.results()[0]; self.root.rename(self.base/'offline'); self.root.mkdir(); (self.root/'a').write_bytes(b'abc')
        self.assertEqual(cat.availability(cat.roots(self.db)[0]),'identity mismatch'); self.assertRaises(OSError,verify,r)
        with patch('checksum_finder.actions.subprocess.Popen') as op: self.assertRaises(OSError,actions.open_result,r); op.assert_not_called()
    def test_reconnect_same_identity(self):
        new=self.base/'new'; self.root.rename(new); self.assertRaises(ValueError,cat.reconnect,self.db,'archive',new)
        cat.reconnect(self.db,'archive',new,True); self.assertEqual(self.scan()['reused'],2); self.assertTrue(all(Path(r.path).parent==new for r in self.results()))
    def test_reconnect_changed_identity(self):
        new=self.base/'new'; new.mkdir(); (new/'a').write_bytes(b'new'); cat.reconnect(self.db,'archive',new,True)
        self.assertEqual(len(self.results()),2); self.assertTrue(all('uncertain' in r.status for r in self.results())); self.assertEqual(self.scan()['hashed'],1); self.assertEqual(cat.info(self.db)['missing'],1)
    def test_duplicate_groups(self):
        g,e=duplicates.groups(self.db); self.assertFalse(e); self.assertEqual(g[0]['copies'],2); self.assertEqual(g[0]['redundant_logical_bytes'],3)
        self.assertEqual(duplicates.groups(self.db,['archive'],fresh=True)[0][0]['verification'],'fresh observations'); self.b.write_bytes(b'changed'); g,e=duplicates.groups(self.db,fresh=True); self.assertFalse(g); self.assertTrue(e)
    def test_hardlinks(self):
        try: os.link(self.a,self.root/'hardlink'); os.link(self.path,self.root/'database-alias')
        except OSError: self.skipTest('hardlinks unavailable')
        self.scan(); g,_=duplicates.groups(self.db); self.assertEqual(g[0]['copies'],3); self.assertEqual(g[0]['known_identity_count'],2); self.assertNotIn('database-alias',[Path(r.path).name for r in self.results()])
    def test_exports(self):
        rows=self.results()
        for fmt in ('txt','csv','json','manifest'):
            path=self.base/f'out.{"sha256" if fmt=="manifest" else fmt}'; exports.export(path,fmt,rows); self.assertRaises(FileExistsError,exports.export,path,fmt,rows)
            if fmt=='json': self.assertEqual(json.loads(path.read_text())[0]['status'],'cached checksum')
            elif fmt=='csv':
                with path.open(newline='') as f: self.assertEqual(len(list(csv.DictReader(f))),2)
            elif fmt=='manifest': self.assertEqual(path.read_text().splitlines()[0].split()[0],hash_file(self.a))
        groups,_=duplicates.groups(self.db); p=self.base/'groups.json'; exports.export(p,'json',rows,groups); self.assertEqual(json.loads(p.read_text())[0]['copies'],2)
    def test_backup_restore(self):
        b=cat.backup(self.db,self.base/'backup'); self.assertRaises(FileExistsError,cat.backup,self.db,b)
        self.assertRaises(ValueError,cat.restore,b,self.base/'restored'); r=cat.restore(b,self.base/'restored',True)
        with cat.connect(r,readonly=True) as (db,meta): self.assertEqual(meta['uuid'],self.meta['uuid']); self.assertFalse(cat.integrity(db)); self.assertEqual(cat.info(db)['files'],2)
    def test_config_conflict(self):
        with patch('checksum_finder.config.config_path',return_value=self.base/'config.json'):
            a,b=config.load(),config.load(); a['workers']=1; config.save(a); b['workers']=3; self.assertRaises(ValueError,config.save,b); self.assertEqual(config.load()['workers'],1)
    def test_cancel_after_writes(self):
        for i in range(60): (self.root/f'new{i:02}').write_bytes(b'x')
        self.a.unlink(); stop=Event(); original=hash_many; calls=[]
        def hashing(p,s,ev,algorithms):
            calls.append(p)
            if len(calls)>20: ev.set()
            return original(p,s,ev,algorithms)
        with patch('checksum_finder.catalogue.hash_many',side_effect=hashing): self.assertRaises(Cancelled,self.scan,stop=stop)
        self.assertGreater(len(calls),20); self.assertEqual(cat.info(self.db)['files'],2); self.assertEqual(cat.info(self.db)['missing'],0)
    def test_cli_new_commands(self):
        env=os.environ|{'XDG_CONFIG_HOME':str(self.base/'config')}
        def run(*args):
            result=subprocess.run([sys.executable,'main.py',*args],env=env,capture_output=True,text=True); self.assertEqual(result.returncode,0,result.stderr); return result.stdout
        run('db','select','--path',str(self.path)); self.assertIn('available',run('roots','status')); self.assertIn('2 paths',run('duplicates','--verify')); run('db','check'); run('db','backup','--path',str(self.base/'cli-backup')); run('db','restore','--source',str(self.base/'cli-backup'),'--path',str(self.base/'cli-restore'),'--yes'); run('db','optimise'); run('catalogue','search','--name','a','--export',str(self.base/'cli.json'))
    def test_action_target(self):
        r=self.results()[0]
        if os.name!='nt':
            with patch('checksum_finder.actions.shutil.which',return_value='/usr/bin/xdg-open'), patch('checksum_finder.actions.subprocess.Popen') as op:
                actions.open_result(r,True); self.assertEqual(op.call_args.args[0][-1],str(self.root))

if __name__=='__main__': unittest.main()
