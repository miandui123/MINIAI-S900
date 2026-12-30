#!/usr/bin/python3
"""Refresh only the user's panel companions. Never stop Labwc or a file window."""
import sys, json, os, subprocess as sp, stat, time, signal, tempfile
from pathlib import Path
home=Path.home()
run=Path(os.environ['XDG_RUNTIME_DIR'])
base=Path('/opt/s800-desktop-v11')
exe=Path('/opt/m6-shell/bin/xfdesktop-m6')
polished=base/'look/bin/thunar'
system=Path('/usr/bin/thunar')
config=home/'.config/m6-shell.json'
restore=home/'.local/share/s800-ui-v11/appearance.json'
tip='/desktop-icons/show-tooltips'
stock='/opt/m6-shell/backgrounds/'
factory=str(base/'look/wallpapers/TsingWin-Violet-Lake.png')
keys=['/backdrop/screen0/monitor'+name+'/workspace0/last-image' for name in ('HDMI-A-1','HEADLESS-1')]
def check(ok,msg):
    if not ok:raise RuntimeError(msg)
def validate(path):
    check(path.resolve()==path and not path.is_symlink(),'profile path changed')
    if path.exists():
        s=path.lstat()
        check(s.st_uid==1000 and stat.S_ISREG(s.st_mode),'profile owner or type changed')
def write(path,data,old):
    validate(path)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            if path.exists():os.fchmod(f.fileno(),stat.S_IMODE(path.stat().st_mode)&0o700)
            f.write((json.dumps(data,ensure_ascii=False,indent=2)+'\n').encode())
        check((path.read_bytes() if path.exists() else None)==old,'profile edited concurrently')
        os.replace(tmp,path)
    finally:
        if tmp:tmp.unlink(missing_ok=True)
def pref(key,value=...):
    cmd=['xfconf-query','-c','xfce4-desktop','-p',key]
    if value is ...:
        p=sp.run(cmd,timeout=3,capture_output=True,text=True)
        return p.stdout.rstrip('\n') if not p.returncode else None
    if value is None:
        if pref(key) is None:return
        cmd+=['-r']
    else:
        cmd+=['-n','-t','bool' if key==tip else 'string','-s',str(value)]
    sp.run(cmd,check=True,timeout=3)
    check(pref(key)==value,'preference was not saved')
def set_wall(before,target):
    if pref(keys[0])!=before:return
    if config.exists():
        raw=config.read_bytes()
        data=json.loads(raw)
        if data.get('wallpaper',before)==before:
            data['wallpaper']=target
            write(config,data,raw)
    for key in keys:
        if pref(key)==before:pref(key,target)
def appearance(upgrade):
    if upgrade:
        if restore.exists():return
        prev={k:pref(k) for k in keys+[tip]}
        restore.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        write(restore,prev,None)
        pref(tip,'false')
        if prev[keys[0]] in [stock+'bloom.jpg',stock+'bloom-night.jpg','/usr/share/r5s-mountain.jpg']:
            set_wall(prev[keys[0]],factory)
    elif restore.exists():
        prev=json.loads(restore.read_bytes())
        current=pref(keys[0])
        if current and current in {str(p) for p in (base/'look/wallpapers').glob('TsingWin-*.png')}:
            set_wall(current,prev[keys[0]])
        for k in keys:
            if pref(k)==factory and prev[k]!=factory:pref(k,prev[k])
        if pref(tip)=='false' and prev[tip] in (None,'true','false'):pref(tip,prev[tip])
        restore.unlink()
def process(name):
    pid=int((run/name).read_text())
    p=Path('/proc')/str(pid)
    check(p.stat().st_uid==os.getuid() and b'XDG_RUNTIME_DIR='+bytes(run) in (p/'environ').read_bytes().split(b'\0'),'desktop session changed')
    return p
def desktop():
    supervisor=process('m6-desktop.pid')
    check((supervisor/'cmdline').read_bytes().split(b'\0')[1:3]==[b'/opt/m6-shell/bin/m6-session',b'desktop'],'desktop supervisor')
    p=process('m6-desktop.child')
    check((p/'cmdline').read_bytes().split(b'\0')==[bytes(exe),b''] and
          (p/'stat').read_text().split()[3]==supervisor.name,'expected supervised desktop')
    return p
def reload_desktop():
    p=desktop()
    if not os.path.samefile(p/'exe',exe):
        os.kill(int(p.name),signal.SIGTERM)
        for i in range(100):
            time.sleep(.1)
            try:
                other=desktop()
                if other!=p and os.path.samefile(other/'exe',exe):break
            except (FileNotFoundError,ProcessLookupError,ValueError):continue
        else:raise RuntimeError('desktop did not restart')
    time.sleep(.25)
    check(os.path.samefile(desktop()/'exe',exe),'desktop restart failed')
    print('Desktop layer ready')
def owner(bus):
    from gi.repository import GLib,Gio
    try:
        return bus.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus',
                     'GetConnectionUnixProcessID',GLib.Variant('(s)',('org.xfce.Thunar',)),None,
                     Gio.DBusCallFlags.NONE,1600).unpack()[0]
    except GLib.Error as e:
        if 'NameHasNoOwner' in str(e):return None
        raise

def idle_daemon(proc):
    from gi.repository import Libxfce4windowing as Xfw,GLib
    if proc.stat().st_uid!=1000 or b'XDG_RUNTIME_DIR='+bytes(run) not in (proc/'environ').read_bytes().split(b'\0'):return False
    args=(proc/'cmdline').read_bytes().split(b'\0')[1:]
    if args not in ([b'--daemon',b''],[b'--gapplication-service',b'']):return False
    s=Xfw.Screen.get_default()
    for _ in range(2):
        while GLib.MainContext.default().iteration(False):pass
        if any(any('thunar' in (v or '').lower() for v in w.get_class_ids()) for w in s.get_windows()):return False
        for f in (proc/'fd').iterdir():
            try:
                path=os.readlink(f)
                if path.startswith(('/home/','/mnt/','/media/','/run/media/')) and not path.startswith(('/home/m6/.local/share/gvfs-metadata/','/home/m6/.cache/')):return False
                if path.startswith('/') and stat.S_ISREG(f.stat().st_mode):
                    flags=int((proc/'fdinfo'/f.name).read_text().split('flags:')[1].split()[0],8)
                    if flags & 3 and not path.startswith(('/memfd:', '/home/m6/.cache/','/run/user/1000/','/home/m6/.local/share/gvfs-metadata/')):return False
            except FileNotFoundError:continue
        time.sleep(.08)
    return True
def previous_service(proc):
    # After atomic directory exchange, /proc/.../exe refers to the old
    # inode. Only allow the signed 1.1.13 version and the ordinary system
    # executable; the idle/session/owner checks below still apply.
    import hashlib
    try:
        path=proc/'exe'
        if path.samefile(system):return True
        st=path.stat()
        return (st.st_uid==0 and stat.S_ISREG(st.st_mode) and not st.st_mode&0o6022 and
                st.st_size<2**21 and hashlib.sha256(path.read_bytes()).hexdigest()==
                '11676750f827de896b24585323c9a566aad9393f98097173048b322ec3d14c26')
    except OSError:return False

def reload_files(upgrade):
    import gi
    gi.require_version('Gtk','3.0')
    gi.require_version('Libxfce4windowing','0.0')
    from gi.repository import Gtk,Gio
    bus=Gio.bus_get_sync(Gio.BusType.SESSION)
    bus.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','ReloadConfig',None,None,
                  Gio.DBusCallFlags.NONE,2500)
    target=polished if upgrade else system
    current=owner(bus)
    if current:
        proc=Path('/proc')/str(current)
        if os.path.samefile(proc/'exe',target):return
        eligible=previous_service(proc) if upgrade else os.path.samefile(proc/'exe',polished)
        if (not eligible
                or not idle_daemon(proc) or owner(bus)!=current):
            print('Active file manager preserved. New style available next session.')
            return
        sp.run([str(system),'--quit'],check=True,timeout=4)
        for i in range(30):
            if owner(bus)!=current:break
            time.sleep(.1)
        else:raise RuntimeError('idle file service did not release name')
    env={**os.environ,'XDG_DATA_DIRS':'/opt/m6-accel/zh-share:/usr/local/share:/usr/share'}
    args=[sys.executable,'-IB',str(base/'files.py'),'prime'] if upgrade else [str(system),'--daemon']
    sp.Popen(args,env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
    for i in range(70):
        time.sleep(.1)
        current=owner(bus)
        if current and os.path.samefile(Path('/proc')/str(current)/'exe',target):break
    else:raise RuntimeError('file manager service not ready')
    print('File service ready')
def main(mode):
    check(os.getuid()==1000 and home==Path('/home/m6') and run==Path('/run/user/1000')
          and os.environ['WAYLAND_DISPLAY']=='wayland-0' and (run/'wayland-0').is_socket(),'physical m6 session required')
    for p in (config,restore):validate(p)
    if mode=='plan':
        desktop()
        if config.exists():json.loads(config.read_bytes())
        check(pref(keys[0]) is not None,'no HDMI desktop wallpaper')
        print('Supervised HDMI desktop ready')
    elif mode in ('apply','rollback'):
        upgrade=mode=='apply'
        appearance(upgrade)
        reload_files(upgrade)
        reload_desktop()
    elif mode in ('verify','original'):
        check(os.path.samefile(desktop()/'exe',exe),'active desktop differs from installed one')
        if mode=='verify':
            check(restore.exists() and polished.is_file() and Path(factory).is_file(),'appearance incomplete')
        else:check(not restore.exists(),'previous preferences missing')
        print('Appearance and desktop layer OK')
    else:raise ValueError(mode)

if __name__=='__main__':main(sys.argv[1])
