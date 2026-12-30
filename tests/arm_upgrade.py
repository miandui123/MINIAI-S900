"""Run from arm_upgrade.sh only. Neither service actions nor hardware calls are allowed."""
import hashlib
import functools
import json
import os
from pathlib import Path
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile

assert Path(__file__)==Path('/arm_upgrade.py') and Path('/arm-test').is_file()
assert not Path('/proc/1').exists() and os.geteuid()==0
os.umask(0o022)
old=Path('/opt/s800-desktop-v11')
u=runpy.run_path(str(old/'update_apply.py'))['change'].__globals__
assert u['S8_VERSION']=='1.1.84'
sodium='/usr/lib/libsodium.so.26'
field=Path('/legacy.json').is_file()
watched=set(u['TRACKED'])
extra=set()
if field:
    raw=Path('/target.json').read_bytes()
    pub=u['S8_KEY']
    prior=Path('/legacy.json').read_bytes()
    before=json.loads(prior)['release']
    u['s8_verified'](prior,before['previous'],before['base'],lib=sodium,install=True)
    assert before['version']=='1.1.82'
    source=Path('/legacy.tar.gz')
    assert u['s8_digest'](source.read_bytes())==before['sha256']
    u['unbox'](source,Path('/opt/predecessor'),before)
    old.rename('/opt/reference')
    Path('/opt/predecessor').rename(old)
    u=runpy.run_path(str(old/'update_apply.py'))['change'].__globals__
    assert pub==u['S8_KEY'] and u['S8_VERSION']=='1.1.82'
    # Reconstruct the predecessor's managed files, using 84's archived "before"
    # versions for integrations that only became tracked in that release.
    extra=watched.difference(u['TRACKED'])
    if sys.argv[1:] == ['--simulate-extended-backup']:
        # Only inject the proposed coverage into an ephemeral test process.
        # No change to either signed package or to signature verification.
        assert len(extra)==5
        for op in ('backup','restore'):
            u[op]=functools.partial(u[op], files=tuple(sorted(watched)))
        print('SIMULATION: expanded backup to',len(watched),'managed files')
    dbfile=Path('/opt/m6-accel/before/files.json')
    db=json.loads(dbfile.read_bytes())
    for name in sorted(watched):
        dest=Path('/')/name
        if dest==dbfile:
            continue
        src=(Path('/opt/reference/before') if name in extra else old/'payload')/dest.name
        mode=stat.S_IMODE(dest.stat().st_mode)
        dest.write_bytes(src.read_bytes())
        if str(dest) in db:
            db[str(dest)]['new']={'sha':u['s8_digest'](dest.read_bytes()),'mode':mode}
    dbfile.write_text(json.dumps(db,sort_keys=True,indent=1))
    version=before['version']
    package=Path('/target.tar.gz')
else:
    raw=Path('/DEV-channel.json').read_bytes()
    pub=json.loads(Path('/DEV-info.json').read_bytes())['public']
    version='1.1.84'
    package=Path('/DEV-desktop.tar.gz')
release=json.loads(raw)['release']
base=hashlib.sha256((old/'manifest.json').read_bytes()).hexdigest()
assert base==release['base']
if field:
    u['s8_verified'](raw,version,base,install=True,lib=sodium)
    print('ARM: original signed 82 to 84 accepted, extra files monitored',len(extra))
else:
    try:
        u['s8_verified'](raw,version,base,install=True,lib=sodium)
    except u['ReleaseError'] as err:
        assert '签名校验失败' in str(err)
    else:
        raise RuntimeError('Stock device accepted a test signature')
    print('ARM: stock 1.1.84 refuses the development identity')
    assert u['S8_KEY']!=pub
    u['S8_KEY']=pub

original=subprocess.Popen
def arm(argv,*a,**kw):
    native=shutil.which(str(argv[0]))
    assert native in ('/usr/bin/desktop-file-validate','/bin/sh','/usr/bin/update-desktop-database')
    return original(['/arm-test','-0',str(argv[0]),native,*argv[1:]],*a,**kw)
subprocess.Popen=arm

def admin(action):
    # Exercise the real admin entry point, deploy manager, DB checks and writes.
    runpy.run_path(str(old/'admin.py'))['main'](action)

def run(cmd,*args,**kwargs):
    if cmd==str(old/'s800-ui'):
        assert args in [('verify',),('rehearse',),('apply',)]
        admin(args[0])
    else:
        assert cmd in (u['UNIT'],u['RESTART'],str(old/'graphics-verify'),'/opt/m6-desktop/m6-graphics')
    return True

def session(_):
    if fail and (old/'manifest.json').read_bytes()!=start:
        raise RuntimeError('Simulated missing HDMI session')
    admin('verify')
    return True

def snapshot():
    paths=[Path('/')/x for x in watched]+[p for p in old.rglob('*') if p.is_file()]
    return {str(p):(hashlib.sha256(p.read_bytes()).digest(),stat.S_IMODE(p.stat().st_mode)) for p in paths}

def reader(name,limit):
    p=(Path('/target.json' if field else '/DEV-channel.json') if name=='channel.json' else package)
    assert p.stat().st_size<=limit
    with p.open('rb') as f:
        while data:=f.read(262144):
            yield data

start=(old/'manifest.json').read_bytes()
initial=snapshot()
baseline={k:(Path('/')/k).read_bytes() for k in extra}
drift=set()
u.update(ROOT=Path('/'),APP=old,STATUS=Path('/opt/s800-upgrade-state.json'),
         GUARD=Path('/simulated-guard'),run=run,stop_service=lambda:None,
         hdmi_generation=lambda:(1,1),verified_session=session)
for i in range(3):
    for fail in (True,False):
        with tempfile.TemporaryDirectory(dir='/opt') as temp:
            work=Path(temp)
            info=u['prepare'](reader,hashlib.sha256(raw).hexdigest(),work,base,version,sodium)
            for name in ('payload/shell.py','update_apply.py'):
                content=(work/'desktop'/name).read_text()
                assert pub in content and "S8_VERSION='"+info['version']+"'" in content
            ok=u['change'](work,info['version'],version)
            assert ok!=fail
            record=json.loads(u['STATUS'].read_bytes())
            assert record['state']==('restored' if fail else 'installed')
            if ok:
                assert hashlib.sha256((old/'manifest.json').read_bytes()).hexdigest()==info['manifest']
                assert Path('/opt/m6-shell/desktop.css').read_bytes()==(old/'payload/desktop.css').read_bytes()
                u['exchange'](old,work/'desktop')
                u['restore'](Path('/'),work/'saved',json.loads((work/'saved/index.json').read_bytes()))
                u['status']('restored',version)
                admin('verify')
            after=snapshot()
            changed=[k for k in sorted(extra) if initial['/'+k]!=after['/'+k]]
            if changed:
                print('FIELD DRIFT',i+1,'failure' if fail else 'restore',changed)
                drift.update(changed)
                # Restore only the disposable test fixture between independent cases.
                for name in changed:
                    (Path('/')/name).write_bytes(baseline[name])
            assert snapshot()==initial
            print('ARM PARTIAL' if changed else ('SIMULATION PASS' if '--simulate-extended-backup' in sys.argv else 'ARM PASS'),i+1,
                  'failed-start auto rollback' if fail else 'install and restore',len(initial),'files')
if drift:
    raise SystemExit('Incomplete historical rollback: '+str(len(drift))+' integrations outside previous tracking')
