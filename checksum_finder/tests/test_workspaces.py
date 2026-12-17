import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from checksum_finder import workspace as ws, config, catalogue as cat
from checksum_finder.cli import parser, make_criteria

class WorkspaceTests(unittest.TestCase):
    def set(self,form,key,value): next(f for f in form.fields if f.key==key).value=value
    def test_checksum_modes_and_validation(self):
        cfg=config.DEFAULTS | {'database':'example'}; f=ws.search_form(0,cfg,['A','B'])
        for alg in ('md5','sha1','sha256','sha512'):
            digest=hashlib.new(alg,b'abc',usedforsecurity=False).hexdigest(); self.set(f,'checksum',digest)
            self.set(f,'locations',['A','B']); args=parser().parse_args(ws.search_args(0,f)); self.assertEqual(args.location,['A','B']); self.assertEqual(make_criteria(args,cfg).algorithm,alg)
        self.set(f,'mode','Live'); self.set(f,'roots',['/tmp/a','/tmp/b']); self.set(f,'recursive',False)
        args=parser().parse_args(ws.search_args(0,f)); self.assertEqual(args.root,['/tmp/a','/tmp/b']); self.assertFalse(args.recursive)
        self.assertNotIn('locations',[x.key for x in f.visible()]); self.set(f,'checksum','not hex')
        with self.assertRaises(ValueError): ws.search_args(0,f)
    def test_manual_and_advanced(self):
        cfg=config.DEFAULTS; f=ws.search_form(1,cfg,[]); self.set(f,'term','A.zip'); self.set(f,'kind','Exact name')
        a=parser().parse_args(ws.search_args(1,f)); self.assertTrue(a.exact); self.assertEqual(a.name,'A.zip')
        self.set(f,'kind','Advanced filters'); self.set(f,'advanced:ext','.zip'); self.set(f,'advanced:min-size','5'); self.set(f,'advanced:before','2026-12-15')
        a=parser().parse_args(ws.search_args(1,f)); self.assertIsNone(a.name); self.assertEqual(a.ext,'.zip'); self.assertEqual(a.min_size,5); self.assertEqual(a.before,'2026-12-15')
        self.assertNotIn('term',[x.key for x in f.visible()]); self.set(f,'kind','Wildcard'); self.assertEqual(parser().parse_args(ws.search_args(1,f)).glob,'A.zip')
    def test_reference_and_duplicates(self):
        f=ws.search_form(2,config.DEFAULTS,[]); self.set(f,'file','/tmp/ref'); self.assertEqual(parser().parse_args(ws.search_args(2,f)).file,'/tmp/ref')
        f=ws.search_form(3,config.DEFAULTS,['A']); self.set(f,'locations',['A']); self.set(f,'verify',True); a=parser().parse_args(ws.search_args(3,f)); self.assertTrue(a.verify); self.assertEqual(a.location,['A'])
    def test_index_defaults_and_independence(self):
        cfg=config.DEFAULTS.copy(); f=ws.admin_form('index',cfg,['A']); self.assertEqual(f.values()['method'],'Incremental refresh'); self.assertEqual(f.values()['algorithms'],list(ws.ALGORITHMS)); f.values()['algorithms'].remove('md5'); self.assertIn('md5',cfg['algorithms'])
    def test_preferences_typed(self):
        f=ws.admin_form('set',config.DEFAULTS,[]); v=f.values(); self.assertEqual(v['workers'],'4'); self.assertIs(v['recursive'],True); self.assertIsInstance(v['roots'],list); self.assertIsInstance(v['algorithms'],list)

try: from checksum_finder.tui import Screen
except ImportError: Screen=None

@unittest.skipIf(Screen is None,'Optional curses unavailable')
class ScreenWorkspaceTests(unittest.TestCase):
    def test_form_retention_and_algorithm_recognition(self):
        s=Screen(Mock()); cfg=config.DEFAULTS.copy()
        with patch('checksum_finder.tui.config.load',return_value=cfg):
            f=s.get_search_form(0); f.fields[0].value='a'*128; self.assertIn('SHA-512',s.form_lines(f)[0]); s.get_search_form(1); self.assertIs(s.get_search_form(0),f)
            self.assertIn('invalid or incomplete',s.form_lines(ws.Form('test',[ws.Field('checksum','Checksum','bad')]))[0])
    def test_index_workspace_persistent_result_and_cache(self):
        s=Screen(Mock()); s.progress=Mock(side_effect=lambda message: setattr(s,'progress_started',s.progress_started or __import__('time').monotonic())); s.tab=4
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{'XDG_CONFIG_HOME':d,'APPDATA':d}):
            base=Path(d); root=base/'files'; root.mkdir(); (root/'a').write_bytes(b'abc'); dbpath=base/'db.sqlite'; cat.initialize(dbpath)
            with cat.connect(dbpath) as (db,meta): cat.add_root(db,str(root),'A'); cfg=config.load(); cfg.update(database=str(dbpath),database_uuid=meta['uuid']); config.save(cfg)
            s.edit_form=lambda f,submit: (submit(f),True)[1]; s.admin('index'); self.assertIn('1 hashed',s.admin_output['index']); s.admin('index'); self.assertIn('1 reused',s.admin_output['index'])
            self.assertEqual(s.operation,None)
    def test_criteria_summary_actual_values(self):
        summary=Screen.criteria_summary(['catalogue','search','--checksum','a'*64,'--location','Backup']); self.assertIn('Backup',summary); self.assertIn('a'*64,summary)

if __name__=='__main__': unittest.main()
