"""Seal checked test images. Publish only complete private pre-releases, never OTA."""
import base64
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess as sp
import sys
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from unseal import BLOCK, PREFIX, IMAGE_SIZES, decrypt

REPO="miandui123/MINIAI-S900"


def seal(key,name,data):
    nonce=os.urandom(12)
    raw=nonce+AESGCM(key).encrypt(nonce,data,PREFIX+name.encode('ascii'))
    if decrypt(key,name,raw)!=data:
        raise ValueError('Failed output verification')
    return raw


def gh(*args):
    return sp.check_output(['gh',*args],text=True,timeout=480).strip()


def pack(file,medium,label,key,temp,upload):
    if file.is_symlink() or not file.is_file() or file.stat().st_size!=IMAGE_SIZES[medium]:
        raise ValueError('Unexpected output size')
    parts=[]
    digest=hashlib.sha256()
    i=0
    with file.open('rb') as src:
        while i*BLOCK<IMAGE_SIZES[medium]:
            path=temp/('%s-%03d.sealed'%(medium,len(parts)))
            h=hashlib.sha256()
            with path.open('xb') as f:
                while i*BLOCK<IMAGE_SIZES[medium] and f.tell()<640*1024**2:
                    raw=src.read(BLOCK)
                    if len(raw)!=BLOCK:
                        raise ValueError('Truncated file')
                    digest.update(raw)
                    compressed=sp.run(['zstd','-q','-3','-c'],input=raw,stdout=sp.PIPE,check=True).stdout
                    frame=seal(key,'%s/%s/%d'%(label,medium,i),compressed)
                    record=struct.pack('>I',len(frame))+frame
                    f.write(record)
                    h.update(record)
                    i+=1
            upload(path,h.hexdigest())
            parts.append(h.hexdigest())
    print('Sealed',medium,digest.hexdigest(),flush=True)
    return dict(sha256=digest.hexdigest(),parts=parts)


def main(work,profile):
    if (work/'check-passed').read_text().strip()!=profile or profile not in ('ssd','tf'):
        raise ValueError("No validation result")
    if os.environ['GITHUB_REPOSITORY']!=REPO or os.environ['GITHUB_REF']!='refs/heads/main':
        raise ValueError('Unexpected repository')
    if gh('api','repos/'+REPO,'--jq','.visibility')!='private':
        raise ValueError('A private repository is required')
    key=base64.b64decode(os.environ.pop('MINIAI_KEY'),validate=True)
    label='candidate-%s-%s-%s'%(profile,os.environ['GITHUB_RUN_ID'],os.environ['GITHUB_RUN_ATTEMPT'])
    index={'label':label,'source':os.environ['GITHUB_SHA'],'images':{}}
    gh('release','create',label,'--draft','--prerelease','--target',index['source'],'--latest=false',
       '--title','MINIAI-S900 1.1.84 · '+profile.upper()+' · '+label,
       '--notes','加密候选镜像。离线检查通过，待样机冷启动验收。下载全部 .sealed 文件，按此提交的 docs/ACTIONS.md 还原。')
    def upload(p,sha):
        for retry in range(4):
            try:
                gh('release','upload',label,str(p),'--clobber')
                assets=json.loads(gh('release','view',label,'--json','assets'))['assets']
                if any(a['name']==p.name and a['size']==p.stat().st_size and a.get('digest')=='sha256:'+sha for a in assets):
                    print('Verified release asset',p.name,flush=True)
                    p.unlink()
                    return
            except (sp.CalledProcessError,sp.TimeoutExpired):
                pass
            time.sleep(4*(retry+1))
        raise RuntimeError("Asset verification failed")
    for medium in ([profile] if profile=='tf' else ['ssd','emmc']):
        f='emmc.img.building' if medium=='emmc' else 'verify.img.building'
        index['images'][medium]=pack(work/f,medium,label,key,work,upload)
    p=work/'images.sealed'
    p.write_bytes(seal(key,"images",json.dumps(index).encode()))
    upload(p,hashlib.sha256(p.read_bytes()).hexdigest())
    gh('release','edit',label,'--draft=false','--prerelease','--latest=false')
    url=gh('release','view',label,'--json','url','--jq','.url')
    print('Verified encrypted release',url)
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as f:
        print('### '+profile.upper()+' 已通过离线检查',file=f)
        print('[下载加密候选镜像]('+url+') · 实机冷启动待验',file=f)


if __name__=='__main__':
    main(Path(sys.argv[1]),sys.argv[2])
