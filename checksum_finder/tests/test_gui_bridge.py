"""Real subprocess tests for the GUI adapter, with Qt kept optional."""
import base64
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from checksum_finder import config
from checksum_finder.gui.bridge import dispatch

ROOT = Path(__file__).resolve().parents[2]

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name); self.root=self.base/'files'; self.root.mkdir()
        self.db=self.base/'catalogue.sqlite'; self.env=dict(os.environ,XDG_CONFIG_HOME=str(self.base/'config'),APPDATA=str(self.base/'config'),PYTHONDONTWRITEBYTECODE='1')
        (self.root/'release.zip').write_bytes(b'abc'); (self.root/'renamed.zip').write_bytes(b'abc'); (self.root/'note.txt').write_bytes(b'other')
        self.command(['db','init','--path',str(self.db),'--yes']); self.command(['roots','add',str(self.root),'--label','Archive'])

    def request(self,r,expect=0):
        p=subprocess.run([sys.executable,'-m','checksum_finder.gui.bridge'],input=json.dumps(r)+'\n',text=True,capture_output=True,env=self.env,cwd=ROOT,timeout=20)
        events=[json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual(p.returncode,expect,(events,p.stderr)); self.assertTrue(events)
        if expect: return events[-1]
        self.assertEqual(events[-1]['event'],'result',events)
        return events[-1]['data']

    def command(self,args,**kw):
        data=self.request(dict(operation='command',args=args,**kw)); self.assertEqual(data['exit_code'],0); return data

    def index(self): self.command(['index','--all','--file-scope','Selective hashing','--file-types','.zip'],algorithms=['md5','sha1','sha256','sha512'])
    def search(self,operation='search',args=None): return self.request({'operation':operation,'args':args or ['catalogue','search']})

    def test_four_digests_and_selective_scope(self):
        self.index()
        for alg in ('md5','sha1','sha256','sha512'):
            digest=hashlib.new(alg,b'abc',usedforsecurity=False).hexdigest()
            data=self.search(args=['catalogue','search','--checksum',digest]); self.assertEqual(len(data['rows']),2); self.assertTrue(all(r[alg]==digest for r in data['rows']))
        rows=self.search()['rows']; self.assertEqual(len(rows),3); self.assertIsNone(next(r for r in rows if r['path'].endswith('note.txt'))['sha256'])
        self.assertEqual(self.request({'operation':'labels'})['labels'],['Archive'])

    def test_live_and_reference_and_verify(self):
        data=self.search(args=['search','--root',str(self.root),'--file',str(self.root/'release.zip')]); self.assertEqual(len(data['rows']),2)
        row=data['rows'][0]; self.assertEqual(self.request({'operation':'reference','row':row})['path'],row['path'])
        verified=self.request({'operation':'verify','row':row})['row']; self.assertEqual(verified['status'],'freshly verified'); self.assertTrue(verified['sha512'])

    def test_duplicate_and_export_parity(self):
        self.index(); g=self.search('duplicates',['duplicates'])['groups']; self.assertEqual(g[0]['copies'],2)
        p=self.base/'group'; rows=g[0]['files']; out=self.request({'operation':'export','path':str(p),'format':'json','rows':rows,'groups':g})['message']; self.assertEqual(Path(out).suffix,'.json'); self.assertEqual(len(json.loads(Path(out).read_text())[0]['files']),2)
        whole=self.base/'whole'; self.command(['catalogue','export','--export',str(whole)]); self.assertTrue(whole.with_suffix('.csv').exists())
        fail=self.request({'operation':'export','path':str(p),'format':'json','rows':rows,'groups':g},2); self.assertEqual(fail['event'],'error')

    def test_database_backup_restore_and_offline(self):
        self.index(); bak=self.base/'backup.sqlite'; restored=self.base/'restore.sqlite'
        self.command(['db','backup','--path',str(bak)]); self.command(['db','restore','--source',str(bak),'--path',str(restored),'--yes']); self.command(['db','check'])
        self.root.rename(self.base/'moved'); rows=self.search()['rows']; self.assertEqual(len(rows),3); self.assertTrue(all(r['availability']!='available' for r in rows))
        self.command(['roots','reconnect','Archive',str(self.base/'moved'),'--yes']); self.assertEqual(len(self.search()['rows']),3)

    def test_preferences_conflict(self):
        with patch.dict(os.environ,self.env):
            cfg=config.load(); revision=base64.b64encode(cfg.revision).decode('ascii')
        self.request({'operation':'preferences','values':{'workers':2},'revision':revision})
        fail=self.request({'operation':'preferences','values':{'workers':3},'revision':revision},2); self.assertIn('changed',fail['text'])
        with patch.dict(os.environ,self.env): self.assertEqual(config.load()['workers'],2)

    @unittest.skipIf(os.name=='nt','POSIX SIGINT only')
    def test_interrupt_active_index(self):
        self.index(); before=self.search()['rows']; (self.root/'note.txt').unlink()
        for i in range(5000): (self.root/f'{i}.zip').write_bytes(b'new')
        proc=subprocess.Popen([sys.executable,'-m','checksum_finder.gui.bridge'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=self.env,cwd=ROOT)
        try:
            proc.stdin.write(json.dumps({'operation':'command','args':['index','--all','--progress']})+'\n'); proc.stdin.close()
            for line in proc.stdout:
                event=json.loads(line)
                if event['event']=='log' and '1000 processed' in event['text']:
                    proc.send_signal(signal.SIGINT); break
            else: self.fail('Did not observe indexing progress')
            self.assertEqual(proc.wait(timeout=15),130)
            self.assertEqual(self.search()['rows'],before)
        finally:
            if proc.poll() is None: proc.kill(); proc.wait()
            proc.stdout.close(); proc.stderr.close()

    def test_no_qt_dependency_for_cli(self):
        p=subprocess.run([sys.executable,'-S','main.py','--gui'],text=True,capture_output=True,cwd=ROOT,env=self.env)
        self.assertEqual(p.returncode,2); self.assertIn('optional PyQt6',p.stderr)
        p=subprocess.run([sys.executable,'-S','main.py','--version'],text=True,capture_output=True,cwd=ROOT,env=self.env)
        self.assertEqual(p.stdout.strip(),'Checksum Finder 0.2.0')

class NativeQtTests(unittest.TestCase):
    def test_offscreen_window_and_shared_form(self):
        try:
            from PyQt6.QtWidgets import QApplication
        except ImportError: self.skipTest('PyQt6 unavailable')
        from checksum_finder.gui.window import Window
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ,{'QT_QPA_PLATFORM':'offscreen','XDG_CONFIG_HOME':td,'APPDATA':td}):
            app=QApplication.instance() or QApplication([]); w=Window()
            try:
                w.show(); app.processEvents(); w.query.setText('d41d8cd98f00b204e9800998ecf8427e'); self.assertEqual(w.detect_label.text(),'MD5')
                w.kind.setCurrentIndex(1); w.query.setText('release'); w.kind.setCurrentIndex(0); self.assertEqual(w.query.text(),'d41d8cd98f00b204e9800998ecf8427e')
            finally: w.close(); app.processEvents()
