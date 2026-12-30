"""User-session settings consent. No system permissions and no stored grants."""
import hashlib
import os
from pathlib import Path
import select
import socket
import struct
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUNNER = HERE/'rustdesk'
APP = '/usr/share/rustdesk/rustdesk'
KNOWN = {
    'rustdesk':'77a084d5f29841e7f435693246ba2260be7f09bf170ef7847069d227901e2f31',
    'lib/libapp.so':'b60e8869d488b9a716b5c64eec28cc58df5f502333d5709ccef45f45b54672f2',
    'lib/librustdesk.so':'53c70c2e9f470ac4411cf340097e861f145504d7d1f6fe2024579b7bb623dc5c',
}

def trusted(p):
    m = p.lstat()
    return not m.st_mode & 0o022 and m.st_uid == 0 and p.resolve() == p

def configure(args,overlay,state):
    """Use the rebuilt runner only on the matching unmodified store release."""
    if os.getuid()!=1000 or not trusted(HERE) or not trusted(RUNNER):
        return
    last = [Path(overlay[i-1]) for i,s in enumerate(overlay) if str(s)=='/usr/share/rustdesk']
    if len(last)!=1:
        return
    for name,digest in KNOWN.items():
        p=last[0]/name
        if p.resolve()!=p or not p.is_file():
            return
        with p.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
                return
    if state.resolve()!=state or state.stat().st_uid!=os.getuid() or state.stat().st_mode & 0o077:
        return
    with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as channel:
        folder=Path(tempfile.mkdtemp(prefix='ask-',dir=state))
        path=folder/'s'
        channel.bind(str(path))
        channel.listen(1)
        parent=os.pidfd_open(os.getpid())
        try:
            sp.Popen(['/usr/bin/python3','-IB',str(HERE/'settings96.py'),str(channel.fileno()),str(parent)],
                     stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,
                     pass_fds=(channel.fileno(),parent),start_new_session=True)
        finally:
            os.close(parent)
        args.extend(['--ro-bind',RUNNER,APP,'--ro-bind',path,'/run/user/1000/miniai-profile-consent.sock'])

def approve(client,launcher):
    # This is a Wayland window outside the guest X display. Never expose the
    # Wayland socket to the sandbox. Reject lost peers, window dismissal,
    # Escape, unintended Enter presses and timeouts.
    import gi
    gi.require_version('Gtk','3.0')
    gi.require_version('Gdk','3.0')
    from gi.repository import Gdk, Gtk, GLib
    display=Gdk.Display.get_default()
    if not display or not display.get_name().startswith('wayland-'):
        return False
    window=Gtk.Dialog(title='RustDesk',modal=True)
    window.set_resizable(False)
    window.set_keep_above(True)
    window.set_position(Gtk.WindowPosition.CENTER_ALWAYS)
    window.set_default_size(398,158)
    box=window.get_content_area()
    box.set_border_width(22)
    panel=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=14)
    icon=Gtk.Image.new_from_icon_name('changes-prevent-symbolic',Gtk.IconSize.DIALOG)
    panel.pack_start(icon,False,False,0)
    label=Gtk.Label()
    label.set_markup('<span size="large" weight="bold">允许修改 RustDesk 设置？</span>')
    panel.pack_start(label,False,False,0)
    box.pack_start(panel,True,True,0)
    cancel=window.add_button('取消',Gtk.ResponseType.CANCEL)
    ok=window.add_button('确认',Gtk.ResponseType.OK)
    ok.get_style_context().add_class('suggested-action')
    # GTK can report is_active=False for a standalone Wayland dialog even
    # during an actual pointer click. Verify the triggering event instead.
    chosen=False
    def pressed(widget,event):
        nonlocal chosen
        device=event.get_device()
        chosen=bool(device and device.get_display()==display and
                    not event.send_event and
                    (getattr(event,'button',0)==1 or
                     getattr(event,'keyval',0) in (Gdk.KEY_Return,Gdk.KEY_KP_Enter,Gdk.KEY_space)))
        return False
    ok.connect('button-press-event',pressed)
    ok.connect('key-press-event',pressed)
    window.set_default_response(Gtk.ResponseType.CANCEL)
    cancel.grab_focus()
    window.show_all()
    def expire(*args):
        window.response(Gtk.ResponseType.CANCEL)
        return True
    def lost():
        if select.select([launcher,client],[],[],0)[0]:
            expire()
        return True
    limit=GLib.timeout_add_seconds(40,expire)
    gone=GLib.timeout_add(180,lost)
    try:
        response=window.run()
        return (response==Gtk.ResponseType.OK and chosen and
                not select.select([launcher,client],[],[],0)[0])
    finally:
        GLib.source_remove(limit)
        GLib.source_remove(gone)
        window.destroy()
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)

def matches(client):
    pid,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if pid<2 or uid!=1000:return False
    proc=Path('/proc')/str(pid)
    if not os.path.samefile(proc/'exe',RUNNER):return False
    values=(proc/'cmdline').read_bytes().split(b'\0')
    if values[1:]!=[b'-gtk-sudo',b'gui',b'echo',b'']:return False
    status=(proc/'status').read_text().splitlines()
    parent=int(next(v for v in status if v.startswith('PPid:')).split()[1])
    return os.path.samefile(Path('/proc')/str(parent)/'exe',RUNNER)

def serve(channel,launcher):
    path=Path(channel.getsockname())
    try:
        while True:
            peers=select.select([launcher,channel],[],[])[0]
            if launcher in peers:return
            client,_=channel.accept()
            with client:
                try:
                    client.settimeout(1)
                    allow=(client.recv(2)==b'P' and matches(client) and
                           approve(client,launcher) and matches(client))
                    client.sendall(b'Y' if allow else b'N')
                except (OSError,ValueError,StopIteration,RuntimeError,ImportError):
                    pass
                # Never defer a second queued request until after this prompt.
                while select.select([channel],[],[],0)[0]:
                    channel.accept()[0].close()
    finally:
        path.unlink(missing_ok=True)
        path.parent.rmdir()

if __name__=='__main__':
    if os.getuid()!=1000 or os.geteuid()!=1000 or len(sys.argv)!=3:
        raise SystemExit(2)
    os.environ['GDK_BACKEND']='wayland'
    with socket.socket(fileno=int(sys.argv[1])) as sock:
        serve(sock,int(sys.argv[2]))
