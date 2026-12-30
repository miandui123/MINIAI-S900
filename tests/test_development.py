"""Checks shared by the frozen build and isolated development profile."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import unittest

repo=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(repo/'ci'))
sys.path.insert(0,str(repo/'tools'))
import develop
import devcheck
import scan


class DevelopmentTests(unittest.TestCase):
    def test_predecessor_coverage(self):
        text=(repo/'update/update_apply.py').read_bytes()
        current=devcheck.rollback_gap([],text)
        self.assertEqual(len(current),18)
        integrations=[k for k in current if k.startswith('opt/miniai-store/') or k.endswith('m6-switch')]
        self.assertEqual(len(integrations),5)
        self.assertEqual(devcheck.rollback_gap(set(current)-set(integrations),text),integrations)
        self.assertEqual(devcheck.rollback_gap(current,text),[])

    def test_unknown_coverage_is_not_executed(self):
        with self.assertRaises(ValueError):
            devcheck.rollback_gap([],b'TRACKED=unknown()')

    def test_duplicate_marker_rejected(self):
        with self.assertRaises(ValueError):
            develop.replace_once('old\nold','old','new')

    def test_missing_marker_rejected(self):
        with self.assertRaises(ValueError):
            develop.replace_once('unexpected','old','new')

    def test_private_recovery_artifacts_never_staged(self):
        for name in ('original.dpapi','publisher.pk8.enc','secrets.aes','tmp/a.sealed',
                     'RECOVERY-CODE.txt','app/recovery-code-2.txt'):
            with self.subTest(name=name), redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                scan.scan([(name,b'placeholder')])

    def test_stable_anchor_unchanged(self):
        from hashlib import sha256
        pub=bytes.fromhex((repo/'update/verify.pub').read_text().strip())
        self.assertEqual(sha256(pub).hexdigest(),'10ee1ec42b1def49b1dc009d7c1452218b8b07f3c9b544103c5a97f04cd59644')
        self.assertNotEqual(develop.VERSION,develop.build.release()['version'])
