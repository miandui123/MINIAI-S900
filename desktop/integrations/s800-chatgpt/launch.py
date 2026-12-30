#!/usr/bin/python3 -IB
"""Launch only the official ChatGPT desktop GUI in an isolated ARM64 userspace."""
import os,re,subprocess,sys
from pathlib import Path
from urllib.parse import unquote,urlsplit

BASE=Path(__file__).resolve().parent
IMAGE=BASE/'runtime'
DESK=Path('/home/m6')
RUN=Path('/run/user/1000')
GUI='/usr/lib/chatgpt/ChatGPT'

def raise_existing(display):
    """A second ordinary launch must also restore a minimized Wayland window."""
    def running():
        for p in Path('/proc').glob('[0-9]*'):
            try:
                if (p.stat().st_uid==os.getuid() and
                        (p/'exe').samefile(IMAGE/GUI[1:])):
                    return True
            except OSError:
                continue
        return False
    if not running():
        return False
    import time,gi
    gi.require_version('Gtk','3.0')
    gi.require_version('Libxfce4windowing','0.0')
    from gi.repository import GLib,Gtk,Libxfce4windowing as X
    os.environ.update(WAYLAND_DISPLAY=display,GDK_BACKEND='wayland')
    Gtk.init([])
    screen=X.Screen.get_default()
    def pump(seconds):
        until=time.monotonic()+seconds
        while time.monotonic()<until:
            while GLib.MainContext.default().iteration(False):pass
            time.sleep(.005)
    pump(.07)
    windows=[w for w in screen.get_windows() if not w.is_skip_tasklist()
             and any(i.lower()=='chatgpt' for i in w.get_class_ids() or [])]
    if len(windows)!=1:
        return False
    w=windows[0]
    if w.is_minimized():
        w.set_minimized(False)
    seats=screen.get_seats()
    if not w.is_active():
        w.activate(seats[0] if seats else None,Gtk.get_current_event_time())
    pump(.15)
    return w in screen.get_windows() and w.is_active() and not w.is_minimized()

def require(ok,why):
    if not ok:raise RuntimeError(why)

def private(folder):
    require(folder.resolve()==folder and not folder.is_symlink(),'配置路径不可用')
    folder.mkdir(mode=0o700,exist_ok=True,parents=True)
    require(folder.is_dir() and folder.stat().st_uid==1000 and not folder.stat().st_mode&0o077,
            '应用目录权限不正确')

def launch():
    require(os.getuid()==os.geteuid()==1000,'请从 MINIAI 桌面打开 Codex')
    home=Path.home()
    runtime=Path(os.environ['XDG_RUNTIME_DIR'])
    qa=(BASE.parent==Path('/opt') and re.fullmatch(r'\.s800-chatgpt\.[A-Za-z0-9]{8}',BASE.name)
        and home.parent.parent==Path('/tmp') and re.fullmatch(r's800-qa\.[A-Za-z0-9]{8}',home.parent.name)
        and home.name=='m6-ui-preview' and runtime==home/'run' and os.environ.get('WLR_BACKENDS')=='headless')
    live=(BASE==Path('/opt/s800-chatgpt') and home==DESK and runtime==RUN)
    require(live or qa,'未找到对应的桌面会话')
    require(BASE.stat().st_uid==0 and not BASE.stat().st_mode&0o022,'应用目录权限不正确')
    require((BASE/'release.json').is_file() and (IMAGE/GUI[1:]).is_file(),'应用安装不完整')
    # D-Bus-activated Thunar may start without WAYLAND_DISPLAY. Use the
    # compositor's own records from this user's selected runtime directory.
    require(runtime.resolve()==runtime and runtime.stat().st_uid==1000 and
            not runtime.stat().st_mode&0o077,'未找到安全的桌面会话')
    def record(name):
        p=runtime/name
        require(p.is_file() and not p.is_symlink() and p.stat().st_uid==1000 and
                not p.stat().st_mode&0o022 and p.stat().st_size<1024,'会话信息不可用')
        return p.read_text().strip()
    display=record('display')
    require(re.fullmatch('wayland-[0-9]+',display) and (runtime/display).is_socket()
            and not (runtime/display).is_symlink() and (runtime/display).stat().st_uid==1000,
            '未连接到桌面')
    addr=record('bus-address' if qa else 'session-bus')
    inherited=os.environ.get('DBUS_SESSION_BUS_ADDRESS') or addr
    require(addr.startswith('unix:path=') and inherited.split(',')[0]==addr.split(',')[0],
            '会话已变更，请重新打开应用')
    bus=Path(unquote(addr.split('=',1)[1].split(',')[0]))
    require(bus.is_socket() and bus.stat().st_uid==1000 and bus.resolve()==bus,'无效的会话连接')
    if qa:
        require(subprocess.check_output(['/usr/bin/wlr-randr'],timeout=3,
                env=dict(os.environ,WAYLAND_DISPLAY=display)).startswith(b'HEADLESS-1 '),
                '无效的测试环境')
    tokens=sys.argv[1:]
    require(len(tokens)<=1 and all(len(v)<=8192 and not re.search(r'[\x00-\x1f\x7f]',v)
            and urlsplit(v).scheme.lower() =='codex' for v in tokens),'仅支持应用链接')
    os.umask(0o077)
    if not tokens:
        try:
            if raise_existing(display):
                os._exit(0)
        except Exception:
            # Let the official client handle startup if the compositor is unavailable.
            pass
    data=home/'.local/share/s800-chatgpt'
    profile=data/'home'
    state=runtime/'s800-chatgpt'
    for p in (data,profile,profile/'.config',profile/'.cache',profile/'.local/share',
              profile/'Documents',profile/'Documents/Codex',profile/'Downloads',
              state,state/'run',state/'tmp'):
        private(p)
    projects=home/'文档/Codex'
    require(projects.resolve()==projects and not projects.is_symlink(),'项目路径不可用')
    projects.mkdir(mode=0o700,exist_ok=True,parents=True)
    require(projects.is_dir() and projects.stat().st_uid==1000,'项目路径不可用')
    userdirs=profile/'.config/user-dirs.dirs'
    if not userdirs.exists() and not userdirs.is_symlink():
        with userdirs.open('x') as f:
            f.write('XDG_DOCUMENTS_DIR="$HOME/Documents"\nXDG_DOWNLOAD_DIR="$HOME/Downloads"\n')
    args=['/usr/bin/bwrap','--unshare-pid','--unshare-ipc','--new-session',
          '--ro-bind',IMAGE,'/','--dev','/dev','--proc','/proc','--ro-bind','/sys','/sys',
          '--tmpfs','/dev/shm','--tmpfs','/run','--bind',state/'run',RUN,'--bind',state/'tmp','/tmp',
          '--ro-bind','/etc/resolv.conf','/etc/resolv.conf',
          '--ro-bind','/usr/share/fonts','/usr/share/fonts/m6','--bind',profile,DESK,
          '--bind',projects,DESK/'Documents/Codex',
          '--ro-bind',bus,RUN/'bus','--ro-bind',runtime/display,RUN/display]
    env=dict(USER='m6',LOGNAME='m6',HOME=str(DESK),SHELL='/bin/bash',PATH='/usr/local/bin:/usr/bin:/bin',
             LANG='zh_CN.UTF-8',LANGUAGE='zh_CN:zh',TZ='Asia/Shanghai',XDG_RUNTIME_DIR=str(RUN),
             XDG_CURRENT_DESKTOP='XFCE',XDG_SESSION_TYPE='wayland',WAYLAND_DISPLAY=display,
             DBUS_SESSION_BUS_ADDRESS='unix:path='+str(RUN/'bus'),GDK_BACKEND='wayland',
             BROWSER='/usr/local/bin/xdg-open',ELECTRON_OZONE_PLATFORM_HINT='wayland',
             NO_AT_BRIDGE='1',GTK_IM_MODULE='simple')
    if not qa and (runtime/'ibus-r5s').is_socket():
        args+=['--ro-bind',runtime/'ibus-r5s',RUN/'ibus-r5s']
        env.update(GTK_IM_MODULE='ibus',QT_IM_MODULE='ibus',IBUS_ADDRESS='unix:path='+str(RUN/'ibus-r5s'),
                   XMODIFIERS='@im=ibus')
    if not qa and (runtime/'pulse/native').is_socket():
        args+=['--ro-bind',runtime/'pulse/native',RUN/'pulse/native']
        env['PULSE_SERVER']='unix:'+str(RUN/'pulse/native')
    args+=['--chdir',DESK,'--',GUI,'--ozone-platform=wayland','--enable-wayland-ime','--lang=zh-CN',
           '--disable-gpu',*tokens]
    if live:
        # Keep account diagnostics and URL parameters out of the panel's shared log.
        with open(os.devnull,'r+b') as null:
            for fd in (0,1,2):os.dup2(null.fileno(),fd)
    os.execve(args[0],list(map(str,args)),env)

if __name__=='__main__':
    try:launch()
    except Exception as err:
        reason=str(err) if isinstance(err,RuntimeError) else '请检查当前桌面会话和应用文件'
        print('Codex:',reason,file=sys.stderr)
        if os.getuid()==1000:
            try:subprocess.run(['/usr/bin/notify-send','Codex 无法启动',reason],timeout=3)
            except Exception:pass
        sys.exit(1)
