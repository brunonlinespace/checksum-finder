import csv
import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from checksum_finder import catalogue as cat, config, workspace as ws
from checksum_finder.cli import execute, parser


class CatalogueExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        env = patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.base/'config'), 'APPDATA': str(self.base/'config')})
        env.start(); self.addCleanup(env.stop)
        self.dbpath = self.base/'catalogue.sqlite'
        cat.initialize(self.dbpath)
        self.cfg = config.load()
        with cat.connect(self.dbpath) as (db, meta):
            self.cfg.update(database=str(self.dbpath), database_uuid=meta['uuid'])
            for label in ('Online', 'Offline'):
                root = self.base/label; root.mkdir()
                (root/'present.txt').write_bytes(b'abc')
                (root/'missing.txt').write_bytes(b'def')
                cat.add_root(db, root, label)
            for root in cat.roots(db): cat.index_root(db, root, self.cfg)
            for label in ('Online', 'Offline'): (self.base/label/'missing.txt').unlink()
            for root in cat.roots(db): cat.index_root(db, root, self.cfg)
        (self.base/'Offline').rename(self.base/'Disconnected')
        config.save(self.cfg)

    def export(self, name, *args):
        dest = self.base/name
        out = io.StringIO()
        with redirect_stdout(out):
            rc = execute(parser().parse_args(['catalogue','export','--export',str(dest),*args]),self.cfg)
        self.assertEqual(rc,0)
        return dest,out.getvalue()

    def csv_rows(self, dest):
        with dest.open(newline='',encoding='utf-8') as stream: return list(csv.DictReader(stream))

    def test_default_all_records_no_hashing_or_database_write(self):
        before = self.dbpath.read_bytes()
        with patch('checksum_finder.hashing.hash_many',side_effect=AssertionError('must not hash')), patch('checksum_finder.catalogue.hash_many',side_effect=AssertionError('must not hash')):
            dest,summary = self.export('all.csv')
        rows = self.csv_rows(dest)
        self.assertEqual(len(rows),4); self.assertIn('Exported 4 records',summary)
        self.assertEqual({r['availability'] for r in rows},{'available','unavailable'})
        self.assertEqual(sum('; missing' in r['status'] for r in rows),2)
        for row in rows:
            data = b'abc' if row['filename']=='present.txt' else b'def'
            for alg in ('md5','sha1','sha256','sha512'):
                self.assertEqual(row[alg],hashlib.new(alg,data,usedforsecurity=False).hexdigest())
        self.assertEqual(self.dbpath.read_bytes(),before)

    def test_independent_filters(self):
        for name,flags,n in [('online',['--exclude-offline'],2),('present',['--exclude-missing'],2),('both',['--exclude-offline','--exclude-missing'],1),('selected',['--location','Offline'],2),('none',['--location','Offline','--exclude-offline'],0)]:
            dest,summary = self.export(name+'.csv',*flags)
            self.assertEqual(len(self.csv_rows(dest)),n); self.assertIn(f'Exported {n} records',summary)

    def test_json_txt_and_unknown_location(self):
        for fmt in ('json','txt'):
            dest,_=self.export('all.'+fmt,'--format',fmt)
            rows=json.loads(dest.read_text()) if fmt=='json' else [json.loads(line) for line in dest.read_text().splitlines()]
            self.assertEqual(len(rows),4)
            self.assertIn('sha512',rows[0]); self.assertIn('last_hashed',rows[0])
        with self.assertRaises(ValueError): self.export('invalid.csv','--location','Unknown')
        self.assertFalse((self.base/'invalid.csv').exists())

    def test_existing_destination_untouched(self):
        dest=self.base/'exists.csv'; dest.write_bytes(b'keep')
        with self.assertRaises(FileExistsError): self.export(dest.name)
        self.assertEqual(dest.read_bytes(),b'keep')

    def test_empty_catalogue(self):
        with cat.connect(self.dbpath) as (db,_):
            for label in ('Online','Offline'): cat.remove_root(db,label)
        dest,summary=self.export('empty.csv'); self.assertEqual(self.csv_rows(dest),[])
        self.assertIn('Exported 0 records',summary); self.assertIn('sha512',dest.read_text())

    def test_workspace_arguments_and_defaults(self):
        form=ws.admin_form('export',self.cfg,['Online','Offline']); v=form.values()
        self.assertEqual(v['format'],'CSV'); self.assertTrue(v['offline']); self.assertTrue(v['missing'])
        with self.assertRaises(ValueError): ws.catalogue_export_args(form)
        for f in form.fields:
            if f.key in ('path','location','offline','missing'): f.value={'path':str(self.base/'test.csv'),'location':['Offline'],'offline':False,'missing':False}[f.key]
        a=parser().parse_args(ws.catalogue_export_args(form))
        self.assertEqual(a.location,['Offline']); self.assertTrue(a.exclude_offline); self.assertTrue(a.exclude_missing)

    def test_tui_export_independent_of_search_results(self):
        try: from checksum_finder.tui import Screen
        except ImportError: self.skipTest('Optional curses unavailable')
        screen=Screen(Mock()); screen.tab=4
        self.assertIn('export',[item.command for item in screen.view.items])
        import time
        screen.progress=Mock(side_effect=lambda m:setattr(screen,'progress_started',screen.progress_started or time.monotonic()))
        def submit(form,callback):
            next(f for f in form.fields if f.key=='path').value=str(self.base/'workspace.csv')
            callback(form); return True
        screen.edit_form=submit; screen.admin('export')
        self.assertIn('Exported 4 records',screen.admin_output['export'])
        self.assertEqual(len(self.csv_rows(self.base/'workspace.csv')),4)
        self.assertFalse(screen.views[0].items); self.assertIsNone(screen.operation)

    def test_numbered_menu_export(self):
        from checksum_finder.terminal import interactive
        dest=self.base/'terminal.csv'
        with patch('builtins.input',side_effect=['13','','','','',str(dest),'0']), redirect_stdout(io.StringIO()):
            self.assertEqual(interactive(),0)
        self.assertEqual(len(self.csv_rows(dest)),4)
