#!/usr/bin/python3
"""Install only the new local procd service on the approved OpenWrt image."""
from pathlib import Path
import hashlib,json,os,stat,subprocess,sys,tempfile,time

ROOT=Path('/opt/m6-desktop/system')
BASE=ROOT/'opt/s800-desktop-v11'
INIT=Path('/etc/init.d/s800-power')
LAUNCH=Path('/usr/libexec/s800-power')
UNIT={INIT:'s800-power.init',LAUNCH:'s800-power.start'}
LINKS=[Path('/etc/rc.d/S99s800-power'),Path('/etc/rc.d/K01s800-power')]
ENV={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root','LANG':'C'}
sha=lambda data:hashlib.sha256(data).hexdigest()

def check(cond,why):
    if not cond:
        raise RuntimeError(why)

def call(*cmd):
    subprocess.run(cmd,env=ENV,cwd='/',check=True,timeout=18)

def safe_file(p,expected):
    s=p.lstat()
    return (stat.S_ISREG(s.st_mode) and stat.S_IMODE(s.st_mode)==0o755 and not s.st_uid
            and p.read_bytes()==expected)

def put(p,buf):
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        f.write(buf)
        f.flush()
        os.fchmod(f.fileno(),0o755)
        os.fsync(f.fileno())
    os.replace(f.name,p)
    check(safe_file(p,buf),'verify '+str(p))

def valid_link(p):
    return p.is_symlink() and os.readlink(p) in ('../init.d/s800-power',str(INIT))

def live():
    try:
        out=subprocess.check_output(['/bin/ubus','call','service','list','{"name":"s800-power"}'],
                                    env=ENV,timeout=3)
        inst=json.loads(out)['s800-power']['instances']['instance1']
        pid=int(inst['pid'])
        proc=Path('/proc')/str(pid)
        return (inst['running'] and inst['command']==[str(LAUNCH)]
               and str(BASE/'powerd.py').encode() in (proc/'cmdline').read_bytes().split(b'\0')
               and (BASE/'power.sock').is_socket())
    except (KeyError,OSError,ValueError,subprocess.SubprocessError):
        return False

def check_target():
    check(Path('/tmp/sysinfo/board_name').read_text().strip()=='friendlyelec,nanopi-m6','unexpected board')
    check(os.geteuid()==0 and os.readlink('/proc/1/exe')=='/sbin/procd','expected OpenWrt host')
    check(BASE.resolve()==BASE and Path(__file__).resolve()==BASE/'host.py','wrong installation root')
    check(sha(Path('/etc/init.d/m6-desktop').read_bytes())=='8e1f0d9ac396a0a5cc61cf92d642826d4ca4b5ea1eb862b844a3584d117ee242','desktop service changed')
    check(sha(Path('/usr/libexec/m6-desktop').read_bytes())=='08bb199d678b8d68df5b33e5146f4f2b45f4cfed3297a3617ed55c07176583b8','launcher changed')
    table=json.loads((BASE/'manifest.json').read_bytes())
    for name in ('powerd.py',*UNIT.values(),'host.py'):
        p=BASE/name
        check(p.resolve()==p and not p.stat().st_uid and not p.stat().st_mode&0o022 and
              sha(p.read_bytes())==table[name],'package mismatch '+name)
    for p in (BASE/'host.py',*UNIT,*LINKS):
        for d in p.parents:
            check(d.resolve()==d and not d.stat().st_uid and not d.stat().st_mode&0o022,'unsafe directory '+str(d))
    for p,name in UNIT.items():
        call('/bin/sh','-n',str(BASE/name))
        check(not os.path.lexists(p) or safe_file(p,(BASE/name).read_bytes()),'preserve '+str(p))
    for p in LINKS:
        check(not os.path.lexists(p) or valid_link(p),'preserve '+str(p))
    for p in ('/sbin/poweroff','/sbin/reboot','/etc/init.d/m6-desktop'):
        check(os.access(p,os.X_OK),'missing '+p)
    for sock in (BASE/'power.sock',BASE/'motion.sock'):
        if os.path.lexists(sock):
            check(sock.is_socket() and not sock.is_symlink() and not sock.stat().st_uid,'invalid local endpoint')

def main(mode):
    check_target()
    if mode=='plan':
        print('Host preflight OK, local service active:',live())
        return
    if mode=='rehearse':
        with tempfile.TemporaryDirectory(dir=BASE.parent) as tempdir:
            for p,name in UNIT.items():
                f=Path(tempdir)/name
                put(f,(BASE/name).read_bytes())
                check(safe_file(f,(BASE/name).read_bytes()),'dry run file check')
                f.unlink()
        print('Host staging and cleanup OK')
        return
    if mode=='apply':
        for p in (LAUNCH,INIT):
            if not p.exists():
                put(p,(BASE/UNIT[p]).read_bytes())
        if not all(valid_link(p) for p in LINKS):
            call(str(INIT),'enable')
        if not live():
            call(str(INIT),'start')
        for _ in range(60):
            if live() and (BASE/'motion.sock').is_socket():
                break
            time.sleep(.1)
        mode='verify'
    if mode=='verify':
        check(all(safe_file(p,(BASE/name).read_bytes()) for p,name in UNIT.items()),'unit files')
        check(all(valid_link(p) for p in LINKS),'autostart links')
        check(live(),'local power service not running')
        s=(BASE/'power.sock').stat()
        check(not s.st_uid and s.st_gid==1000 and stat.S_IMODE(s.st_mode)==0o660,'bad socket mode')
        if (BASE/'motion.sock').is_socket():
            h=(BASE/'motion.sock').stat()
            check(not h.st_uid and h.st_gid==1000 and stat.S_IMODE(h.st_mode)==0o660,'bad motion socket mode')
            print('S800 local power service and motion listener OK')
        else:print('S800 local power service OK, no motion listener')
    elif mode=='rollback':
        if INIT.exists():
            call(str(INIT),'stop')
            for _ in range(50):
                if not (BASE/'power.sock').exists() and not (BASE/'motion.sock').exists():
                    break
                time.sleep(.1)
            check(not live(),'local service busy')
            call(str(INIT),'disable')
        for p in LINKS:
            if valid_link(p):
                p.unlink()
        for p,name in UNIT.items():
            if p.exists():
                check(safe_file(p,(BASE/name).read_bytes()),'changed '+str(p))
                p.unlink()
        print('Removed only the S800 local power service')
    elif mode=='original':
        check(not any(os.path.lexists(p) for p in (*UNIT,*LINKS)) and not live(),'power service present')
        print('Original host state OK')
    else:
        raise ValueError(mode)

if __name__=='__main__':
    main(sys.argv[1])
