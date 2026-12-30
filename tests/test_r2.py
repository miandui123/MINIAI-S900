import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import r2

Unit = runpy.run_path(str(ROOT/'image/tf/host/usr/libexec/miniai-identity.py'))['Unit']


class R2Tests(unittest.TestCase):
    def test_no_plaintext_or_empty_preset(self):
        for invalid in (b'', b'!', b'plaintext', b'$6$invalid', b'\n', b'root::'):
            with self.assertRaises(ValueError):
                r2.validate(invalid)

    def test_missing_input_is_fatal(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'MINIAI_OFFLINE_TF':d}, clear=True):
            with self.assertRaises(SystemExit):
                r2.provision(Path(d))

    @unittest.skipUnless(sys.platform == 'linux', 'Linux permissions')
    def test_reject_readable_or_symlinked_input(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/r2.NAME
            p.write_bytes(b'$6$' + b'example$' + b'x'*86)
            p.chmod(0o644)
            with self.assertRaises(ValueError):
                r2.read_private(p)
            p.chmod(0o600)
            link = p.with_suffix('.link')
            link.symlink_to(p)
            with self.assertRaises(OSError):
                r2.read_private(link)
            self.assertEqual(r2.read_private(p), p.read_bytes()+b'\n')

    @unittest.skipUnless(hasattr(os, 'getuid') and os.getuid()==0,'Simulated unit needs root-owned files')
    def test_resume_before_and_after_commit(self):
        with tempfile.TemporaryDirectory() as d:
            u = Unit(Path(d))
            u.state.mkdir(parents=True,mode=0o700)
            u.preset.parent.mkdir()
            preset = b'$6$' + b'example$' + b'x'*86
            def set_file(path, data):
                path.write_bytes(data)
                path.chmod(0o600)
            set_file(u.shadow,b'root:!:0:0:99999:7:::\n')
            with self.assertRaises(FileNotFoundError):
                u.initialize()
            self.assertFalse(u.stamp.exists())
            set_file(u.preset,preset)
            with patch.object(u,'ids'):
                u.change(b'!',preset)
                self.assertTrue(u.initialize())
                self.assertFalse(u.claim_required())
                self.assertFalse(u.preset.exists())
                u.change(preset,b'*')
                set_file(u.preset,preset)
                self.assertFalse(u.initialize())
                self.assertEqual(u.fields()[2][1],b'*')
                self.assertFalse(u.preset.exists())
