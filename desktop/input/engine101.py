#!/usr/bin/python3
"""Local IBus adapter for the private Fcitx 4/Sogou input context."""
import os, sys, signal, time, threading
from pathlib import Path
# Only this adapter needs X11 geometry. Other clients keep their own backend.
if os.environ.get("DISPLAY"):
    os.environ["GDK_BACKEND"] = "x11,wayland"
import gi
gi.require_version("IBus", "1.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib, Gio, GObject, IBus, GLibUnix, Gdk

NAME = "m6-sogou"
entry84_rect = None
entry84_engine = None
desktop_bus84 = None

# Labwc only calls this for a bare Shift release. Keep the selected IBus
# engine and the language mode independent, including across focus changes.
latin95 = False
mode_name95 = 'local.miniai.SogouMode'
mode_path95 = '/local/miniai/SogouMode'
mode_xml95 = Gio.DBusNodeInfo.new_for_xml("""
<node><interface name="local.miniai.SogouMode">
  <method name="Toggle"><arg type="s" direction="out"/></method>
  <method name="Mode"><arg type="s" direction="out"/></method>
</interface></node>""")
def mode_call95(conn, sender, path, interface, method, params, invocation):
    global latin95
    try:
        selected = bus.get_global_engine()
        if not selected or selected.get_name() != NAME:
            result = 'other'
        else:
            if method == 'Toggle':
                adapter = entry84_engine
                if adapter:
                    adapter.do_reset()
                    adapter.number87 = False
                    adapter.lock_reset = False
                    adapter.disconnect_context()
                latin95 = not latin95
                if adapter and not latin95:
                    adapter.warm()
            result = 'en' if latin95 else 'zh'
        invocation.return_value(GLib.Variant('(s)', (result,)))
    except GLib.Error as exc:
        invocation.return_gerror(exc)

def entry84_location(conn, sender, obj, iface, signal_name, parameters):
    global entry84_rect
    if parameters.get_type_string() != '(iiii)':return
    x,y,w,h=parameters.unpack()
    if (x,y,w,h)==(0,0,0,0):
        entry84_rect = None
        return
    if not (0 <= x < 65536 and 0 <= y < 65536 and w==1 and 8 <= h <= 512):return
    entry84_rect = (x,y,w,h)
    engine = entry84_engine
    if engine and engine.focused and engine.active and not engine.private:
        engine.do_set_cursor_location(*entry84_rect)

def clear_entry84(*args):
    global entry84_rect
    entry84_rect = None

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
                        Gio.DBusCallFlags.NO_AUTO_START, (12000 if method in ('CreateICv3','FocusIn','EnableIC','SetCapacity','GetCurrentIM') else 6000 if method=='ProcessKeyEvent' else 2500), None).unpack()

def im(method, *args):
    return fc_call("/inputmethod", "org.fcitx.Fcitx.InputMethod", method, *args)

def finish(*_args):
    loop.quit()
    return False

def active_origin():
    # GTK and WebKit can cache an absolute cursor until the *next* commit.
    # Track the Xwayland surface that supplied the rectangle, never its title
    # or contents. A native Wayland window has no X11 anchor.
    d = Gdk.Display.get_default()
    if not d or not hasattr(d, "get_xdisplay"):
        return None
    try:
        w = d.get_default_screen().get_active_window()
        if w and not w.is_destroyed():
            d.error_trap_push()
            try:
                ok, x, y = w.get_origin()
                _, _, width, height = w.get_geometry()
            finally:
                error=d.error_trap_pop()
            # labwc focuses an offscreen 1x1 window while Wayland owns input.
            if ok and not error and width > 1 and height > 1:
                return (w.get_xid(), x, y, width, height)
    except (GLib.Error, AttributeError, TypeError, RuntimeError):
        pass
    return None

# Only the isolated Sogou candidate (override-redirect popup) lacks repaint
# on drag. Xwayland can move it without injecting keys or touching a document.
# Keep this optional. Ordinary IBus text conversion has no X11 dependency.
class XGeometry:
    def __init__(self, display):
        import ctypes as C
        self.c = C
        self.display = display
        lib = C.CDLL('libgdk-3.so.0')
        lib.gdk_display_get_default.restype = C.c_void_p
        lib.gdk_x11_display_get_xdisplay.argtypes = (C.c_void_p,)
        lib.gdk_x11_display_get_xdisplay.restype = C.c_void_p
        self.d = C.c_void_p(lib.gdk_x11_display_get_xdisplay(lib.gdk_display_get_default()))
        if not self.d.value:raise ValueError('no X display')
        self.root = display.get_default_screen().get_root_window().get_xid()
        self.x = C.CDLL('libX11.so.6')
        P,U,L,I = C.c_void_p,C.c_uint,C.c_ulong,C.c_int
        for name, args in (
            ('XFree',(P,)),('XGetClassHint',(P,L,P)),('XFetchName',(P,L,P)),
            ('XQueryTree',(P,L,P,P,P,P)),('XGetWindowAttributes',(P,L,P)),
            ('XMoveWindow',(P,L,I,I)),
            ('XUnmapWindow',(P,L)), ('XMapRaised',(P,L)),
            ('XInternAtom',(P,C.c_char_p,I)),
            ('XGetWindowProperty',(P,L,L,C.c_long,C.c_long,I,L,P,P,P,P,P)),
        ):
            getattr(self.x,name).argtypes = args
        self.x.XInternAtom.restype = L
        class Attr(C.Structure):
            _fields_ = [(name,kind) for kind,names in (
                (I,'x y width height border depth'),(P,'visual'),(L,'root'),
                (I,'kind bit_gravity win_gravity backing_store'),(L,'planes pixel'),
                (I,'save_under'),(L,'colormap'),(I,'map_installed map_state'),
                (C.c_long,'all_events events dont_propagate'),(I,'override'),(P,'screen')
            ) for name in names.split()]
        self.Attr=Attr

    def identity(self,w):
        c=self.c
        fields=(c.c_void_p*2)()
        if not self.x.XGetClassHint(self.d,w,c.byref(fields)):return ()
        try:return tuple(c.string_at(p) if p else b'' for p in fields)
        finally:
            for p in fields:
                if p:self.x.XFree(p)

    def paws(self,w):
        self.display.error_trap_push()
        try:return self.identity(w)==(b'miniai-s800-tsingpaws', b'Tsingpaws_desktop.py')
        finally:self.display.error_trap_pop_ignored()

    def mousepad(self, w):
        self.display.error_trap_push()
        try:
            return self.identity(w) == (b'org.xfce.mousepad', b'Org.xfce.mousepad')
        finally:
            self.display.error_trap_pop_ignored()

    def candidate(self):
        c=self.c
        count=c.c_uint()
        tree=c.POINTER(c.c_ulong)()
        root,parent=c.c_ulong(),c.c_ulong()
        if not self.x.XQueryTree(self.d,self.root,c.byref(root),c.byref(parent),c.byref(tree),c.byref(count)):return
        try:
            for i in reversed(range(count.value)):
                w=tree[i]
                a=self.Attr()
                if not self.x.XGetWindowAttributes(self.d,w,c.byref(a)):continue
                # Exclude the status bar and on-screen keyboard.
                if not (a.override and a.map_state==2 and 44<=a.height<=105 and 120<=a.width<=1280):continue
                if self.identity(w)!=(b'sogoupinyin-service',)*2:continue
                title=c.c_void_p()
                if self.x.XFetchName(self.d,w,c.byref(title)) and title.value:
                    try:
                        if c.string_at(title)==b'SogouKeyboardUIWnd':return w,a
                    finally:self.x.XFree(title)
        finally:
            if tree:self.x.XFree(tree)

    def window_ids(self, atom):
        # A bounded, typed EWMH read. None means unknown. Never infer
        # absence from a failed read, wrong atom type or truncated list.
        c = self.c
        key = self.x.XInternAtom(self.d, atom, 1)
        if not key:
            return None
        kind, fmt = c.c_ulong(), c.c_int()
        count, left, value = c.c_ulong(), c.c_ulong(), c.c_void_p()
        try:
            status = self.x.XGetWindowProperty(
                self.d, self.root, key, 0, 4096, 0, 33,
                c.byref(kind), c.byref(fmt), c.byref(count), c.byref(left), c.byref(value))
            if (status or kind.value != 33 or fmt.value != 32 or left.value
                    or not value.value or not 0 < count.value <= 4096):
                return None
            return c.cast(value, c.POINTER(c.c_ulong))[:count.value]
        finally:
            if value.value:
                self.x.XFree(value)

    def wlroots(self):
        # Unlike some other WMs, wlroots lists mapped override-redirect
        # windows too. A missing entry on other WMs has no such meaning.
        check = self.window_ids(b'_NET_SUPPORTING_WM_CHECK')
        if not check or len(check) != 1:
            return False
        c = self.c
        key = self.x.XInternAtom(self.d, b'_NET_WM_NAME', 1)
        utf = self.x.XInternAtom(self.d, b'UTF8_STRING', 1)
        if not key or not utf:
            return False
        kind, fmt = c.c_ulong(), c.c_int()
        count, left, value = c.c_ulong(), c.c_ulong(), c.c_void_p()
        try:
            status = self.x.XGetWindowProperty(
                self.d, check[0], key, 0, 16, 0, utf,
                c.byref(kind), c.byref(fmt), c.byref(count), c.byref(left), c.byref(value))
            return (not status and kind.value == utf and fmt.value == 8
                    and not left.value and value.value and count.value == 10
                    and c.string_at(value, 10) == b'wlroots wm')
        finally:
            if value.value:
                self.x.XFree(value)

    def sync_geometry(self, phase, expected):
        # wlroots may have a pending client-list update when the X11 map
        # notification arrives. Never decide visibility from the initial list.
        # Permit only the current Sogou candidate on the supported compositor.
        self.display.error_trap_push()
        try:
            hit = self.candidate()
            if not hit:
                return ('later', None) if phase == 'begin' else ('stop', None)
            window, a = hit
            if a.height != 61 or a.width < 200 or not self.wlroots():
                return 'stop', None
            stamp = (window, a.x, a.y, a.width, a.height)
            if expected and stamp != expected:
                return 'stop', None
            if phase not in ('begin', 'settle'):
                clients = self.window_ids(b'_NET_CLIENT_LIST')
                if not clients or window in clients:
                    return 'stop', None
                hit = self.candidate()
                if not hit or hit[0] != window:
                    return 'stop', None
                b = hit[1]
                if (b.x,b.y,b.width,b.height) != stamp[1:]:
                    return 'stop', None
            if phase in ('confirm', 'final'):
                # Never remap on a single absent entry. Flush the detach
                # before re-associating to avoid merging the surface events.
                self.x.XUnmapWindow(self.d, window)
                self.display.sync()
                self.x.XMapRaised(self.d, window)
                self.display.flush()
                return ('settle', stamp) if phase == 'confirm' else ('stop', None)
            # A same-position move can be elided. Batch both coordinates in
            # one X request stream so the final position is unchanged. This
            # also gives the compositor an opportunity to flush its list.
            self.x.XMoveWindow(self.d, window, a.x + 1, a.y)
            self.x.XMoveWindow(self.d, window, a.x, a.y)
            self.display.flush()
            return {'begin':'check', 'check':'confirm', 'settle':'verify', 'verify':'final'}[phase], stamp
        finally:
            self.display.error_trap_pop_ignored()

    def repaint(self,rect):
        self.display.error_trap_push()
        try:
            answer=self.candidate()
            if not answer:return
            w,a=answer
            x,y,_,h=rect
            monitor=self.display.get_monitor_at_point(x,y)
            if not monitor:return
            r=monitor.get_workarea()
            left=max(r.x,min(x+5,r.x+r.width-a.width))
            top=y+h+5
            if top+a.height>r.y+r.height:top=max(r.y,y-a.height-5)
            if (a.x,a.y)!=(left,top):
                self.x.XMoveWindow(self.d,w,left,top)
                self.display.flush()
        finally:self.display.error_trap_pop_ignored()

def xgeometry():
    try:
        d=Gdk.Display.get_default()
        return XGeometry(d) if d and hasattr(d,'get_xdisplay') else None
    except (ValueError,OSError,AttributeError,ImportError,GLib.Error):return None



# WebKit caches the last IM cursor after a resize, including when maximizing.
# Ask only the TsingPaws web view for the focused entry's screen rectangle.
# Never call GetText or listen to text, clipboard, or keystroke events.
def paws_caret(session):
    def query(bus,dest,path,iface,method,signature=None,*args):
        params=GLib.Variant(signature,args) if signature else None
        return bus.call_sync(dest,path,iface,method,params,None,
                             Gio.DBusCallFlags.NO_AUTO_START,380,None).unpack()
    def pid(bus,owner):
        return query(bus,'org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus',
                     'GetConnectionUnixProcessID','(s)',owner)[0]
    expected=pid(session,'cn.tsingwin.TsingPaws')
    addr=query(session,'org.a11y.Bus','/org/a11y/bus','org.a11y.Bus','GetAddress')[0]
    flags=Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT|Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    c=Gio.DBusConnection.new_for_address_sync(addr,flags,None,None)
    c.set_exit_on_close(False)
    def call(obj,iface,method,sig=None,*args):
        return query(c,*obj,'org.a11y.atspi.'+iface,method,sig,*args)
    try:
        root=('org.a11y.atspi.Registry','/org/a11y/atspi/accessible/root')
        app=next((r for r in call(root,'Accessible','GetChildren')[0][:128]
                  if r[0] and pid(c,r[0])==expected),None)
        if not app:return
        # The GTK3 TsingPaws app's frame, content, embedded WebKit and
        # scroll area. Fall back to IBus if a later app changes this layout.
        view=app
        for child in (0,1,0,0):
            view=call(view,'Accessible','GetChildAtIndex','(i)',child)[0]
        # AT-SPI FOCUSED (state 12) and ENTRY (role 79). Password fields
        # have a different role, so no geometry requests are sent to them.
        rule=([1<<12,0],1,{},0,[0,0,1<<15,0],2,[],0,False)
        hits=call(view,'Collection','GetMatches','((aiia{ss}iaiiasib)uib)',rule,1,2,True)[0]
        if len(hits)!=1:return
        area=call(hits[0],'Component','GetExtents','(u)',0)[0]
        index=query(c,*hits[0],'org.freedesktop.DBus.Properties','Get','(ss)',
                    'org.a11y.atspi.Text','CaretOffset')[0]
        # A newly focused, empty WebKit input can report -1 before
        # creating its first character. Use the field, never its text.
        if index < 0:
            count=query(c,*hits[0],'org.freedesktop.DBus.Properties','Get','(ss)',
                        'org.a11y.atspi.Text','CharacterCount')[0]
            if count != 0 or area[2] < 24 or not 21 <= area[3] <= 1200:
                return
            return area[0]+10, area[1]+min(8, (area[3]-21)//2), 1, 21
        loc=call(hits[0],'Text','GetCharacterExtents','(iu)',index,0)
        if loc[3]<1 and index:
            x,y,w,h=call(hits[0],'Text','GetCharacterExtents','(iu)',index-1,0)
            loc=x+w,y,1,h
        elif loc[3]<1:
            # Empty textarea. WebKit exposes no character box yet.
            loc=area[0]+8,area[1]+4,1,21
        x,y,_,h=loc
        if area[0]-2<=x<=area[0]+area[2]+3 and area[1]-2<=y<=area[1]+area[3] and 8<=h<=160:
            return x,y,1,h
    finally:
        c.close(None,None,None)

xgeom=xgeometry()

def default_position():
    # Xwayland's pointer is stale while a native Wayland window has focus.
    d = Gdk.Display.get_default()
    if d:
        if active_origin():
            seat = d.get_default_seat()
            pointer = seat.get_pointer() if seat else None
            if pointer:
                _, x, y = pointer.get_position()
                if (x > 0 or y > 0) and min(x,y) >= 0:
                    return (x, y, 1, 18)
        if d.get_n_monitors():
            r = (d.get_primary_monitor() or d.get_monitor(0)).get_geometry()
            return (max(8, r.x + r.width//2 - 180), max(8, r.y + r.height - 194), 1, 18)
    return (320, 400, 1, 18)

# IBus provides an XKB keysym, including the effect of Shift. Sogou also
# receives the physical key code, and reinterprets punctuation by position.
# Preserve layout-specific symbols except for Chinese comma and period in text.
ASCII_PUNCT = frozenset(ord(c) for c in r"""!"#$%&'()*+,-./:;<=>?@[\]^_`{|}~""")

class SogouEngine(IBus.Engine):
    __gtype_name__ = 'M6SogouEngine'
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current = None
        self.listener = None
        self.focused = self.active = self.private = False
        self.rect = self.origin = None
        self.moving = self.revision = self.refresh_timer = 0
        self.paws = self.fetching = self.caps = False
        self.forwarded = set()
        self.literal87 = False
        self.number87 = False
        self.preedit_length = 0
        self.lock_reset = False
        self.popup_timer = 0
        trace('init')

    def ic(self, method, *args):
        if self.current is not None:
            try:
                return fc_call(self.current, FACE, method, *args)
            except GLib.Error:
                finish()
        return ()

    def connect_context(self):
        if latin95 or self.current is not None or self.private or self.caps:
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
        if self.paws:
            self.refresh_caret()
            self.watching()
        trace('context on')

    def disconnect_context(self):
        self.cancel_popup()
        self.revision+=1
        if self.refresh_timer:
            GLib.source_remove(self.refresh_timer)
            self.refresh_timer=0
        if self.moving:
            GLib.source_remove(self.moving)
            self.moving = 0
        if self.current is None:
            return
        if self.listener is not None:
            fc.signal_unsubscribe(self.listener)
            self.listener = None
        self.ic("Reset")
        self.ic("FocusOut")
        self.ic("DestroyIC")
        self.forwarded.clear()
        self.preedit_length = 0
        self.current = None
        trace('context off')

    def receive(self, conn, owner, path, iface, name, params):
        if path == self.current and self.focused and self.active and not self.private:
            text, = params.unpack()
            if text:
                self.number87 = False
                self.cancel_popup()
                self.preedit_length = 0
                self.commit_text(IBus.Text.new_from_string(text))

    def do_enable(self):
        self.active = True
        trace("enable")

    def do_disable(self):
        global latin95
        latin95 = False
        self.active = False
        self.number87 = False
        self.disconnect_context()
        trace("disable")

    def do_focus_in(self):
        global entry84_engine
        entry84_engine = self
        self.focused = True
        trace("focus")
        GLib.timeout_add(180, self.warm)

    def warm(self):
        if self.focused and self.active and not self.private and not self.caps:
            self.connect_context()
        return False

    def do_focus_out(self):
        global entry84_engine
        if entry84_engine is self:
            entry84_engine = None
            clear_entry84()
        self.focused = self.paws = self.caps = False
        self.number87 = self.literal87 = False
        self.disconnect_context()
        self.rect = self.origin = None
        trace("blur")

    def do_reset(self):
        self.cancel_popup()
        # GtkTextView calls reset on Ctrl+Home/End even with no preedit.
        # The private Sogou backend's Reset can toggle passthrough or leave
        # its composition active. Cancel only an actual composition, like Esc.
        if self.preedit_length and self.current and self.focused and self.active and not self.private:
            now = int(time.monotonic() * 1000) & 0xffffffff
            for release in (0, 1):
                self.ic("ProcessKeyEvent", "(uuuiu)", 0xff1b, 9, 0, release, now)
        self.forwarded.clear()
        self.preedit_length = 0

    def do_set_content_type(self, purpose, hints):
        self.literal87 = any(purpose == getattr(IBus.InputPurpose,kind,None)
                             for kind in ('DIGITS','NUMBER','PHONE','URL','EMAIL','TERMINAL'))
        if self.literal87:self.number87=False
        self.private = (purpose in (IBus.InputPurpose.PASSWORD, IBus.InputPurpose.PIN)
                        or bool(hints & (IBus.InputHints.PRIVATE | IBus.InputHints.HIDDEN_TEXT)))
        if self.private:
            self.paws=False
            self.rect = self.origin = None
            self.disconnect_context()
        trace("protected" if self.private else "text")

    def track(self, window):
        if not self.origin or not window or self.origin[0]!=window[0]:
            self.paws=bool(window and xgeom and xgeom.paws(window[0]))
        self.origin=window
        self.revision+=1
        if self.paws:
            self.refresh_caret()
            self.watching()

    def refresh_caret(self, attempt=0):
        if self.refresh_timer:
            GLib.source_remove(self.refresh_timer)
        self.refresh_timer = GLib.timeout_add((70, 90, 190)[attempt], self.query_caret, attempt)

    def query_caret(self, attempt=0):
        self.refresh_timer = 0
        if not (self.paws and self.focused and self.active and self.origin and desktop_bus84) or self.private:
            return False
        if self.fetching:
            # A newer rectangle supersedes the running request. Never
            # create two workers or allow a late result to move the popup.
            self.refresh_caret(attempt)
            return False
        version, origin = self.revision, self.origin
        self.fetching = True
        def read():
            try:
                position = paws_caret(desktop_bus84)
            except (GLib.Error, TypeError, ValueError, IndexError, AttributeError, OverflowError):
                position = None
            GLib.idle_add(apply, position)
        def apply(position):
            self.fetching = False
            if not (self.paws and self.focused and self.active and self.current and
                    not self.private and self.revision == version and origin == active_origin()):
                return False
            _, x, y, w, h = origin
            if position and x <= position[0] < x+w and y <= position[1] < y+h:
                if position != self.rect:
                    self.rect = position
                    self.ic("SetCursorRect", "(iiii)", *position)
                    if self.preedit_length and xgeom:
                        xgeom.repaint(position)
            elif attempt < 2:
                self.refresh_caret(attempt + 1)
            return False
        threading.Thread(target=read, daemon=True).start()
        return False

    def bounded_rect(self, rect, origin):
        """Keep an off-viewport caret close to its visible window edge.

        A long GtkTextView can keep reporting its maximized scroll offset
        after a restore, even on refocus. The cursor scrolls back into view
        on the first insertion. Never scroll, inspect or edit the document.
        """
        if not origin or self.private:
            return rect
        _, left, top, width, height = origin
        x, y, w, h = rect
        if width < 64 or height < 48 or h > height:
            return rect
        right, bottom = left + width, top + height
        # Normal screen-space coordinates from the client take precedence.
        if left <= x < right and top <= y and y + h <= bottom:
            return rect
        # Only Mousepad reproduced this GTK restore bug. Leave other
        # clients, including native Wayland overlays, on their own geometry.
        if not xgeom or not xgeom.mousepad(origin[0]):
            return rect
        screen = xgeom.display.get_monitor_at_point(left + width//2, top + height//2)
        if screen:
            work = screen.get_workarea()
            left, top = max(work.x, left), max(work.y, top)
            right = min(right, work.x + work.width)
            bottom = min(bottom, work.y + work.height)
        if right - left < 8 or bottom - top < h + 6:
            return rect
        return (max(left, min(x, right - 4)), max(top, min(y, bottom - h - 3)), w, h)

    def do_set_cursor_location(self, x, y, w, h):
        if self.private or (x <= 1 and y <= 1) or w < 0 or h < 0:
            return
        rect = (max(0, x), max(0, y), max(w, 1), max(h, 12))
        window = None if rect == entry84_rect else active_origin()
        rect = self.bounded_rect(rect, window)
        if self.rect != rect or self.origin != window:
            self.rect = rect
            self.track(window)
            self.ic("SetCursorRect", "(iiii)", *rect)
            if self.preedit_length and self.origin and xgeom:xgeom.repaint(rect)
            trace("rect", *rect)

    def follow_window(self):
        if not self.rect or not self.origin or self.current is None or self.private:
            return
        window=active_origin()
        if window and window[0]==self.origin[0] and window!=self.origin:
            _,ox,oy,ow,oh=self.origin
            x,y,width,height=self.rect
            moved = (max(0,x+window[1]-ox),max(0,y+window[2]-oy),width,height)
            self.rect=self.bounded_rect(moved, window)
            self.origin=window
            self.revision+=1
            if self.paws:self.refresh_caret()
            self.ic("SetCursorRect", "(iiii)", *self.rect)
            if self.preedit_length and xgeom:xgeom.repaint(self.rect)

    def watching(self):
        if self.origin and not self.moving:
            self.moving=GLib.timeout_add(90 if self.preedit_length else 210,self.follow_tick)

    def follow_tick(self):
        self.moving=0
        if ((self.paws or self.preedit_length) and self.origin and self.focused and self.active
                and not self.private and self.current):
            self.follow_window()
            self.watching()
        return False


    def cancel_popup(self):
        if self.popup_timer:
            GLib.source_remove(self.popup_timer)
            self.popup_timer = 0

    def show_popup(self, phase='begin', stamp=None, attempt=0):
        self.popup_timer = 0
        if not (self.preedit_length and self.active and self.focused and
                self.current and not self.private and not self.caps and xgeom):
            return False
        anchor = active_origin()
        if not anchor or not self.origin or self.origin[0] != anchor[0]:
            return False
        action, token = xgeom.sync_geometry(phase, stamp)
        if action == 'later' and attempt < 2:
            self.popup_timer = GLib.timeout_add(32, self.show_popup, 'begin', None, attempt+1)
        elif action in ('check', 'confirm', 'settle', 'verify', 'final'):
            self.popup_timer = GLib.timeout_add(35, self.show_popup, action, token)
        return False

    def do_process_key_event(self, keyval, keycode, state):
        if latin95:
            return False
        # Keep all keypad events in the client, including during preedit.
        if 0xff80 <= keyval <= 0xffbd:
            if not state & IBus.ModifierType.RELEASE_MASK:
                self.number87 = not self.private and self.focused and self.active and 0xffb0 <= keyval <= 0xffb9
            return False
        if not self.focused or not self.active or self.private or state & 0x02000000:
            return False
        release = bool(state & IBus.ModifierType.RELEASE_MASK)
        if release:
            if keyval not in self.forwarded or self.current is None:
                return False
            self.forwarded.discard(keyval)
        else:
            # Keep Caps Lock state in XKB, not in the private Fcitx keyboard.
            # Passing the key to the application preserves Shift+Caps inversion,
            # native repeat, and its layout. A lock transition also ends stale
            # composition if the client omitted the actual lock-key event.
            if state & (4 | 8 | 64 | 0x1c000000):
                return False
            if keyval == 0xffe5 or state & IBus.ModifierType.LOCK_MASK:
                # Even an idle context can remember Sogou's own A/中 state.
                # Re-open on the first real, unlocked key, after XKB settles.
                self.caps = True
                if self.preedit_length:self.lock_reset = True
                if self.current is not None:self.disconnect_context()
                return False
            self.caps = False
            if state & IBus.ModifierType.SHIFT_MASK and (65 <= keyval <= 90 or 97 <= keyval <= 122):
                if not self.preedit_length:
                    return False
            # Never take over desktop shortcuts, modifier taps or lock keys.
            if 0xffe1 <= keyval <= 0xffee or keyval == 0xff7f:
                return False
            # Unmodified punctuation belongs to the Chinese engine only.
            # No key history or text is kept. One flag keeps 3.14 and 1,000 literal.
            was_number=self.number87
            self.number87 = not self.preedit_length and 48 <= keyval <= 57
            if keyval in ASCII_PUNCT and not self.preedit_length:
                if keyval == 92 and state & 0xff in (0,16) and not self.literal87:
                    self.commit_text(IBus.Text.new_from_string('、'))
                    return True
                if (keyval in (44,46) and state & 0xff in (0,16) and
                        not was_number and not self.literal87):
                    self.commit_text(IBus.Text.new_from_string('，' if keyval==44 else '。'))
                    return True
                return False
            self.connect_context()
            if self.current is None:
                return False
            if self.lock_reset:
                self.lock_reset = False
                now=int(time.monotonic()*1000) & 0xffffffff
                for up in (0,1):
                    self.ic("ProcessKeyEvent","(uuuiu)",0xff1b,9,0,up,now)
            if not self.preedit_length:
                self.follow_window()
            self.forwarded.add(keyval)
        result = self.ic("ProcessKeyEvent", "(uuuiu)", keyval,
                         keycode + 8 if keycode else 0, state & 0xff, int(release),
                         int(time.monotonic() * 1000) & 0xffffffff)
        # A fresh Fcitx/Sogou context can report
        # active and reject a bare lowercase *initial*. Re-enable only
        # this private context and try that unconsumed press once. Never
        # repeat an acknowledged event, release, shortcut or failed RPC.
        if (not release and result == (0,) and 97 <= keyval <= 122
                and (state & 0xff) in (0, 16) and not self.preedit_length
                and self.focused and self.active and self.current and
                not self.private and not self.caps):
            try:
                retry = (im("GetCurrentState") == (2,) and
                         im("GetCurrentIM") == ("sogoupinyin",) and
                         fc_call(self.current, FACE, "EnableIC") == ())
            except GLib.Error:
                retry = False
            if retry:
                result = self.ic("ProcessKeyEvent", "(uuuiu)", keyval,
                                 keycode + 8 if keycode else 0, state & 0xff, 0,
                                 int(time.monotonic() * 1000) & 0xffffffff)
        handled = bool(result and result[0] > 0)
        if not release:
            # Retain Pinyin syllable separators and candidate paging while
            # the user is composing. Do not store any text or keystrokes.
            if handled and (97 <= keyval <= 122 or 65 <= keyval <= 90 or
                            (self.preedit_length and keyval == ord("'"))):
                if not self.preedit_length and xgeom and not self.popup_timer:
                    self.popup_timer = GLib.timeout_add(32, self.show_popup)
                self.preedit_length += 1
                self.watching()
            elif keyval in (0xff08, 0xffff):  # Backspace / Delete
                self.preedit_length = max(0, self.preedit_length - 1)
            elif keyval in (0xff1b, 0xff0d, 0x20):
                self.preedit_length = 0
            if not self.preedit_length:
                self.cancel_popup()
        return handled

    def do_destroy(self):
        global entry84_engine
        if entry84_engine is self:
            entry84_engine = None
            clear_entry84()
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
try:
    desktop_bus84 = Gio.bus_get_sync(Gio.BusType.SESSION,None)
    mode_reg95 = desktop_bus84.register_object(mode_path95, mode_xml95.interfaces[0],
                                              mode_call95, None, None)
    mode_owner95 = Gio.bus_own_name_on_connection(desktop_bus84, mode_name95,
                                                 Gio.BusNameOwnerFlags.NONE, None, None)
    desktop_bus84.signal_subscribe('local.m6.Desktop','local.m6.Desktop','Caret84',
                                  '/local/m6/Desktop',None,Gio.DBusSignalFlags.NONE,entry84_location)
    desktop_watch84=Gio.bus_watch_name_on_connection(desktop_bus84,'local.m6.Desktop',
                                Gio.BusNameWatcherFlags.NONE,None,clear_entry84)
except GLib.Error:
    pass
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
