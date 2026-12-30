#!/usr/bin/python3 -IB
"""A local, credential-free Windows path entry. GVfs handles authentication."""
import sys,ipaddress,re,subprocess
from urllib.parse import quote,unquote,urlsplit

def validate(value):
    v=value.strip().replace('\\','/')
    if not v or len(v)>2800 or re.search(r'[\x00-\x1f\x7f]',v):raise ValueError
    uri=v.lower().startswith('smb://')
    if not uri:
        if '://' in v:raise ValueError
        v='smb://'+v.lstrip('/')
    u=urlsplit(v)
    if u.username is not None or u.password is not None or u.query or u.fragment or not u.hostname:raise ValueError
    name=u.hostname
    try:
        ip=ipaddress.ip_address(name)
        host=f'[{ip}]' if ip.version==6 else str(ip)
    except ValueError:
        if not re.fullmatch(r'[\w.-]{1,253}',name) or name.startswith(('.','-')) or '..' in name:raise ValueError
        host=name.encode('idna').decode('ascii')
    if u.port not in (None,445):raise ValueError
    parts=[unquote(p) if uri else p for p in u.path.split('/') if p]
    if any(p in ('.','..') or re.search(r'[/\\\x00-\x1f\x7f]',p) for p in parts):raise ValueError
    return 'smb://'+host+'/'+'/'.join(quote(p,safe='-_.$') for p in parts)

def main():
    import gi,os
    if os.environ.get('DISPLAY') and os.environ.get('GTK_IM_MODULE')=='ibus':
        os.environ['GDK_BACKEND']='x11,wayland'
    gi.require_version('Gtk','3.0')
    from gi.repository import Gio,GLib,Gtk,Gdk
    GLib.set_prgname('s800-share')
    GLib.set_application_name('连接网络文件夹')
    app=Gtk.Application(application_id='cn.tsingwin.NetworkFolder',flags=Gio.ApplicationFlags.FLAGS_NONE)
    def show(app):
        existing=app.get_windows()
        if existing:
            existing[0].deiconify()
            existing[0].present()
            return
        win=Gtk.ApplicationWindow(application=app,title='连接网络文件夹')
        win.set_default_size(532,-1)
        win.set_icon_name('folder-remote')
        win.set_position(Gtk.WindowPosition.CENTER)
        win.set_resizable(False)
        outer=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=15,margin=25)
        win.add(outer)
        css=Gtk.CssProvider()
        css.load_from_data(b'window{background:#fbfbfe;color:#162638;}label{font-size:14px;}#caption{font-size:21px;font-weight:600;}#hint{color:#5c6878;font-size:13px;}#warning{color:#a34312;font-size:13px;}entry{min-height:38px;border-radius:7px;padding:0 11px;}button{min-height:29px;padding:2px 16px;border-radius:6px;}button.suggested-action{background:#1265c0;border-color:#1265c0;color:white;}')
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        def label(text,name):
            w=Gtk.Label(label=text,xalign=0);w.set_name(name);return w
        outer.add(label('连接 Windows 或 NAS 共享','caption'))
        outer.add(label('输入共享文件夹的地址，系统会在需要时提示你登录。','hint'))
        entry=Gtk.Entry()
        entry.set_placeholder_text(r'\\电脑名\共享文件夹')
        entry.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY,'folder-remote-symbolic')
        entry.set_activates_default(True)
        outer.add(entry)
        hint=label('也支持 smb://电脑名/共享文件夹','hint')
        outer.add(hint)
        buttons=Gtk.Box(spacing=10)
        outer.pack_end(buttons,False,False,0)
        connect=Gtk.Button(label='连接')
        connect.set_can_default(True)
        connect.get_style_context().add_class('suggested-action')
        buttons.pack_end(connect,False,False,0)
        no=Gtk.Button(label='取消');buttons.pack_end(no,False,False,0)
        def send(*_):
            try:url=validate(entry.get_text())
            except (ValueError,UnicodeError):
                hint.set_name('warning')
                hint.set_text('请检查电脑名和路径，地址中不要填写账号或密码。')
                entry.grab_focus();return
            subprocess.Popen(['/usr/bin/thunar','--window',url],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
            win.close()
        connect.connect('clicked',send)
        no.connect('clicked',lambda *_:win.close())
        win.connect('key-press-event',lambda w,e: (win.close() or True) if e.keyval==Gdk.KEY_Escape else False)
        if len(sys.argv)==2:entry.set_text(sys.argv[1][:2800])
        win.set_default(connect);win.show_all();entry.grab_focus()
    app.connect('activate',show)
    app.run([sys.argv[0]])
if __name__=='__main__':main()
