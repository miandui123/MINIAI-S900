#!/usr/bin/python3
"""Local IBus adapter for the private Fcitx 4/Sogou input context."""
import os, sys, signal, time
from pathlib import Path
import gi
gi.require_version("IBus", "1.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gio, GObject, IBus, GLibUnix, Gdk

NAME = "m6-sogou"
DEST = "org.fcitx.Fcitx-0"
FACE = "org.fcitx.Fcitx.InputContext"
RUNTIME = Path(os.environ["XDG_RUNTIME_DIR"]) / "m6-sogou"
READY = RUNTIME / "ready"
ICON = "/opt/sogou/runtime/usr/share/icons/hicolor/48x48/apps/fcitx-sogoupinyin.png"
TRACE = os.environ.get("M6_INPUT_DIAGNOSTIC") == "test"
def trace(*msg):
    if TRACE:
        print(*msg, flush=True)

def fc_call(path, iface, method, sig=None, *args):
    params = GLib.Variant(sig, args) if sig else None
    return fc.call_sync(DEST, path, iface, method, params, None,
                        Gio.DBusCallFlags.NO_AUTO_START, 700, None).unpack()

def im(method, *args):
    return fc_call("/inputmethod", "org.fcitx.Fcitx.InputMethod", method, *args)

def finish(*_args):
    loop.quit()
    return False

def default_position():
    # Native Wayland clients only send relative coordinates to the IBus panel.
    # Use a stable lower-centre position if a global cursor isn't available.
    d = Gdk.Display.get_default()
    if d and d.get_n_monitors():
        m = d.get_primary_monitor() or d.get_monitor(0)
        r = m.get_geometry()
        return (max(8, r.x + r.width // 2 - 192), max(8, r.y + r.height - 194), 1, 20)
    return (320, 480, 1, 20)

class SogouEngine(IBus.Engine):
    __gtype_name__ = 'M6SogouEngine'
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current = None
        self.listener = None
        self.focused = self.active = self.private = False
        self.rect = None
        self.forwarded = set()
        trace('init')

    def ic(self, method, *args):
        if self.current is not None:
            try:
                return fc_call(self.current, FACE, method, *args)
            except GLib.Error:
                finish()
        return ()

    def connect_context(self):
        if self.current is not None or self.private:
            return
        try:
            number = im("CreateICv3", "(si)", "m6-desktop", os.getpid())[0]
        except GLib.Error:
            finish()
            return
        self.current = "/inputcontext_" + str(number)
        self.listener = fc.signal_subscribe(DEST, FACE, 'CommitString', self.current, None,
                                    Gio.DBusSignalFlags.NONE, self.receive)
        self.ic("SetCapacity", "(u)", 0)
        self.ic("FocusIn")
        self.ic("EnableIC")
        self.ic("SetCursorRect", "(iiii)", *(self.rect or default_position()))
        trace('context on')

    def disconnect_context(self):
        if self.current is None:
            return
        if self.listener is not None:
            fc.signal_unsubscribe(self.listener)
            self.listener = None
        self.ic("Reset")
        self.ic("FocusOut")
        self.ic("DestroyIC")
        self.forwarded.clear()
        self.current = None
        trace('context off')

    def receive(self, conn, owner, path, iface, name, params):
        if path == self.current and self.focused and self.active and not self.private:
            text, = params.unpack()
            if text:
                self.commit_text(IBus.Text.new_from_string(text))

    def do_enable(self):
        self.active = True
        trace("enable")

    def do_disable(self):
        self.active = False
        self.disconnect_context()
        trace("disable")

    def do_focus_in(self):
        self.focused = True
        trace("focus")

    def do_focus_out(self):
        self.focused = False
        self.disconnect_context()
        self.rect = None
        trace("blur")

    def do_reset(self):
        self.ic("Reset")
        self.forwarded.clear()

    def do_set_content_type(self, purpose, hints):
        self.private = (purpose in (IBus.InputPurpose.PASSWORD, IBus.InputPurpose.PIN)
                        or bool(hints & (IBus.InputHints.PRIVATE | IBus.InputHints.HIDDEN_TEXT)))
        if self.private:
            self.disconnect_context()
        trace("protected" if self.private else "text")

    def do_set_cursor_location(self, x, y, w, h):
        if x == y == w == h == 0:
            return
        rect = (max(0, x), max(0, y), max(w, 1), max(h, 12))
        if self.rect != rect:
            self.rect = rect
            self.ic("SetCursorRect", "(iiii)", *rect)
            trace("rect", *rect)

    def do_process_key_event(self, keyval, keycode, state):
        if not self.focused or not self.active or self.private or state & 0x02000000:
            return False
        release = bool(state & IBus.ModifierType.RELEASE_MASK)
        if release:
            if keyval not in self.forwarded or self.current is None:
                return False
            self.forwarded.discard(keyval)
        else:
            # Never take over desktop shortcuts, modifier taps or lock keys.
            if state & (4 | 8 | 64 | 0x1c000000) or 0xffe1 <= keyval <= 0xffee or keyval == 0xff7f:
                return False
            self.connect_context()
            if self.current is None:
                return False
            self.forwarded.add(keyval)
        result = self.ic("ProcessKeyEvent", "(uuuiu)", keyval,
                         keycode + 8 if keycode else 0, state & 0xff, int(release),
                         int(time.monotonic() * 1000) & 0xffffffff)
        return bool(result and result[0] > 0)

    def do_destroy(self):
        self.disconnect_context()
        IBus.Engine.do_destroy(self)

GObject.type_register(SogouEngine)
IBus.init()
loop = GLib.MainLoop()
bus = IBus.Bus()
if not bus.is_connected():
    sys.exit(2)
bus.connect("disconnected", finish)
fc = Gio.DBusConnection.new_for_address_sync(
    "unix:path=" + str(RUNTIME / "fcitx" / "bus"),
    Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
fc.set_exit_on_close(False)
fc.connect("closed", finish)
if im("GetCurrentIM")[0] != "sogoupinyin":
    sys.exit(3)
factory = IBus.Factory.new(bus.get_connection())
factory.add_engine(NAME, SogouEngine)
component = IBus.Component.new("org.freedesktop.IBus.M6Sogou", "搜狗拼音输入法", "1.0",
                              "GPL-3.0", "M6 Desktop", "https://shurufa.sogou.com/linux", "", "")
component.add_engine(IBus.EngineDesc.new(NAME, "搜狗拼音", "搜狗输入法 Linux ARM64", "zh_CN",
                                         "Proprietary", "Sogou", ICON, "us"))
if not bus.register_component(component):
    sys.exit(4)
for sig in [signal.SIGINT, signal.SIGTERM]:
    GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, finish)
READY.write_text(str(os.getpid()) + "\n")
trace("connected")
try:
    loop.run()
finally:
    READY.unlink(missing_ok=True)
