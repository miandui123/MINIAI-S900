"""Offline inputs and GitHub authorization have independent trust boundaries."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ci'))
import local


class LocalBuildTests(unittest.TestCase):
    def test_offline_tf_and_ssd(self):
        with patch.dict(os.environ, {'MINIAI_OFFLINE_TF': '/inputs'}, clear=True), \
                patch.object(local, 'credential', side_effect=AssertionError), \
                patch.object(local, 'restore_tf_inputs') as restore:
            work = Path('/output')
            for target in ('tf','ssd'):
                for development in (False,True):
                    local.main(target, work, Path('/cache'), development)
                    restore.assert_called_with(Path('/inputs'), work, development)
            with self.assertRaises(ValueError):
                local.main('desktop', work, Path('/cache'))
            os.environ['MINIAI_PERMIT_DIR'] = '/exchange'
            with self.assertRaises(ValueError):
                local.main('tf', work, Path('/cache'))

    def test_bad_seed_fails_before_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            release = local.prepare.build.release()
            for name in ('unit.local.json', 'base.img', release['filename']):
                (folder/name).write_bytes(b'{}')
            with self.assertRaisesRegex(ValueError, 'input size'):
                local.restore_tf_inputs(folder, folder/'work')
            self.assertFalse((folder/'work').exists())

    def test_external_permit_needs_all_shards(self):
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(local, 'request', side_effect=AssertionError):
            with self.assertRaises(RuntimeError):
                local.populate(None, Path(temp), [local.INDEX['package']])

    def test_public_repo_does_not_start_download(self):
        with patch.dict(os.environ, {}, clear=True), \
                patch.object(local, 'credential', return_value='fixture'), \
                patch.object(local, 'request', return_value={'private':False}), \
                patch.object(local, 'populate', side_effect=AssertionError):
            with self.assertRaisesRegex(RuntimeError, 'docs/R2.md'):
                local.main('tf', Path('/out'), Path('/cache'))

    def test_no_fallback_from_github_errors(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {}, clear=True), \
                patch.object(local, 'credential', side_effect=RuntimeError('no credential')), \
                patch.object(local, 'restore_tf_inputs') as offline:
            with self.assertRaisesRegex(RuntimeError, 'no credential'):
                local.main('tf', Path(temp)/'out', Path(temp)/'cache')
            offline.assert_not_called()
