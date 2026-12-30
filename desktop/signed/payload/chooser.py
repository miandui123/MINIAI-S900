#!/usr/bin/python3
"""Desktop picker for the M6 input methods."""
import sys, threading, subprocess as sp
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, GdkPixbuf

ctl = '/opt/sogou/input'
icon = '/opt/sogou/runtime/usr/share/icons/hicolor/128x128/apps/fcitx-sogoupinyin.png'
GLib.set_prgname('m6-sogou')
GLib.set_application_name('搜狗输入法')

def activate(app):
    active = app.get_active_window()
    if active is None and app.get_windows():
        active = app.get_windows()[0]
    if active is not None:
        active.deiconify()
        active.present()
        return
    win = Gtk.ApplicationWindow(application=app, title="搜狗输入法")
    win.set_icon_from_file(icon)
    win.set_position(Gtk.WindowPosition.CENTER)
    win.set_resizable(False)
    win.set_border_width(22)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    win.add(body)
    header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
    body.pack_start(header,False,False,0)
    header.pack_start(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(icon,56,56,True)),False,False,0)
    heading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6)
    header.pack_start(heading,True,True,0)
    title = Gtk.Label(xalign=0)
    title.set_markup('<b><big>搜狗拼音</big></b>')
    heading.pack_start(title,False,False,0)
    methods = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
    body.pack_start(methods,False,False,0)
    buttons = {}
    checking = False
    def refresh():
        nonlocal checking
        if not win.get_visible() or checking:
            return True
        checking = True
        def worker():
            try:
                now = sp.check_output([ctl,'status'],timeout=2,stderr=sp.DEVNULL).decode().strip()
            except (OSError,sp.SubprocessError,UnicodeError):
                now = ''
            GLib.idle_add(show_status,now)
        threading.Thread(target=worker,daemon=True).start()
        return True
    def show_status(now):
        nonlocal checking
        checking = False
        if not win.get_visible():return False
        for key, button in buttons.items():
            ctx = button.get_style_context()
            if key == now:
                ctx.add_class('suggested-action')
            else:
                ctx.remove_class('suggested-action')
        return False
    def choose(_, command):
        if command == 'settings':
            sp.Popen([ctl, 'settings'],stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
            win.destroy()
            return
        p = sp.Popen([ctl,command])
        methods.set_sensitive(False)
        def check():
            if p.poll() is None:
                return True
            methods.set_sensitive(True)
            refresh()
            return False
        GLib.timeout_add(100,check)
    for key,label,command in [('搜','搜狗拼音','sogou'),('中','系统拼音','pinyin'),('英','英文键盘','english')]:
        button = Gtk.Button(label=label)
        button.set_size_request(122,40)
        button.connect('clicked',choose,command)
        methods.pack_start(button,True,True,0)
        buttons[key] = button
    buttons_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=8)
    body.pack_start(buttons_row,False,False,0)
    settings = Gtk.Button(label='搜狗属性设置…')
    settings.connect('clicked',choose,'settings')
    buttons_row.pack_start(settings,False,False,0)
    close = Gtk.Button(label='关闭')
    close.set_size_request(88,34)
    close.connect('clicked',lambda _:win.destroy())
    buttons_row.pack_end(close,False,False,0)
    win.connect('destroy',lambda *_: GLib.source_remove(timer))
    win.connect('key-press-event',lambda window,ev: window.destroy() if ev.keyval == 65307 else False)
    timer = GLib.timeout_add_seconds(2,refresh)
    win.show_all()
    refresh()
    win.present()

# One primary owner per desktop session, including launches outside the panel.
app = Gtk.Application(application_id='local.m6.InputChooser')
app.connect('activate',activate)
sys.exit(app.run(sys.argv))
