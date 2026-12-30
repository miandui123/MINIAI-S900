#!/usr/bin/python3 -IB
"""Session URL handler for sandboxed applications. Never log login URLs."""
from gi.repository import GLib, Gio
from urllib.parse import urlsplit
import os
NAME='cn.tsingwin.Web'
SPEC=Gio.DBusNodeInfo.new_for_xml('<node><interface name="cn.tsingwin.Web"><method name="Open"><arg type="s" direction="in"/></method></interface></node>')
def handle(bus,sender,path,interface,method,args,call):
    try:
        url,=args.unpack()
        if method!='Open' or len(url)>16384 or any(ord(c)<32 or c.isspace() for c in url):raise ValueError()
        u=urlsplit(url)
        if u.scheme not in ('http','https') or not u.hostname or u.username is not None:raise ValueError()
        if not Gio.AppInfo.launch_default_for_uri(url,None):raise ValueError()
        call.return_value(None)
    except Exception:
        call.return_dbus_error(NAME+'.Error','无法打开网页，请检查默认浏览器')
def ready(bus,name):
    bus.register_object('/cn/tsingwin/Web',SPEC.interfaces[0],handle,None,None)
if __name__=='__main__':
    if os.getuid()!=1000:raise SystemExit(1)
    loop=GLib.MainLoop()
    owner=Gio.bus_own_name(Gio.BusType.SESSION,NAME,Gio.BusNameOwnerFlags.NONE,ready,None,lambda *_:loop.quit())
    loop.run()
