import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from checksum_finder import catalogue as cat, config, exports, workspace as ws
from checksum_finder.search import Criteria, Result, live
from checksum_finder.cli import parser, execute, run_search
from checksum_finder.filetypes import extensions, scope
from checksum_finder.hashing import ALGORITHMS, Cancelled
from threading import Event

class Changes(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.base=Path(t.name)
        env=patch.dict(os.environ,{'XDG_CONFIG_HOME':str(self.base/'cfg'),'APPDATA':str(self.base/'cfg')}); env.start(); self.addCleanup(env.stop)
        self.root=self.base/'files'; self.root.mkdir()
        for name in ('A.ZIP','b.tar.gz','c.txt','noextension'): (self.root/name).write_bytes(b'abc')
        self.path=cat.initialize(self.base/'index.sqlite'); ctx=cat.connect(self.path); self.db,self.meta=ctx.__enter__(); self.addCleanup(ctx.__exit__,None,None,None)
        cat.add_root(self.db,self.root,'A'); self.cfg=config.load(); self.cfg.update(database=str(self.path),database_uuid=self.meta['uuid'])
    def scan(self,mode='All files',types=(),force=False,**kw):
        return cat.index_root(self.db,cat.roots(self.db)[0],dict(self.cfg,file_scope=mode,file_extensions=list(types)),force,**kw)
    def rows(self): return {Path(r.path).name:r for r in cat.search(self.db,Criteria(),include_missing=True)}
    def test_selective_hash(self):
        s=self.scan('Selective hashing',['zip','.TAR.GZ']); self.assertEqual((s['hashed'],s['unhashed']),(2,2)); r=self.rows(); self.assertEqual(len(r),4)
        for name in ('A.ZIP','b.tar.gz'): self.assertTrue(all(getattr(r[name],a) for a in ALGORITHMS))
        for name in ('c.txt','noextension'): self.assertTrue(all(getattr(r[name],a) is None for a in ALGORITHMS))
        self.assertEqual(self.scan('Selective hashing',['zip','.tar.gz'])['reused'],2)
    def test_selective_index(self):
        s=self.scan('Selective indexing',['zip','tar.gz']); self.assertEqual((s['hashed'],s['skipped']),(2,2)); self.assertEqual(set(self.rows()),{'A.ZIP','b.tar.gz'})
        self.assertEqual(self.scan()['hashed'],2); self.assertEqual(len(self.rows()),4)
    def test_preserve_and_invalidate_outside_scope(self):
        for mode in ('Selective hashing','Selective indexing'):
            self.scan(); prev=self.rows()['c.txt']; (self.root/'noextension').write_bytes(os.urandom(31))
            with patch('checksum_finder.catalogue.hash_many',wraps=cat.hash_many) as hashing:
                s=self.scan(mode,['zip'],force=True); self.assertEqual(hashing.call_count,1)
            rows=self.rows(); self.assertEqual(rows['c.txt'].sha256,prev.sha256); self.assertEqual(rows['c.txt'].last_hashed,prev.last_hashed)
            self.assertTrue(all(getattr(rows['noextension'],a) is None for a in ALGORITHMS)); self.assertEqual(cat.info(self.db)['missing'],0)
    def test_missing_and_cancel(self):
        self.scan(); (self.root/'A.ZIP').unlink(); (self.root/'c.txt').unlink(); self.scan('Selective indexing',['zip'])
        self.assertIn('; missing',self.rows()['A.ZIP'].status); self.assertNotIn('; missing',self.rows()['c.txt'].status)
        before=self.rows(); ev=Event(); ev.set()
        with self.assertRaises(Cancelled): self.scan('Selective hashing',['zip'],stop=ev)
        self.assertEqual(self.rows(),before)
    def test_live_type_filter(self):
        digest=hashlib.sha256(b'abc').hexdigest(); c=Criteria(sha=digest)
        with patch('checksum_finder.search.hash_file',wraps=__import__('checksum_finder.hashing',fromlist=['hash_file']).hash_file) as h:
            r,e=live([self.root],c,file_extensions='ZIP,.tar.gz'); self.assertEqual(h.call_count,2)
        self.assertFalse(e); self.assertEqual({Path(x.path).name for x in r},{'A.ZIP','b.tar.gz'})
        self.cfg.update(file_scope='Selective hashing',file_extensions=['zip']); a=parser().parse_args(['search','--root',str(self.root),'--sha',digest]); self.assertEqual(len(run_search(a,self.cfg)[0]),1)
        a=parser().parse_args(['search','--root',str(self.root),'--sha',digest,'--all-types']); self.assertEqual(len(run_search(a,self.cfg)[0]),4)
    def test_extension_validation(self):
        self.assertEqual(extensions(' ZIP, .zip, tar.GZ'),('.zip','.tar.gz'))
        for val in ('*.zip','a/b','.','tar..gz','foo bar'):
            with self.assertRaises(ValueError): extensions(val)
        with self.assertRaises(ValueError): scope('Selective indexing','')
    def test_config_migration_and_precedence(self):
        old=config.legacy_path(); old.parent.mkdir(parents=True); legacy={k:v for k,v in self.cfg.items() if not k.startswith('file_')}; legacy['workers']=2; old.write_text(json.dumps(legacy)); before=old.read_bytes()
        loaded=config.load(); self.assertTrue(config.config_path().exists()); self.assertEqual(loaded['database'],str(self.path)); self.assertEqual(loaded['workers'],2); self.assertEqual(loaded['file_scope'],'All files'); self.assertEqual(old.read_bytes(),before)
        loaded.update(file_scope='Selective hashing',file_extensions=['.zip']); config.save(loaded); self.assertEqual(config.load()['file_extensions'],['.zip']); self.assertEqual(old.read_bytes(),before)
        old.write_text('invalid'); self.assertEqual(config.load()['file_scope'],'Selective hashing')
        self.assertIn(os.path.normcase(str(old)),config.protected(loaded))
    def test_invalid_legacy_not_migrated(self):
        old=config.legacy_path(); old.parent.mkdir(parents=True); old.write_text('{bad')
        with self.assertRaises(ValueError): config.load()
        self.assertFalse(config.config_path().exists()); self.assertEqual(old.read_text(),'{bad')
    def test_export_formats_and_conflicts(self):
        self.scan(); rows=list(self.rows().values())
        for fmt,ext in exports.SUFFIXES.items():
            p=exports.export(self.base/fmt,fmt,rows); self.assertEqual(p.suffix,ext); self.assertTrue(p.exists())
            with self.assertRaises(FileExistsError): exports.export(self.base/fmt,fmt,rows)
            self.assertEqual(exports.destination(self.base/('correct'+ext.upper()),fmt).suffix,ext.upper())
        with self.assertRaises(exports.ExtensionConflict) as e: exports.export(self.base/'wrong.txt','csv',rows)
        self.assertEqual(e.exception.suggested,self.base/'wrong.csv'); self.assertFalse((self.base/'wrong.txt').exists())
    def test_cli_catalogue_export_without_extension(self):
        self.scan(); dest=self.base/'inventory'; execute(parser().parse_args(['catalogue','export','--export',str(dest)]),self.cfg); self.assertTrue(dest.with_suffix('.csv').exists()); self.assertFalse(dest.exists())
    def test_workspace_options(self):
        f=ws.admin_form('index',self.cfg,['A']); self.assertNotIn('file_extensions',[x.key for x in f.visible()]); next(x for x in f.fields if x.key=='file_scope').value='Selective indexing'; self.assertIn('file_extensions',[x.key for x in f.visible()])
        f=ws.search_form(0,self.cfg,['A']); next(x for x in f.fields if x.key=='mode').value='Live'; next(x for x in f.fields if x.key=='checksum').value='a'*64; next(x for x in f.fields if x.key=='live_types').value='zip'; self.assertEqual(parser().parse_args(ws.search_args(0,f)).file_types,'zip')
    def test_tui_export_conflict_confirmation(self):
        try: from checksum_finder.tui import Screen, Back
        except ImportError: self.skipTest('curses unavailable')
        s=Screen(Mock()); s.confirm=Mock(return_value=False)
        with self.assertRaises(Back): s.export_destination(str(self.base/'wrong.txt'),'csv')
        s.confirm.return_value=True; self.assertEqual(s.export_destination(str(self.base/'wrong.txt'),'csv'),str(self.base/'wrong.csv'))
