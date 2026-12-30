#!/usr/bin/python3
"""Explicit, local-only peripheral preview. No audio playback or file output."""
import array,sys,os,time,math,runpy,subprocess as sp,threading,selectors
from pathlib import Path
import gi
gi.require_version('Gtk','3.0')
gi.require_version('GdkPixbuf','2.0')
from gi.repository import Gtk,GLib,GdkPixbuf,Gdk
base=Path(__file__).resolve().parent
support=runpy.run_path(str(base/'device_support.py'))

def camera_cmd(node):
    if node not in [k for k,n,usable in support['video_inputs']() if usable]:raise ValueError('camera')
    media=str(base/'media')
    return ['/lib/ld-musl-aarch64.so.1','--library-path',media+':/lib:/usr/lib',media+'/ffmpeg','-nostdin','-loglevel','error',
            '-threads','2','-filter_threads','1','-f','v4l2','-video_size','640x480','-i',node,'-an','-threads','1',
            '-vf','fps=15,scale=640:480:force_original_aspect_ratio=decrease,pad=640:480:(ow-iw)/2:(oh-ih)/2',
            '-f','rawvideo','-pix_fmt','rgb24','pipe:1']
def mic_cmd(node):
    if node not in [k for k,n,chosen,muted in support['pulse_items']('sources',True) if not muted]:raise ValueError('source')
    return ['parec','--device='+node,'--raw','--rate=16000','--channels=1','--format=s16le','--latency-msec=70']
def level(raw):
    samples=array.array('h',raw)
    return min(1.,math.sqrt(sum(a*a for a in samples)/max(1,len(samples)))/5100)
def monitor(cmd,frame,secs,callback,cancel):
    p=sp.Popen(cmd,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.DEVNULL)
    try:
        with selectors.DefaultSelector() as reader:
            reader.register(p.stdout,selectors.EVENT_READ)
            limit=time.monotonic()+secs
            pending=bytearray();last=time.monotonic()
            while not cancel.is_set() and time.monotonic()<limit:
                if not reader.select(.14):
                    if time.monotonic()-last>4.:raise RuntimeError()
                    continue
                chunk=os.read(p.stdout.fileno(),min(131072,frame-len(pending)))
                if not chunk:raise RuntimeError()
                pending.extend(chunk)
                if len(pending)==frame:
                    last=time.monotonic()
                    callback(bytes(pending),max(0,math.ceil(limit-last)))
                    pending.clear()
    finally:
        if p.poll() is None:p.terminate()
        try:p.wait(timeout=.33)
        except sp.TimeoutExpired:p.kill();p.wait()
        p.stdout.close()
def show(kind,node):
    is_camera=kind=='camera'
    title='摄像头预览' if is_camera else '麦克风电平'
    GLib.set_prgname('s800-camera' if is_camera else 's800-level')
    GLib.set_application_name(title)
    win=Gtk.Window(title=title);win.set_resizable(False)
    win.set_icon_name('camera-web' if is_camera else 'audio-input-microphone')
    content=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=14)
    content.set_border_width(18)
    info=Gtk.Label(label='正在连接设备…')
    area=Gtk.Image() if is_camera else Gtk.LevelBar.new_for_interval(0.,1.)
    area.set_size_request(640 if is_camera else 385,480 if is_camera else 22)
    panel=Gtk.Box(spacing=16)
    button=Gtk.Button(label='  停止并关闭  ')
    panel.pack_start(info,True,True,0);panel.pack_end(button,False,False,0)
    content.pack_start(area,True,True,0)
    content.pack_start(panel,False,False,0)
    win.add(content)
    cancel=threading.Event()
    ready=threading.Event();ready.set()
    def closed(*_):
        cancel.set()
        Gtk.main_quit()
    button.connect('clicked',lambda *_:win.destroy())
    win.connect('destroy',closed)
    def key(w,e):
        if e.keyval in (Gdk.KEY_Escape,Gdk.KEY_space):w.destroy();return True
        return False
    win.connect('key-press-event',key)
    win.show_all();win.present()
    started=time.monotonic()
    def paint(data,left):
        try:
            if cancel.is_set():return False
            if is_camera:
                area.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data),GdkPixbuf.Colorspace.RGB,False,8,640,480,640*3))
            else:area.set_value(data)
            info.set_text(('本机预览' if is_camera else '仅检测音量')+f'   ·   {left} 秒后停止   ·   不保存')
        finally:ready.set()
        return False
    def push(data,left):
        if not ready.is_set():return
        ready.clear();GLib.idle_add(paint,data if is_camera else level(data),left)
    def done(ok):
        if not cancel.is_set():
            if is_camera:area.clear()
            else:area.set_value(0.)
            info.set_text('检测已结束' if ok else '设备忙或不可用，请检查连接和权限')
            button.set_label('  关闭  ')
        return False
    def work():
        try:
            cmd=camera_cmd(node) if is_camera else mic_cmd(node)
            monitor(cmd,640*480*3 if is_camera else 2560,30 if is_camera else 6,push,cancel)
        except Exception:GLib.idle_add(done,False)
        else:GLib.idle_add(done,True)
    t=threading.Thread(target=work)
    t.start()
    Gtk.main()
    cancel.set();t.join(2.)
if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1] not in ('camera','mic') or os.getuid()!=1000:sys.exit(2)
    show(*sys.argv[1:])
