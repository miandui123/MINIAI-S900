"""Off the cold start path. Bring a running app to the foreground via its own session."""
import os,re,time
from pathlib import Path
import subprocess

def restore(app,parent,wayland):
    os.environ.update(WAYLAND_DISPLAY=wayland,GDK_BACKEND='wayland')
    # The fast path handles exactly one verified class. A hidden tray-only
    # window or multiple windows still need the session-aware fallback.
    display=os.environ.get('DISPLAY') or ':0'
    try:
        helper=Path(__file__).resolve().with_name('restore-x11')
        if helper.is_file() and subprocess.run(
            [helper,app],env=dict(os.environ,DISPLAY=display),timeout=.4,
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL
        ).returncode==0:
            return
    except (OSError,subprocess.TimeoutExpired):
        pass
    import gi
    gi.require_version('Gtk','3.0')
    gi.require_version('Libxfce4windowing','0.0')
    from gi.repository import Libxfce4windowing as X,GLib,Gio,Gtk
    def wait(t):
        deadline=time.monotonic()+t
        while time.monotonic()<deadline:
            while GLib.MainContext.default().iteration(False):pass
            time.sleep(.007)
    Gtk.init([])
    screen=X.Screen.get_default()
    wait(.09)
    def find():
        for w in screen.get_windows():
            if any((v or '').lower()==app for v in w.get_class_ids() or []):
                return w
    def focus(w):
        if not w.is_active():
            if w.is_minimized():w.set_minimized(False)
            seats=screen.get_seats()
            w.activate(seats[0] if seats else None,Gtk.get_current_event_time())
            wait(.09)
    w=find()
    if w:focus(w);return
    bus=Gio.bus_get_sync(Gio.BusType.SESSION)
    def invoke(dest,path,iface,method,fmt,argv):
        return bus.call_sync(dest,path,iface,method,GLib.Variant(fmt,argv),None,Gio.DBusCallFlags.NO_AUTO_START,700,None).unpack()
    watcher='org.kde.StatusNotifierWatcher'
    try:items=invoke(watcher,'/StatusNotifierWatcher','org.freedesktop.DBus.Properties','Get','(ss)',(watcher,'RegisteredStatusNotifierItems'))[0]
    except GLib.Error:items=()
    for item in items:
        name,sep,path=item.partition('/')
        try:
            pid=invoke('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','GetConnectionUnixProcessID','(s)',(name,))[0]
            for _ in range(12):
                if pid in (1,0):break
                if pid==parent:
                    # The Ayatana item exposes its open command in the menu only.
                    # Resolve its dynamic id each time and never invoke a different action.
                    if app=='baidunetdisk':
                        obj='/'+path if sep else '/StatusNotifierItem'
                        iface='com.canonical.dbusmenu'
                        menu=invoke(name,obj,'org.freedesktop.DBus.Properties','Get','(ss)',('org.kde.StatusNotifierItem','Menu'))[0]
                        if menu and menu!='/' and GLib.Variant.is_object_path(menu):
                            tree=invoke(name,menu,iface,'GetLayout','(iias)',(0,1,['label','enabled','visible']))[1]
                            choices=[i for i,node,_ in tree[2][:24] if node.get('label')=='打开百度网盘'
                                     and node.get('enabled',True) and node.get('visible',True)]
                            if len(choices)==1:
                                invoke(name,menu,iface,'Event','(isvu)',(choices[0],'clicked',GLib.Variant('i',0),0))
                                wait(.19)
                                if w:=find():focus(w)
                                return
                    # DingTalk requires a double-click when its last window has been hidden.
                    for click in range(2 if app=='com.alibabainc.dingtalk' else 1):
                        if click:wait(.072)
                        invoke(name,'/'+path if sep else '/StatusNotifierItem','org.kde.StatusNotifierItem','Activate','(ii)',(0,0))
                    wait(.23)
                    if w:=find():focus(w)
                    return
                pid=int(Path('/proc',str(pid),'status').read_text().split('PPid:',1)[1].split()[0])
        except (OSError,ValueError,IndexError,GLib.Error):pass
