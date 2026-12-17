"""Portable launcher and package identity regression tests."""
import configparser
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class Launchers(unittest.TestCase):
    def test_package_identity(self):
        import checksum_finder
        self.assertEqual(checksum_finder.VERSION, '0.2.0')
        self.assertFalse((ROOT / 'sha_finder').exists())
        out = subprocess.check_output([sys.executable, str(ROOT / 'main.py'), '--version'], text=True)
        self.assertEqual(out.strip(), 'Checksum Finder 0.2.0')

    def test_desktop_command_portability(self):
        # Exercise the actual Exec payload, independently of desktop trust policy.
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            app = base / "App with spaces & apostrophe's"
            shutil.copytree(ROOT, app, ignore=shutil.ignore_patterns('__pycache__'))
            entry = app / 'Checksum Finder.desktop'
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(entry, encoding='utf-8')
            self.assertEqual(parser['Desktop Entry']['Terminal'], 'true')
            command = shlex.split(parser['Desktop Entry']['Exec'])
            self.assertEqual(command[-1], '%k')
            env = dict(os.environ, XDG_CONFIG_HOME=str(base / 'config'), APPDATA=str(base / 'config'), PYTHONDONTWRITEBYTECODE='1')
            for location in (str(entry), entry.as_uri()):
                with self.subTest(location=location):
                    proc = subprocess.run([sys.executable, *command[1:-1], location], cwd=base,
                                          input='0\n', text=True, capture_output=True, env=env, timeout=15)
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertIn('Checksum Finder 0.2.0', proc.stdout)
                    self.assertIn('Selection:', proc.stdout)

    def test_windows_launcher_contract(self):
        # Static contract only: cmd.exe execution requires Windows.
        script = (ROOT / 'Checksum Finder.cmd').read_bytes()
        self.assertIn(b'cd /d "%~dp0"', script)
        self.assertIn(b'py -3 main.py', script)
        self.assertIn(b'python main.py', script)
        self.assertIn(b'\r\n', script)
