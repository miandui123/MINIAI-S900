"""Unauthenticated, reordered, or truncated bytes must never become disk images."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ci'))
import publish
import unseal


class SealedImages(unittest.TestCase):
    def test_roundtrip_both_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            key=os.urandom(32)
            sizes={'emmc':128*1024, 'ssd':256*1024}
            label='candidate-ssd-123-1'
            metadata={'label':label,'images':{}}
            with patch.dict(unseal.IMAGE_SIZES,sizes),patch.object(unseal,'BLOCK',65536),patch.object(publish,'BLOCK',65536):
                for medium in ('ssd','emmc'):
                    source=root/(medium+'.test')
                    source.write_bytes(os.urandom(sizes[medium]))
                    metadata['images'][medium]=publish.pack(source,medium,label,key,root,lambda p,h: None)
                (root/'images.sealed').write_bytes(publish.seal(key,'images',json.dumps(metadata).encode()))
                with self.assertRaises(InvalidTag):
                    unseal.read_index(root,os.urandom(32))
                dest=root/'restore'
                unseal.restore(root,dest,key)
                for medium in sizes:
                    out=dest/('MINIAI-S900-'+label+'-'+medium+'.img')
                    self.assertEqual(out.read_bytes(),(root/(medium+'.test')).read_bytes())
                part=root/'emmc-000.sealed'
                raw=part.read_bytes()
                part.write_bytes(raw[:-10])
                with self.assertRaises((ValueError,InvalidTag)):
                    unseal.restore(root,root/'bad',key)
                self.assertFalse(list((root/'bad').glob('*.img')))

    def test_name_binding(self):
        key=os.urandom(32)
        raw=publish.seal(key,'candidate-ssd-18-1/ssd/1',b'example')
        with self.assertRaises(InvalidTag):
            unseal.decrypt(key,'candidate-ssd-18-1/ssd/0',raw)
