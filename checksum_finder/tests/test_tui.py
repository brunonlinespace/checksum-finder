import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

try:
    from checksum_finder.tui import Screen, View, Item, TABS, tab_layout, clean, result_detail, ProgressLog, Back
    from checksum_finder.search import Result
except ImportError:
    Screen=None

@unittest.skipIf(Screen is None,'Optional curses unavailable')
class TUITests(unittest.TestCase):
    def test_tab_wrap(self):
        for width in (59,79,120):
            rows=tab_layout(width)
            self.assertEqual([i for row in rows for i,x,label in row],list(range(len(TABS))))
            self.assertTrue(all(x+len(label)<=width for row in rows for i,x,label in row))
        self.assertGreater(len(tab_layout(59)),1)

    def test_selection_scrolling(self):
        view=View([Item(str(i)) for i in range(100)])
        view.move(75); self.assertIn(75,view.visible(8)); view.move(-200)
        self.assertEqual(view.row,0); self.assertIn(0,view.visible(8))
        view.move(200); self.assertEqual(view.row,99); self.assertIn(99,view.visible(8))

    def test_progress(self):
        messages=[]; stream=ProgressLog(messages.append); stream.write('10'); stream.write('00 processed\n')
        self.assertEqual(messages,['1000 processed']); self.assertEqual(stream.getvalue(),'1000 processed\n')

    def test_metadata_provenance_and_controls(self):
        r=Result('/tmp/a\x1b\nfile',4,0,'a'*64,status='cached',location='Backup',availability='unavailable')
        detail=result_detail(r); self.assertIn('cached',detail); self.assertIn('unavailable',detail)
        self.assertIn('a'*64,detail); self.assertNotIn('\x1b',detail); self.assertEqual(clean('a\nb'),'a\\nb')

    def test_live_and_reference_results(self):
        screen=Screen(Mock()); screen.progress=Mock()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); (root/'a').write_bytes(b'hello'); (root/'b').write_bytes(b'hello')
            with patch.dict(os.environ,{'XDG_CONFIG_HOME':str(root/'config'),'APPDATA':str(root/'config')}):
                args=['search','--root',d,'--sha',hashlib.sha256(b'hello').hexdigest()]
                screen.load_search(args); self.assertEqual(len(screen.view.items),2)
                screen.tab=2; screen.load_search(['search','--root',d,'--file',str(root/'a')]); self.assertEqual(len(screen.view.items),2)
                self.assertEqual(screen.views[0].query,args)
                screen.verify_item(screen.selected()); self.assertEqual(screen.selected().result.status,'freshly verified')

    def test_failed_search_preserves_existing_view(self):
        screen=Screen(Mock()); screen.progress=Mock(); old=screen.view
        with self.assertRaises(ValueError): screen.load_search(['search','--sha','invalid'])
        self.assertIs(screen.view,old)

    def test_duplicate_navigation(self):
        screen=Screen(Mock()); screen.tab=3; r=Result('/tmp/a',4,0)
        screen.view.items=[Item('group',group={'files':[r]})]; old=screen.view
        screen.enter(); self.assertIs(screen.view.parent,old); self.assertIs(screen.selected().result,r)

    def test_explicit_terminal_fallback(self):
        p=subprocess.run([sys.executable,'main.py','--terminal'],input='0\n',text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr); self.assertIn('Checksum Finder 0.2.0',p.stdout)

if __name__=='__main__': unittest.main()
