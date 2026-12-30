#!/usr/bin/python3
"""Verify the staged or installed S800 GUI without opening it or reading user data."""
import hashlib,json,os,re,stat
from pathlib import Path

base=Path(__file__).resolve().parent
image=base/'runtime'

def check(ok,msg):
    if not ok:raise RuntimeError(str(msg))

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def owned(p):
    st=p.lstat()
    check(st.st_uid==0 and (stat.S_ISLNK(st.st_mode) or not st.st_mode&0o6022),p)

def verify():
    check(base.parent==Path('/opt') and (base.name=='s800-chatgpt' or
          re.fullmatch(r'\.s800-chatgpt\.[A-Za-z0-9]{8}',base.name)),'unknown install path')
    for p in (base,image,base/'launch.py',base/'publish.py',base/'chatgpt.desktop.in',
              base/'dependencies.json',base/'release.json',image/'usr/local/bin/xdg-open'):
        owned(p)
        check(not p.is_symlink(),p)
    release=json.loads((base/'release.json').read_bytes())
    check((release['package'],release['arch'],release['version'])==
          ('chatgpt','arm64','26.1212.42035'),'wrong release')
    check(release['sha256']=='8bc0ba9be59676b2393be3ab9261e293a1af63976dbaca3a4d00d9a930133ba1',
          'wrong package fingerprint')
    deps=json.loads((base/'dependencies.json').read_bytes())
    app=release['files']
    check(len(app)==3034 and len(deps)==64 and not set(app).intersection(deps),'unexpected manifest')
    for name,meta in (app|deps).items():
        p=image/name
        check(p.is_relative_to(image) and p.parent.resolve()==p.parent,name)
        owned(p)
        if 'link' in meta:
            check(p.is_symlink() and os.readlink(p)==meta['link'] and p.resolve().is_relative_to(image),name)
        else:
            check(p.is_file() and not p.is_symlink() and p.stat().st_size==meta['size']
                  and digest(p)==meta['sha256'],name)
    check(digest(image/'usr/local/bin/xdg-open')==
          '7b383f46f1b59dd9365a6f7a57e0697193226b2974a8377ff1b5b99d5fb6b15b','URL bridge changed')
    for p in (base/'launch.py',image/'usr/lib/chatgpt/ChatGPT',image/'usr/local/bin/xdg-open'):
        check(os.access(p,os.X_OK),p)
    for d in ('usr/local/bin','usr/bin','bin'):
        check(not os.path.lexists(image/d/'codex'),d+'/codex was exported')
    print('Verified ChatGPT',release['version'],release['arch'],len(app),'entries and',len(deps),
          'dependency entries. No standalone CLI in the image PATH.')

if __name__=='__main__':verify()
