#!/usr/bin/python3 -IB
"""Reusable GIMP 3.2.4 cache, only from a clean offline test profile on this exact image."""
from pathlib import Path as P
import hashlib, os, re, sys, tempfile, stat

sha='6bd22a510f066c9d3f1a9c79f18d8122c7a1f5f96cd8e75b33a1a562c09df5b7'
root=P('/opt/s800-workstation')
seed=root/'gimp-pluginrc'
prefs=b'(prev-language "zh_CN:zh-zh_CN.UTF-8")\n(config-version "3.2.4")\n(show-welcome-dialog no)\n'

def valid(raw):
    if hashlib.sha256(raw).hexdigest()!=sha: return False
    entries=re.findall(rb'(?m)^\(plug-in-def "([^"]+)" ([0-9]+)',raw)
    if len(entries)!=123 or len(set(x[0] for x in entries))!=123: return False
    for location,stamp in entries:
        if not re.fullmatch(rb'\$\{gimp_plug_in_dir\}/(?:plug-ins|extensions)/[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*',location):return False
        plug=P('/usr/lib/gimp/3.0')/location.decode().split('/',1)[1]
        if not plug.is_file() or plug.stat().st_uid!=0 or int(plug.stat().st_mtime)!=int(stamp):return False
    return True

def install(src):
    if os.getuid()!=0 or root.resolve()!=root or root.stat().st_uid or root.stat().st_mode&0o022:
        raise ValueError('Expected a root-owned installation')
    if not re.fullmatch(r'/tmp/s800-qa[.][A-Za-z0-9]{8}/m6-ui-preview/\.config/GIMP/3\.2/pluginrc',str(src)):
        raise ValueError('Expected a disposable desktop')
    if src.resolve()!=src or not src.is_file() or src.stat().st_uid!=1000 or src.stat().st_size!=286241:
        raise ValueError('Unexpected cache file')
    with src.open('rb') as f:
        raw=f.read(286242)
    if not valid(raw):raise ValueError('Cache does not match the approved system plug-ins')
    with tempfile.NamedTemporaryFile(dir=root,delete=False) as f:
        f.write(raw)
        os.fchmod(f.fileno(),0o644)
    os.replace(f.name,seed)
    print('GIMP 3.2.4 pluginrc 123',sha)

def first(home):
    profile=home/'.config/GIMP'
    if profile.exists() or profile.is_symlink() or profile.resolve()!=profile:return False
    if os.environ.get('LANG')!='zh_CN.UTF-8' or os.environ.get('LANGUAGE')!='zh_CN:zh':return False
    if not seed.is_file() or seed.resolve()!=seed or seed.stat().st_uid or seed.stat().st_mode&0o022:return False
    raw=seed.read_bytes()
    if not valid(raw):return False
    try:profile.mkdir(0o700)
    except FileExistsError:return False
    d=profile/'3.2'
    d.mkdir(0o700)
    for n,b in [('pluginrc',raw),('gimprc',prefs)]:
        with (d/n).open('xb') as f:f.write(b)
    return True

if __name__=='__main__':install(P(sys.argv[1]))
