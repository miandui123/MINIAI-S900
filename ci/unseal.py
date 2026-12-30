"""Offline restore of encrypted CI results. Requires cryptography and zstandard."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import struct
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BLOCK = 128 * 1024**2
PREFIX = b'MINIAI-S900/candidate/v1/'
IMAGE_SIZES = {"tf":20*1024**3, "ssd":20*1024**3, "emmc":3*1024**3}


def decrypt(key, name, data):
    return AESGCM(key).decrypt(data[:12], data[12:], PREFIX + name.encode('ascii'))


def read_index(folder, key):
    index = json.loads(decrypt(key, "images", (folder/"images.sealed").read_bytes()))
    if not re.fullmatch(r'candidate-(tf|ssd)-[0-9]+-[0-9]+',index["label"]):
        raise ValueError("Invalid release name")
    if list(index['images']) not in (['tf'],['ssd','emmc']):
        raise ValueError("Unexpected image set")
    return index


def restore(folder, dest, key):
    try:
        import zstandard
    except ModuleNotFoundError:
        import subprocess
        def unpack(data):
            return subprocess.run(['zstd','-qdc'],input=data,stdout=subprocess.PIPE,check=True).stdout
    else:
        def unpack(data):
            return zstandard.ZstdDecompressor().decompress(data,max_output_size=BLOCK)
    index = read_index(folder,key)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    for medium, info in index['images'].items():
        size = IMAGE_SIZES[medium]
        digest=hashlib.sha256()
        i=0
        temp=dest/(medium+'.partial')
        with temp.open("xb") as f:
            for k, part in enumerate(info["parts"]):
                item = folder/('%s-%03d.sealed'%(medium,k))
                h=hashlib.sha256()
                with item.open('rb') as stream:
                    while prefix:=stream.read(4):
                        length=struct.unpack('>I',prefix)[0]
                        if not 28<length<2*BLOCK or i*BLOCK>=size:
                            raise ValueError("Invalid frame")
                        raw=stream.read(length)
                        h.update(prefix)
                        h.update(raw)
                        data=decrypt(key, "%s/%s/%d"%(index["label"],medium,i),raw)
                        block=unpack(data)
                        if len(block)!=BLOCK:
                            raise ValueError("Unexpected block length")
                        digest.update(block)
                        f.write(block)
                        i+=1
                if h.hexdigest()!=part:
                    raise ValueError("Damaged part")
                print('Checked',item.name,flush=True)
        if temp.stat().st_size!=size or digest.hexdigest()!=info['sha256']:
            raise ValueError("Incomplete image")
    # Both members of an SSD pair must pass before either becomes flashable.
    for medium, info in index['images'].items():
        final = dest/('MINIAI-S900-'+index['label']+'-'+medium+'.img')
        (dest/(medium+'.partial')).rename(final)
        (dest/(final.name+'.sha256')).write_text(info['sha256']+'  '+final.name+'\n')
        print("Verified",final)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    p.add_argument('key_file',type=Path)
    p.add_argument('new_folder',type=Path)
    args=p.parse_args()
    restore(args.folder,args.new_folder,base64.b64decode(args.key_file.read_bytes().strip(),validate=True))
