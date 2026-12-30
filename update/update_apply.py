#!/usr/bin/python3
"""Fixed-target S800 desktop updater. Never connects to the network or runs code from staging."""
"""TsingWin S800 desktop release format. No package code runs during verification."""
import hashlib, json, re, ctypes
from pathlib import Path

S8_VERSION='1.1.84'
S8_KEY='3ef6fa9228b67201432a6d3b313b7a68bef49455be342346de2e76e82d09243d'
S8_PRODUCT='TsingWin-S800-Desktop'
S8_TARGET='nanopi-m6-v2-aarch64'
S8_DOMAIN=b'TsingWin S800 desktop release v1\0'
S8_LIMIT=80*1024*1024
S8_INDEX_LIMIT=12*1024

class ReleaseError(ValueError):
    pass

def s8_require(ok,text='更新信息格式不正确'):
    if not ok:raise ReleaseError(text)

def s8_digest(blob):
    return hashlib.sha256(blob).hexdigest()

def s8_canonical(data):
    return json.dumps(data,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode('ascii')

def s8_version(v):
    s8_require(type(v) is str and re.fullmatch(r'(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2}',v),'版本号无效')
    return tuple(map(int,v.split('.')))

def s8_parse(blob):
    def unique(entries):
        result=dict(entries)
        s8_require(len(entries)==len(result))
        return result
    try:return json.loads(blob.decode('utf-8'),object_pairs_hook=unique,parse_constant=lambda _:s8_require(False))
    except (UnicodeError,ValueError,RecursionError,TypeError) as exc:
        raise ReleaseError('更新信息不完整或格式不正确') from exc

def s8_signature(message,sig,key,lib='/usr/lib/libsodium.so.26'):
    sodium=ctypes.CDLL(str(lib))
    check=sodium.crypto_sign_verify_detached
    check.argtypes=(ctypes.c_char_p,ctypes.c_char_p,ctypes.c_ulonglong,ctypes.c_char_p)
    check.restype=ctypes.c_int
    return sodium.sodium_init()>=0 and check(sig,message,len(message),key)==0

def s8_validate(rel):
    s8_require(type(rel) is dict and set(rel)=={'product','target','channel','version','previous','base','size',
        'filename','sha256','manifest','notes'})
    s8_require((rel['product'],rel['target'],rel['channel'])==(S8_PRODUCT,S8_TARGET,'stable'),'这份更新不适用于 S800 桌面')
    s8_require(s8_version(rel['version'])>s8_version(rel['previous']),'更新版本顺序错误')
    s8_require(rel['filename']=='S800-Desktop-v'+rel['version']+'.tar.gz','安装包文件名不正确')
    s8_require(type(rel['size']) is int and 1024<=rel['size']<=S8_LIMIT,'安装包大小超出范围')
    for k in ('base','sha256','manifest'):
        s8_require(type(rel[k]) is str and re.fullmatch('[0-9a-f]{64}',rel[k]))
    notes=rel['notes']
    s8_require(type(notes) is list and 1<=len(notes)<=5 and all(
        type(n) is str and 1<=len(n)<=90 and n.isprintable() for n in notes))
    return rel

def s8_verified(blob,current,installed,*,lib='/usr/lib/libsodium.so.26',install=False):
    s8_require(0<len(blob)<=S8_INDEX_LIMIT,'请先选择签名清单 .json')
    env=s8_parse(blob)
    s8_require(type(env) is dict and set(env)=={'release','signature'},'请选择 S800 桌面签名清单')
    sig=env['signature']
    s8_require(type(sig) is str and re.fullmatch('[0-9a-f]{128}',sig),'缺少有效的发布签名')
    rel=s8_validate(env['release'])
    s8_require(s8_signature(S8_DOMAIN+s8_canonical(rel),bytes.fromhex(sig),bytes.fromhex(S8_KEY),lib),
               '签名校验失败，已阻止安装')
    target=s8_version(rel['version'])
    if not install and target==s8_version(current):
        s8_require(installed==rel['manifest'],'同版本的文件清单不一致，请联系维护人员')
    else:
        s8_require(target>s8_version(current),'已阻止安装旧版本')
        s8_require(rel['previous']==current and rel['base']==installed,'当前版本与更新要求不符')
    return rel

import fcntl, os, sys, time, stat, tempfile, tarfile, subprocess, shutil, platform

ROOT=Path('/opt/m6-desktop/system')
APP=ROOT/'opt/s800-desktop-v11'
VAULT=ROOT/'opt/.s800-upgrades'
STATUS=ROOT/'opt/s800-upgrade-state.json'
TRACKED=('opt/miniai-store/store_route.py','opt/miniai-store/client.py', 'opt/miniai-store/vendor_workspace.py', 'opt/miniai-store/wps_store_launch.py', 'opt/m6-shell/bin/m6-switch')+('opt/sogou/engine.py','usr/local/bin/r5s-display-settings','opt/m6-shell/shell.py','opt/m6-shell/rc.xml','opt/sogou/chooser.py',
 'opt/workbuddy/start','opt/m6-shell/bin/xfdesktop-m6','opt/m6-accel/session/bin/labwc',
 'opt/m6-accel/before/release-core.sha256','opt/m6-shell/M6-Light/openbox-3/themerc',
 'opt/m6-shell/menu.css','opt/m6-shell/desktop.css','opt/m6-accel/before/files.json')
DIRS={'','before','payload','look','look/bin','look/services','look/folders','look/wallpapers','look/thumbs','media'}
FIXED={'s800-ui','admin.py','s800-power.start','s800-power.init','powerd.py','update_apply.py','manifest.json',
       'payload/shell.py','payload/labwc','payload/xfdesktop-m6','look/bin/thunar','session.sh','host.py'}
PREFIX='s800-desktop-v11'
ENV={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C','HOME':'/root'}
UNIT='/etc/init.d/s800-power'
RESTART='/etc/init.d/m6-desktop'
GUARD=ROOT/'opt/m6-accel/starting'
RELEASE=ROOT/'usr/lib/libsodium.so.26'

def under_root(p):
    s8_require(p.resolve()==p)
    for d in (p,*p.parents):
        info=d.lstat()
        s8_require(info.st_uid==0 and not info.st_mode&0o022)

def private_dir(parent):
    parent.mkdir(mode=0o700,exist_ok=True)
    under_root(parent)
    s8_require(stat.S_IMODE(parent.stat().st_mode)==0o700)

def atomic(p,data,perm):
    fd,fn=tempfile.mkstemp(dir=p.parent,prefix='.desk.')
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data)
            os.fchmod(f.fileno(),perm)
            f.flush();os.fsync(f.fileno())
        os.replace(fn,p)
    finally:Path(fn).unlink(missing_ok=True)

def status(state,version):
    record={'state':state,'version':version,'time':int(time.time())}
    try:
        history=STATUS.with_name('s800-desktop-history.json')
        completed=('installed','restored','rejected','attention')
        if state in completed or state=='verifying':
            try:entries=s8_parse(history.read_bytes())
            except (ValueError,OSError):entries=[]
            if type(entries)!=list:entries=[]
            if state=='verifying':
                try:item=s8_parse(STATUS.read_bytes())
                except (ValueError,OSError):item={}
            else:item=record
            if type(item)==dict and item.get('state') in completed and item not in entries:
                atomic(history,s8_canonical((entries+[item])[-30:])+b'\n',0o644)
    except OSError:pass
    try:atomic(STATUS,s8_canonical(record)+b'\n',0o644)
    except OSError:pass


def user_file(parent,names,name,n,uid=1000):
    flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC
    folder=os.open(parent,flags|os.O_DIRECTORY)
    try:
        for d in names:
            child=os.open(d,flags|os.O_DIRECTORY,dir_fd=folder)
            os.close(folder)
            folder=child
            props=os.fstat(child)
            s8_require(props.st_uid==uid and not props.st_mode&0o022)
        fd=os.open(name,flags|os.O_NONBLOCK,dir_fd=folder)
    finally:os.close(folder)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(fd)
        s8_require(stat.S_ISREG(st.st_mode) and st.st_uid==uid and st.st_nlink==1
            and 0<st.st_size<=n and not st.st_mode&0o022)
        while True:
            chunk=f.read(min(n+1,128*1024))
            if not chunk:return
            n-=len(chunk)
            s8_require(n>=0)
            yield chunk

def unbox(archive,dest,rel):
    # Only accept the small USTAR layout produced by tools/package.py. No extractall, links or devices.
    dest.mkdir(mode=0o755)
    os.chmod(dest,0o755)
    members={}
    dirs=set()
    total=0
    with tarfile.open(archive,mode='r|gz',errorlevel=2) as tf:
        for item in tf:
            target=item.name
            s8_require(target==PREFIX or target.startswith(PREFIX+'/'))
            leaf=target[len(PREFIX)+1:]
            s8_require(len(members)+len(dirs)<256 and len(leaf)<=154 and not item.pax_headers
                and not item.sparse and (not leaf or all(re.fullmatch(r'[a-zA-Z0-9_\-][a-zA-Z0-9._\-]*',p)
                                                    for p in leaf.split('/'))))
            path=dest/leaf
            if item.isdir():
                s8_require(leaf in DIRS and leaf not in dirs and item.size==0)
                dirs.add(leaf)
                if leaf:path.mkdir(mode=0o755);os.chmod(path,0o755)
                continue
            total+=item.size
            s8_require(item.type==tarfile.REGTYPE and 0<item.size<=36*1024*1024 and total<=200*1024*1024
                and leaf not in members and leaf not in DIRS and leaf.rpartition('/')[0] in dirs)
            with tf.extractfile(item) as inp:blob=inp.read(item.size)
            s8_require(len(blob)==item.size)
            members[leaf]=s8_digest(blob)
            with path.open('xb') as dst:
                dst.write(blob)
                os.fchmod(dst.fileno(),0o755 if blob.startswith((b'#!',b'\x7fELF')) else 0o644)
                dst.flush();os.fsync(dst.fileno())
    s8_require(dirs==DIRS and FIXED<=members.keys() and members.pop('manifest.json')==rel['manifest'])
    s8_require(s8_parse((dest/'manifest.json').read_bytes())==members)
    return members

def prepare(reader,expected,work,installed,version,lib):
    raw=b''.join(reader('channel.json',S8_INDEX_LIMIT))
    s8_require(s8_digest(raw)==expected,'签名清单已变更')
    rel=s8_verified(raw,version,installed,lib=lib,install=True)
    fn=work/'incoming.gz'
    hashed=hashlib.sha256()
    with fn.open('xb') as f:
        for chunk in reader('bundle.tar.gz',rel['size']):
            hashed.update(chunk)
            f.write(chunk)
        s8_require(f.tell()==rel['size'] and hashed.hexdigest()==rel['sha256'])
    unbox(fn,work/'desktop',rel)
    fn.unlink()
    atomic(work/'release.json',raw,0o600)
    return rel

def exchange(a,b):
    fn=ctypes.CDLL(None,use_errno=True).renameat2
    fn.argtypes=(ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint)
    if fn(-100,os.fsencode(a),-100,os.fsencode(b),2)!=0:
        code=ctypes.get_errno()
        raise OSError(code,os.strerror(code))

def backup(root,folder,files=TRACKED):
    folder.mkdir(mode=0o700)
    index={}
    for i,rel in enumerate(files):
        p=root/rel
        under_root(p)
        s8_require(stat.S_ISREG(p.lstat().st_mode) and p.stat().st_size<24*1024*1024)
        data=p.read_bytes()
        index[rel]=[str(i),stat.S_IMODE(p.stat().st_mode),s8_digest(data)]
        atomic(folder/str(i),data,0o600)
    atomic(folder/'index.json',s8_canonical(index),0o600)
    return index

def restore(root,folder,index,files=TRACKED):
    s8_require(set(index)==set(files))
    for rel in files:
        name,mode,sha=index[rel]
        blob=(folder/name).read_bytes()
        s8_require(s8_digest(blob)==sha)
        under_root((root/rel).parent)
        atomic(root/rel,blob,mode)
    os.sync()

def run(*args,timeout=70,required=True):
    result=subprocess.run(args,cwd='/',env=ENV,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,shell=False,close_fds=True,timeout=timeout,check=False)
    if required:result.check_returncode()
    return result.returncode==0

def stop_service():
    run(UNIT,'stop',timeout=14,required=False)
    for _ in range(90):
        if not any((APP/n).exists() for n in ('power.sock','motion.sock')):return
        time.sleep(.1)
    raise RuntimeError('service busy')

def hdmi_generation():
    """Kernel identity of this appliance's current, installed HDMI compositor."""
    result=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdecimal():continue
        try:
            if proc.stat().st_uid!=1000 or (proc/'comm').read_bytes()!=b'labwc\n':continue
            marker=(proc/'stat').read_bytes().rsplit(b')',1)[1].split()[19]
            if (not os.path.samefile(proc/'root',ROOT) or
                not os.path.samefile(proc/'exe',ROOT/'opt/m6-accel/session/bin/labwc') or
                b'WLR_DRM_DEVICES=/dev/dri/card0' not in (proc/'environ').read_bytes().split(b'\0')):continue
            if marker==(proc/'stat').read_bytes().rsplit(b')',1)[1].split()[19]:
                result.append((int(proc.name),int(marker)))
        except (OSError,IndexError,ValueError):continue
    return result[0] if len(result)==1 else None

def verified_session(previous=None):
    # procd may return from restart while the OLD compositor and ready socket
    # still answer probes. Wait for a different start time and re-check after
    # both the desktop and graphics probes, including the early-boot guard.
    deadline=time.monotonic()+80
    candidate=None
    while time.monotonic()<deadline:
        time.sleep(1)
        conn=hdmi_generation()
        if (not conn or conn==previous or GUARD.exists() or
                not all((APP/n).is_socket() for n in ('power.sock','motion.sock'))):
            candidate=None
            continue
        if candidate!=conn:
            candidate=conn
            continue
        try:
            if (run(str(APP/'s800-ui'),'verify',timeout=26,required=False)
                and run(str(APP/'graphics-verify'),timeout=25,required=False)
                and not GUARD.exists() and hdmi_generation()==candidate):
                return True
        except subprocess.TimeoutExpired:pass
        candidate=None
    raise RuntimeError('desktop did not become ready')

def change(work,version,prior):
    # The service loader and init script must stay identical. This channel can only update the desktop.
    candidate=work/'desktop'
    wrapper=str(APP/'s800-ui')
    for name in ('s800-power.start','s800-power.init'):
        s8_require((candidate/name).read_bytes()==(APP/name).read_bytes())
    run(wrapper,'verify')
    run(str(APP/'graphics-verify'))
    previous=hdmi_generation()
    s8_require(previous and not GUARD.exists())
    index=backup(ROOT,work/'saved')
    switched=False
    touched=False
    status('installing',version)
    try:
        stop_service()
        exchange(APP,candidate)
        switched=True
        run(wrapper,'rehearse')
        touched=True
        run(wrapper,'apply')
        run(wrapper,'verify')
        os.sync()
        run(RESTART,'restart',timeout=32)
        verified_session(previous)
        status('installed',version)
    except Exception:
        if switched:
            stop_service()
            exchange(APP,candidate)
            if touched:restore(ROOT,work/'saved',index)
        run(UNIT,'start',required=False)
        old=hdmi_generation() if touched else None
        if touched:run(RESTART,'restart',timeout=32)
        verified_session(old)
        status('restored',prior)
        return False
    return True

def appliance():
    s8_require(os.getuid()==0 and os.readlink('/proc/1/exe')=='/sbin/procd'
        and Path('/proc/device-tree/model').read_bytes().rstrip(b'\0')==b'FriendlyElec NanoPi M6 V2'
        and platform.machine()=='aarch64')
    for p in (APP,APP/'manifest.json',ROOT/'home',RELEASE.resolve()):under_root(p)
    s8_require(not GUARD.exists())
    private_dir(VAULT)

def perform_update(sha,version=S8_VERSION):
    appliance()
    s8_require(re.fullmatch(r'[0-9a-f]{64}',sha))
    os.umask(0o022)
    with (VAULT/'lock').open('ab') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        status('verifying',version)
        work=None
        try:
            s8_require(shutil.disk_usage(VAULT).free>=350*1024*1024)
            installed=s8_digest((APP/'manifest.json').read_bytes())
            work=Path(tempfile.mkdtemp(prefix='from-'+version+'-',dir=VAULT))
            def reader(name,n):
                return user_file(ROOT/'home',('m6','.local','share','s800-ui-v11','updates'),name,n)
            rel=prepare(reader,sha,work,installed,version,RELEASE)
            # Only cross release boundaries using the same pinned key and the exact next version.
            for relpath in ('payload/shell.py','update_apply.py'):
                data=(work/'desktop'/relpath).read_bytes()
                s8_require(S8_KEY.encode() in data and ("S8_VERSION='"+rel['version']+"'").encode() in data)
        except Exception:
            if work and work.parent==VAULT:shutil.rmtree(work,ignore_errors=True)
            status('rejected',version)
            raise
        try:
            return change(work,rel['version'],version)
        except Exception:
            status('attention',version)
            raise

if __name__=='__main__':
    s8_require(len(sys.argv)==2 and Path(__file__).resolve()==APP/'update_apply.py')
    sys.exit(0 if perform_update(sys.argv[1]) else 1)
