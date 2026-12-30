import sys,unittest,copy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import build
from cryptography.exceptions import InvalidSignature

class GuardTests(unittest.TestCase):
    def test_channel_tamper(self):
        data=copy.deepcopy(build.read_json(build.ROOT/'update/channel.json'))
        data['release']['version']='9.9.9'
        with patch.object(build,'read_json',return_value=data):
            with self.assertRaises(InvalidSignature):
                build.release()
    def test_reject_external_path(self):
        with TemporaryDirectory() as t:
            with self.assertRaises(ValueError):
                build.safe(Path(t).resolve(),'../outside')
    def test_reject_missing_objects(self):
        # Exercise the missing binary first, independently of local source edits.
        read=build.read_json
        def binary_first(path):
            obj=read(path)
            return sorted(obj,key=lambda row: 'external' not in row) if path.name=='package.json' else obj
        with TemporaryDirectory() as t, patch.object(build,'read_json',side_effect=binary_first):
            with self.assertRaises(FileNotFoundError):
                build.signed_archive(Path(t).resolve())
    def test_no_storage_profile_overlap(self):
        db=build.read_json(build.ROOT/'config/overlay.json')
        self.assertFalse(db['shared'].keys() & db['ssd'].keys())
        self.assertFalse(db['shared'].keys() & db['tf'].keys())
        self.assertNotIn('host/etc/init.d/miniai-nvme-ok', db['tf'])
        tf=(build.ROOT/db['tf']['host/usr/libexec/miniai-unit']['source']).read_text()
        self.assertIn('/dev/mmcblk0p10',tf)
        self.assertNotIn('nvme0n1',tf)
    def test_lock_sources(self):
        for profile in build.read_json(build.ROOT/'config/overlay.json').values():
            for item in profile.values():
                b=build.safe(build.ROOT,item['source']).read_bytes()
                if b'@LEGACY_HOST@' not in b:
                    self.assertEqual(build.sha(b),item['sha256'],item['source'])
if __name__=='__main__':
    unittest.main()
