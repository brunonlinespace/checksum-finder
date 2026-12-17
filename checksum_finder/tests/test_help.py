import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock
from checksum_finder import help_content

class HelpTests(unittest.TestCase):
    def test_bundled_guide_and_chapters(self):
        topics = help_content.chapters()
        self.assertEqual(len(topics), 13)
        self.assertTrue(any('first indexed search' in title for title, _ in topics))
        self.assertTrue(all(lines for _, lines in topics))
        self.assertIn('LinSpectacles TUI', help_content.about())
        self.assertIn('Author / Publisher: brunonlinespace', help_content.about())
        self.assertIn('https://github.com/brunonlinespace/checksum-finder', help_content.about())
        self.assertTrue((help_content.DOCS/'checksum-finder.1').is_file())
        self.assertTrue((help_content.DOCS/'User-Guide.html').is_file())

    def test_cli_guide(self):
        p=subprocess.run([sys.executable,'main.py','--guide'],capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('Checksum Finder 0.2.0 — User Guide',p.stdout)
        self.assertIn('Your first indexed search',p.stdout)

    def test_numbered_menu_help(self):
        p=subprocess.run([sys.executable,'main.py','--terminal'],input='14\n1\n\n0\n12\n0\n',capture_output=True,text=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('User guide — chapters',p.stdout)
        self.assertIn('The golden rule',p.stdout)
        self.assertIn('LinSpectacles TUI',p.stdout)

    def test_tui_help_preserves_state(self):
        try: from checksum_finder.tui import Screen, Back
        except ImportError: self.skipTest('Optional curses unavailable')
        s=Screen(Mock()); s.tab=2; old=s.view; s.help_choose=Mock(side_effect=[0,Back()]); s.help_read=Mock()
        s.show_help(); s.help_read.assert_called_once(); self.assertIs(s.view,old); self.assertEqual(s.tab,2)
        s.admin('about'); self.assertIn('brunonlinespace',s.admin_output['about'])

    def test_titles_not_numbered_twice(self):
        import re
        self.assertEqual(len(help_content.sections()),13)
        self.assertTrue(all(not re.match(r'^\d+\.', title) for title,_ in help_content.sections()))
        p=subprocess.run([sys.executable,'main.py','--terminal'],input='14\n0\n0\n',capture_output=True,text=True)
        self.assertIn('1. Start here',p.stdout)
        self.assertNotIn('1. 1. Start here',p.stdout)

    def test_help_formatting_and_width(self):
        for width in (12, 56, 76, 100):
            for _,body in help_content.sections():
                rows=help_content.render_chapter(body,width)
                self.assertTrue(rows)
                self.assertTrue(all(len(row.text)<=width for row in rows))
        rows=help_content.render_chapter('### Example\n\n| Name | Meaning |\n|---|---|\n| SHA-256 | Default |\n\n1. **Enter** a value\n\n```sh\npython3 main.py --guide\n```',56)
        self.assertIn(help_content.HelpLine('Example','heading'),rows)
        self.assertIn(help_content.HelpLine('SHA-256','table_key'),rows)
        self.assertIn(help_content.HelpLine('  Meaning: Default'),rows)
        self.assertIn(help_content.HelpLine('1. Enter a value','step'),rows)
        self.assertIn(help_content.HelpLine('  python3 main.py --guide','code'),rows)

    def test_help_code_keeps_spacing_and_long_tokens(self):
        original='  command  '+('a'*128)
        rows=help_content.render_chapter('```sh\n'+original+'\n```',56)
        self.assertEqual(''.join(r.text[2:] for r in rows),original)

    def test_help_reader_scroll(self):
        try: from checksum_finder.tui import Screen, curses
        except ImportError: self.skipTest('Optional curses unavailable')
        win=Mock(); win.getmaxyx.return_value=(24,80)
        win.getch.side_effect=[curses.KEY_NPAGE,curses.KEY_END,curses.KEY_HOME,27]
        s=Screen(win); s.help_panel=Mock()
        s.help_read('Example', '\n\n'.join(f'Paragraph {i}' for i in range(50)))
        offsets=[c.args[2] for c in s.help_panel.call_args_list]
        self.assertEqual(offsets[0],0); self.assertGreater(offsets[1],0)
        self.assertGreater(offsets[2],offsets[1]); self.assertEqual(offsets[3],0)
