#!/usr/bin/python3
"""Desktop picker for the M6 input methods."""
import os, subprocess as sp
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib, GdkPixbuf
from pathlib import Path
ctl = '/opt/sogou/input'
icon = '/opt/sogou/runtime/usr/share/icons/hicolor/128x128/apps/fcitx-sogoupinyin.png'
win = Gtk.Window(title="搜狗输入法")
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
status = Gtk.Label(xalign=0)
heading.pack_start(status,False,False,0)
methods = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
body.pack_start(methods,False,False,0)
buttons = {}
def refresh():
    if not win.get_visible():
        return False
    try:
        now = sp.check_output([ctl,'status'],timeout=2).decode().strip()
    except (OSError,sp.SubprocessError):
        now = ''
    method = {'搜':'搜狗拼音','中':'系统拼音','英':'英文键盘'}.get(now,'正在准备')
    status.set_text('当前使用'+method+'   ·   Ctrl + 空格切换中英文')
    for key, button in buttons.items():
        ctx = button.get_style_context()
        if key == now:
            ctx.add_class('suggested-action')
        else:
            ctx.remove_class('suggested-action')
    return True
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
note = Gtk.Label(xalign=0)
note.set_text("两种拼音可选，系统会记住你选的中文输入法。\n搜狗在本机离线运行，词库保存在这台设备上。")
note.set_line_wrap(True)
body.pack_start(note,False,False,0)
body.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL),False,False,0)
buttons_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=8)
body.pack_start(buttons_row,False,False,0)
settings = Gtk.Button(label='搜狗属性设置…')
settings.connect('clicked',choose,'settings')
buttons_row.pack_start(settings,False,False,0)
close = Gtk.Button(label='关闭')
close.set_size_request(88,34)
close.connect('clicked',lambda _:win.destroy())
buttons_row.pack_end(close,False,False,0)
win.connect('destroy',Gtk.main_quit)
win.connect('key-press-event',lambda window,ev: window.destroy() if ev.keyval == 65307 else False)
win.show_all()
refresh()
GLib.timeout_add_seconds(2,refresh)
Gtk.main()
