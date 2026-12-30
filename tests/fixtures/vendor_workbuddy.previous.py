#!/usr/bin/python3
"""Run Tencent WorkBuddy in its own ARM64 Debian userspace on the M6 desktop."""
import os, sys, re, stat
from pathlib import Path
from urllib.parse import urlsplit, unquote

OPEN_HELPER=r"""#!/opt/WorkBuddy/resources/runtime/python/bin/python3 -I
'''Forward only shared desktop files to the user's file manager.'''
import os,sys
from pathlib import Path
from urllib.parse import urlsplit,unquote

def forward(service,method,*values):
    args=['dbus-send','--session','--type=method_call','--print-reply','--reply-timeout=30000',
          '--dest='+service,'/'+service.replace('.','/'),service+'.'+method,*values]
    os.execv('/usr/bin/dbus-send',args)

if len(sys.argv)!=2:raise SystemExit(1)
raw=sys.argv[1]
xfce='org.xfce.FileManager'
files='org.freedesktop.FileManager1'
if raw.startswith(('https://','http://')):
    forward('cn.tsingwin.Web','Open','string:'+raw)
if raw.startswith('file:'):
    u=urlsplit(raw)
    if u.netloc not in ('','localhost') or u.query or u.fragment:raise SystemExit(1)
    raw=unquote(u.path,errors='strict')
p=Path(raw)
home=Path('/home/m6')
if not p.is_relative_to(home) or '..' in p.parts or p==home:raise SystemExit(1)
root=home/p.relative_to(home).parts[0]
if root.name not in ('WorkBuddy','桌面','文档','下载','图片','视频','音乐','公共','模板'):raise SystemExit(1)
if root.is_symlink() or not p.resolve(strict=True).is_relative_to(root):raise SystemExit(1)
uri=p.as_uri()
if p.is_dir():
    forward(files,'ShowFolders','array:string:'+uri,'string:')
if not p.is_file():raise SystemExit(1)
if p.suffix.lower() in ('.docx','.doc','.xlsx','.xls','.pptx','.ppt','.odt','.pdf','.txt','.html') and not os.access(p,os.X_OK):
    forward(xfce,'Launch','string:'+uri,'string:','string:')
forward(files,'ShowItems','array:string:'+uri,'string:')
"""

def connect_outputs(home,profile):
    # Electron sends file:///home/m6/WorkBuddy/... to Thunar over the session bus.
    # Only expose the output tree. Keep existing directories, files and links intact.
    outputs=profile/'WorkBuddy'
    public=home/'WorkBuddy'
    outputs.mkdir(mode=0o700,exist_ok=True)
    if outputs.resolve()!=outputs or outputs.stat().st_uid!=os.getuid():
        raise SystemExit('WorkBuddy 输出目录不可用。')
    try:
        public.symlink_to(outputs.relative_to(home),target_is_directory=True)
    except FileExistsError:
        if not public.is_symlink() or public.readlink()!=outputs.relative_to(home):
            print('主目录里已有同名项目，保留原项目。',file=sys.stderr)

def restore_window(profile, wayland):
    """Reopening the desktop icon should not launch another Electron process."""
    import time
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if (proc.stat().st_uid != os.getuid() or
                    (proc/'comm').read_text().strip() != 'workbuddy'):
                continue
            parent = Path('/proc')/(proc/'stat').read_text().split()[3]
            if ((parent/'comm').read_text().strip() == 'bwrap' and
                    (proc/'root/home/m6').samefile(profile)):
                break
        except (OSError, IndexError):
            continue
    else:
        return False
    # The tray-only and multi-window cases retain the vendor launch path.
    # The store can start us with GDK_BACKEND=x11. The Wayland-only
    # window list must be selected before importing Gtk in this launcher.
    os.environ.update(GDK_BACKEND='wayland', WAYLAND_DISPLAY=wayland)
    try:
        import gi
        gi.require_version('Gtk', '3.0')
        gi.require_version('Libxfce4windowing', '0.0')
        from gi.repository import Libxfce4windowing as X, GLib, Gtk, Gdk
    except (ImportError, ValueError):
        return False
    try:
        Gdk.set_allowed_backends('wayland')
        if not Gtk.init_check([])[0]:
            return False
        if Gdk.Display.get_default().get_name() != wayland:
            return False
        screen = X.Screen.get_default()
        end = time.monotonic() + .13
        while time.monotonic() < end:
            while GLib.MainContext.default().iteration(False):
                pass
            candidates = [w for w in screen.get_windows()
                          if 'WorkBuddy' in (w.get_class_ids() or [])]
            if len(candidates) == 1:
                window = candidates[0]
                if window.is_minimized():
                    window.set_minimized(False)
                seats = screen.get_seats()
                window.activate(seats[0] if seats else None, Gtk.get_current_event_time())
                Gdk.Display.get_default().flush()
                return True
            time.sleep(.01)
    except (GLib.Error, AttributeError, TypeError):
        pass
    return False


def main(payload):
    import runpy
    user_home,user_run,*unused=runpy.run_path('/opt/s800-office/launch.py')['desktop']()
    if os.getuid() != 1000 or os.geteuid()!=1000:
        raise SystemExit("请从 M6 图形桌面启动 WorkBuddy。")
    home=Path('/home/m6')
    base=Path('/opt/workbuddy/runtime')
    run=Path('/run/user/1000')
    profile=user_home/'.local/share/workbuddy-desktop/home'
    state=user_run/'workbuddy-desktop'
    fresh=not profile.exists()
    os.umask(0o077)
    for d in (profile,profile/'.config',profile/'.cache',state,state/'tmp',state/'run'):
        d.mkdir(mode=0o700,parents=True,exist_ok=True)
        if d.is_symlink() or d.stat().st_uid!=os.getuid():
            raise SystemExit("WorkBuddy 的用户配置目录不可用。")
    connect_outputs(user_home,profile)
    if fresh:
        for f in ('user-dirs.dirs','user-dirs.locale'):
            origin=user_home/'.config'/f
            if origin.is_file(): (profile/'.config'/f).write_bytes(origin.read_bytes())
    wayland=os.environ.get('WAYLAND_DISPLAY','wayland-0')
    if not re.fullmatch(r'wayland-\d+',wayland) or not (user_run/wayland).is_socket():
        raise SystemExit("当前没有可用的 Wayland 桌面。")
    bus=os.getenv('DBUS_SESSION_BUS_ADDRESS','')
    if not bus.startswith('unix:path='):
        raise SystemExit("无法连接桌面会话。")
    bus=Path(unquote(bus.split('=',1)[1].split(',')[0]))
    if not bus.is_socket() or bus.stat().st_uid!=os.getuid():raise SystemExit("桌面会话不可用。")
    if restore_window(profile, wayland):
        return
    args=['/usr/bin/bwrap','--unshare-pid','--unshare-ipc','--new-session',
          ]
    # Let the nested minijail bind its own mount root. All system trees remain read-only.
    for name in ('usr','etc','var','home','boot','media','mnt','srv','root','opt'):
        args+=['--ro-bind',payload.parent if name=='opt' else base/name,'/'+name]
    for name in ('bin','lib','sbin'):
        args+=['--symlink','usr/'+name,'/'+name]
    args+=['--perms','0700','--tmpfs','/var/tmp','--chmod','0555','/']
    args+=['--overlay-src',base/'usr/bin','--tmp-overlay','/usr/bin']
    for tool in ('node','python3','python'):
        family='node' if tool=='node' else 'python'
        args+=['--symlink','/opt/WorkBuddy/resources/runtime/'+family+'/bin/'+tool,'/usr/bin/'+tool]
    args+=['--remount-ro','/usr/bin']
    fd=os.memfd_create('workbuddy-open',0)
    os.write(fd,OPEN_HELPER.encode())
    os.lseek(fd,0,os.SEEK_SET)
    os.set_inheritable(fd,True)
    args+=['--perms','0555','--ro-bind-data',fd,'/usr/local/bin/xdg-open']
    args+=['--dev','/dev','--proc','/proc','--ro-bind','/sys','/sys',
          '--tmpfs','/run','--bind',state/'tmp','/tmp','--bind',state/'run',run,
          '--ro-bind','/etc/resolv.conf','/etc/resolv.conf',
          '--ro-bind','/usr/share/fonts','/usr/share/fonts/m6',
          '--ro-bind',bus,run/'bus','--ro-bind',user_run/wayland,run/wayland,
          '--ro-bind-try','/run/dbus/system_bus_socket','/run/dbus/system_bus_socket',
          '--bind',profile,home]
    for item in ('桌面','文档','下载','图片','视频','音乐','公共','模板'):
        source=user_home/item
        if source.is_dir() and not source.is_symlink():
            (profile/item).mkdir(exist_ok=True)
            if not (profile/item).is_symlink(): args+=['--bind',source,home/item]
    for node in ('ibus-r5s','pulse/native','pipewire-0'):
        if (user_run/node).is_socket():args+=['--ro-bind',user_run/node,run/node]
    env=dict(HOME=str(home),USER='m6',LOGNAME='m6',SHELL='/bin/bash',LANG='zh_CN.UTF-8',
             LANGUAGE='zh_CN:zh',TZ='Asia/Shanghai',XDG_RUNTIME_DIR=str(run),
             PATH='/usr/local/bin:/usr/bin:/bin:/opt/WorkBuddy/resources/runtime/node/bin:/opt/WorkBuddy/resources/runtime/python/bin',
             XDG_SESSION_TYPE='wayland',XDG_CURRENT_DESKTOP='XFCE',
             XDG_DATA_DIRS='/usr/local/share:/usr/share',GDK_BACKEND='wayland',
             DBUS_SESSION_BUS_ADDRESS='unix:path='+str(run/'bus'),WAYLAND_DISPLAY=wayland,
             PULSE_SERVER='unix:'+str(run/'pulse/native'),GTK_IM_MODULE='ibus',QT_IM_MODULE='ibus',
             IBUS_ADDRESS='unix:path='+str(run/'ibus-r5s'),XMODIFIERS='@im=ibus',
             BROWSER='/usr/local/bin/xdg-open',ELECTRON_OZONE_PLATFORM_HINT='wayland')
    accel=Path('/opt/m6-accel')
    nodes=('/dev/mali0','/dev/dri/renderD128','/dev/dma_heap/system-uncached')
    gpu=((accel/'active').is_file() and user_home==home and not (accel/'workbuddy-cpu').exists() and
         not (Path.home()/'.config/m6-graphics/workbuddy-cpu').exists() and
         (accel/'driver/g24/libmali.so.1').is_file() and (accel/'web/egl/libEGL.so.1').is_file() and
         all(os.access(p,os.R_OK|os.W_OK) for p in nodes) and
         {p.name for p in payload.parent.iterdir()}=={'WorkBuddy'})
    if gpu:
        args+=['--tmpfs','/opt','--ro-bind',payload,'/opt/WorkBuddy',
               '--ro-bind',accel/'driver/g24','/opt/mali','--ro-bind',accel/'web/egl','/opt/egl']
        for node in nodes:args+=['--dev-bind',node,node]
        env['LD_LIBRARY_PATH']='/opt/egl:/opt/mali'
    args+=['--chdir',home,'--']
    graphics=['--use-gl=angle','--use-angle=gles'] if gpu else ['--disable-gpu','--force-prefers-reduced-motion']
    args+=['/opt/WorkBuddy/workbuddy','--ozone-platform=wayland','--enable-wayland-ime','--lang=zh-CN',*graphics]
    os.execve(args[0],[str(arg) for arg in args],env)
