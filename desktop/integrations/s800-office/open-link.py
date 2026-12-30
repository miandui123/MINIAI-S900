#!/usr/bin/python3 -IB
"""Forward an HTTP(S) URL to the native default browser. Session-activated only."""
import os,re,sys
from pathlib import Path
from urllib.parse import urlsplit

NAME='cn.tsingwin.S800.OpenLink'
API='''<node><interface name="cn.tsingwin.S800.OpenLink">
<method name="Open"><arg name="url" type="s" direction="in"/></method>
</interface></node>'''

def scheme_of(url):
    if not 1<=len(url)<=8192 or re.search(r'[\x00-\x20\x7f\\]',url) or not url.isprintable():raise ValueError
    u=urlsplit(url)
    if u.scheme not in ('http','https') or not u.hostname or '@' in u.netloc or u.port==0:raise ValueError
    return u.scheme

def main():
    if os.getuid()!=1000 or os.geteuid()!=1000 or len(sys.argv)!=1:return 2
    home=Path.home()
    run=Path(os.environ.get('XDG_RUNTIME_DIR','/'))
    qa=home.name=='m6-ui-preview' and run==home/'run' and home.parent.parent==Path('/tmp') and re.fullmatch(r's800-qa\.[a-zA-Z0-9]{8}',home.parent.name)
    if not qa and (home!=Path('/home/m6') or run!=Path('/run/user/1000')):return 2
    def read(k):
        p=run/k
        if p.resolve()!=p or p.stat().st_uid!=1000 or p.stat().st_size>1024 or p.stat().st_mode&0o022:raise RuntimeError
        return p.read_text().strip()
    addr=read('bus-address' if qa else 'session-bus').split(',')[0]
    if addr!=os.environ.get('DBUS_SESSION_BUS_ADDRESS','').split(',')[0]:return 2
    display=read('display')
    if not re.fullmatch(r'wayland-\d+',display) or not (run/display).is_socket():return 2
    os.environ.update(WAYLAND_DISPLAY=display,XDG_SESSION_TYPE='wayland',GDK_BACKEND='wayland',LANG='zh_CN.UTF-8',LANGUAGE='zh_CN:zh')
    from gi.repository import Gio,GLib
    loop=GLib.MainLoop()
    bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
    timer=0
    def reset():
        nonlocal timer
        if timer:GLib.source_remove(timer)
        timer=GLib.timeout_add(1050,loop.quit)
    def handle(conn,sender,path,interface,method,params,call):
        try:
            if method!='Open':raise ValueError
            url,=params.unpack()
            browser=Gio.AppInfo.get_default_for_uri_scheme(scheme_of(url))
            if not browser or not browser.supports_uris() or not browser.launch_uris([url],None):raise ValueError
        except (ValueError,GLib.Error,UnicodeError):
            call.return_dbus_error(NAME+'.Rejected','The link could not be opened.')
        else:call.return_value(None)
        reset()
    spec=Gio.DBusNodeInfo.new_for_xml(API)
    reg=bus.register_object('/cn/tsingwin/S800/OpenLink',spec.interfaces[0],handle,None,None)
    owner=Gio.bus_own_name_on_connection(bus,NAME,Gio.BusNameOwnerFlags.DO_NOT_QUEUE,lambda *_:reset(),lambda *_:loop.quit())
    loop.run()
    bus.flush_sync(None)
    Gio.bus_unown_name(owner)
    bus.unregister_object(reg)
    return 0
if __name__=='__main__':raise SystemExit(main())
