#!/usr/bin/python3
"""S800 Quick Look and covers. All file parsers run without a session bus, a
home directory, writable storage, desktop access, or a host network."""
import os,sys,stat,subprocess as sp,time,re,math
from pathlib import Path

BASE=Path(__file__).resolve().parent
MOVIES=set('mp4 avi mkv mov m4v webm mpg ts mpeg flv ogv'.split())
IMAGES=set('jpg jpeg jpe png gif bmp tiff tif webp avif apng heif heic'.split())
DOCS=set('docx pptx xlsx odt ods odp txt md csv log rtf zip yaml yml htm html py ini json toml conf xml css js cpp c h sh srt'.split())
MIB=1<<20

def classify(p):
    ext=p.suffix[1:].lower()
    if ext=='pdf':return 'pdf'
    if ext in MOVIES:return 'video'
    if ext in IMAGES:return 'image'
    if ext in DOCS:return 'text'
    if p.is_dir() and not p.is_symlink():return 'folder'
    return 'file'

def reader(path,mode,size=170,page=1):
    flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC
    fd=os.open(path,flags)
    try:
        meta=os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode) or not meta.st_size:raise ValueError('file')
        if meta.st_size>(34359738368 if mode in ('video','play','duration','rgb-video') else (512*MIB if mode in ('pages','pdf','rgb-pdf') else 130*MIB)):
            raise ValueError('size')
        # The same file descriptor is used for validation and read-only binding.
        call=['/usr/bin/bwrap','--unshare-all','--die-with-parent','--new-session','--clearenv',
              '--setenv','S800_READER','1','--setenv','PATH','/usr/bin:/bin',
              '--setenv','HOME','/tmp','--setenv','LC_ALL','C.UTF-8','--setenv','LANG','C.UTF-8',
              '--dev','/dev','--proc','/proc','--tmpfs','/tmp','--ro-bind','/usr','/usr',
              '--ro-bind','/lib','/lib','--ro-bind','/bin','/bin','--ro-bind','/etc/fonts','/etc/fonts',
              '--ro-bind-try','/var/cache/fontconfig','/var/cache/fontconfig',
              '--ro-bind',str(BASE/'media'),'/media','--ro-bind',str(BASE/'decode.py'),'/read.py',
              '--ro-bind-fd',str(fd),'/input','--chdir','/tmp','--',
              '/usr/bin/python3','-IB','/read.py',mode,path.suffix[1:].lower(),str(int(size)),str(int(page))]
        return sp.Popen(call,pass_fds=(fd,),stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.DEVNULL,bufsize=65536)
    finally:os.close(fd)

def read(path,mode,size=170,page=1,*,record=None,timeout=6):
    p=reader(path,mode,size,page)
    if record:record(p)
    try:
        import selectors
        end=time.monotonic()+timeout
        cap=19*MIB if mode.startswith('rgb-') else 8*MIB if mode in ('image','pdf','video') else MIB
        pieces=[]
        with selectors.DefaultSelector() as selector:
            selector.register(p.stdout,selectors.EVENT_READ)
            while True:
                if time.monotonic()>=end or not selector.select(max(0,end-time.monotonic())):
                    raise sp.TimeoutExpired('preview',timeout)
                piece=os.read(p.stdout.fileno(),min(cap+1,131072))
                if not piece:break
                cap-=len(piece)
                if cap<0:raise ValueError('output limit')
                pieces.append(piece)
        if p.wait(timeout=max(.05,end-time.monotonic())) or not pieces:raise ValueError('unsupported')
        return b''.join(pieces)
    finally:
        if p.poll() is None:
            p.kill();p.wait()
        p.stdout.close()
        if record:record(None)
def thumbnail(path):
    os.nice(10)
    mode=classify(path)
    if mode=='text':mode='sheet'
    if mode not in ('pdf','sheet','image','video'):raise ValueError('unsupported')
    buf=read(path,mode,184,timeout=3.5)
    if buf[:8]!=b'\x89PNG\r\n\x1a\n' or len(buf)>500000:raise ValueError('invalid image')
    sys.stdout.buffer.write(buf)
if __name__=='__main__' and sys.argv[1:2]==['thumb']:
    try:thumbnail(Path(sys.argv[2]))
    except (OSError,sp.SubprocessError,ValueError,IndexError):sys.exit(2)
    sys.exit(0)

# Keep thumbnails independent of GTK so the queue can run without a display.
import threading,itertools
import gi
gi.require_version('Gtk','3.0')
gi.require_version('Gdk','3.0')
gi.require_version('GdkPixbuf','2.0')
from gi.repository import Gtk,Gdk,Gio,GLib,Pango,GdkPixbuf

CSS=b"""
window.peek,window.peek.background{background:#11151e;color:#eef3fc;}
.peek .tools{background:#1b202c;padding:10px 14px;border-bottom:1px solid #2b3242;}
.peek .tools.bottom{border-top:1px solid #283040;border-bottom:0;padding:10px 16px;}
.peek label{font:10.5pt "Noto Sans CJK SC";color:#f5f7fb;}
.peek label.subtle{color:#a8b6ca;font:10pt "Noto Sans CJK SC";}
.peek label.title{font:600 11.5pt "Noto Sans CJK SC";}
.peek label.timer{font:10.5pt "DejaVu Sans";}
.peek label.large{font:600 17pt "Noto Sans CJK SC";color:#f8f9fd;}
.peek button {background:#2b3240;border-radius:9px;border:1px solid #3b4455;box-shadow:none;color:#f1f5fe;
 min-height:31px;min-width:31px;padding:1px 6px;text-shadow:none;-gtk-icon-shadow:none;}
.peek button.flat {background:none;border-color:transparent;min-width:29px;padding:1px;}
.peek button:hover {background:#414d63;}
.peek button:active {background:#4d5d77;transition:none;}
.peek button:disabled,.peek button:disabled label{opacity:.47;}
.peek button.on{background:#446ed4;border-color:#607edf;padding:1px 14px;}
.peek button.on:hover{background:#567dec;}
.peek textview,.peek textview text{font:12pt "Noto Sans CJK SC";color:#23304b;background:#fafbfc;}
.peek textview text selection {background:#b6d9fc;color:#103254;}
.peek scrolledwindow,.peek viewport {background:#101421;border:0;}
.peek scrollbar{background:#1d2533;}
.peek scrollbar slider{background:#768393;border:2px solid transparent;}
.peek progressbar trough {min-height:3px;border:0;background:#31394a;}
.peek progressbar progress {min-height:3px;border:0;background:#789aff;}
"""
def box(vertical=False,gap=0,kind=None):
    w=Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,spacing=gap)
    if kind:w.get_style_context().add_class(kind)
    return w
def add(p,w,g=False):
    p.pack_start(w,g,True,0)
    return w
def label(s,cls='',limit=False):
    w=Gtk.Label(label=s)
    if limit:
        w.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        w.set_single_line_mode(True);w.set_width_chars(6);w.set_max_width_chars(60)
    if cls:w.get_style_context().add_class(cls)
    return w
def button(title,callback,sym=None,on=False):
    b=Gtk.Button()
    if not sym:b.add(label(title))
    else:b.add(Gtk.Image.new_from_icon_name(sym+'-symbolic',Gtk.IconSize.MENU))
    b.set_focus_on_click(False)
    b.get_accessible().set_name(title)
    if sym:b.get_style_context().add_class('flat')
    if on:b.get_style_context().add_class('on')
    b.connect('clicked',lambda *_:callback())
    return b
def seconds(t):
    return '%02d:%02d'%(int(t)//60,int(t)%60)
def s8_rgb_image(blob,w,h):
    # Decode only the fixed P6 header and exactly one RGB raster. Do not
    # decompress another copy of the file in the desktop process.
    match=re.match(rb'P6\s+(\d{1,4})\s+(\d{1,4})\s+255\n',blob[:36])
    if not match:raise ValueError('pixel header')
    a,b=map(int,match.groups())
    if not (0<a<=2450 and 0<b<=2450 and match.end()+a*b*3==len(blob)):raise ValueError('pixel count')
    data=GLib.Bytes.new(blob[match.end():])
    pix=GdkPixbuf.Pixbuf.new_from_bytes(data,GdkPixbuf.Colorspace.RGB,False,8,a,b,3*a)
    fit=min(w/a,h/b,2.)
    return pix.scale_simple(max(1,round(a*fit)),max(1,round(b*fit)),GdkPixbuf.InterpType.BILINEAR)

def thumbnail_image(data,w,h):
    stream=Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data))
    return GdkPixbuf.Pixbuf.new_from_stream_at_scale(stream,w,h,True,None)

class QuickLook:
    def __init__(self,paths):
        self.list=paths
        self.loaded_box=None;self.presented=None;self.cache={}
        self.closed=False;self.index=0
        self.gen=0;self.proc=None;self.play_stop=None;self.playing=False
        self.win=Gtk.Window()
        self.win.get_style_context().add_class('peek')
        self.win.set_title('快速预览')
        self.win.set_icon_name('document-open')
        self.win.connect('destroy',self.destroy)
        self.win.connect('key-press-event',self.key)
        self.win.connect('scroll-event',self.wheel)
        self.win.connect('size-allocate',self.allocated)
        self.pending=0
        area=Gdk.Display.get_default().get_monitor(0).get_workarea()
        self.w,self.h=min(1040,max(420,area.width-112)),min(765,max(330,area.height-148))
        self.win.set_default_size(self.w,self.h)
        self.win.set_size_request(min(self.w,538),min(self.h,355))
        base=box(True)
        self.win.add(base)
        top=add(base,box(gap=6,kind='tools'))
        self.left=add(top,button('上一个文件',lambda:self.select(-1),'go-previous'))
        self.right=add(top,button('下一个文件',lambda:self.select(1),'go-next'))
        self.name=add(top,label('','title',True),True)
        self.open_btn=add(top,button('  打开  ',self.open_file))
        self.main=add(base,box(True),True)
        self.seek=add(base,Gtk.ProgressBar())
        self.foot=add(base,box(gap=8,kind='tools'))
        self.foot.get_style_context().add_class('bottom')
        self.win.show_all()
        self.select(0)
        self.win.present()
    def allocated(self,widget,rect):
        if (self.w,self.h)==(rect.width,rect.height):return
        self.w,self.h=rect.width,rect.height
        if self.pending:GLib.source_remove(self.pending)
        self.pending=GLib.timeout_add(180,self.on_resize)
    def on_resize(self):
        self.pending=0
        if (self.kind in ('image','pdf','video') and not self.playing
            and self.loaded_box!=(self.w,self.h)):self.refresh()
        return False
    def stop(self):
        self.gen+=1
        self.playing=False
        if self.play_stop:self.play_stop.set()
        if self.proc is not None:
            try:self.proc.kill()
            except OSError:pass
        self.proc=None
    def destroy(self,*_):
        self.closed=True
        self.stop()
        Gtk.main_quit()
    def open_file(self):
        if self.kind=='file' or not self.open_btn.get_sensitive():return
        try:
            if self.kind=='video':
                sp.Popen(['/opt/m6-accel/bin/m6-player',str(self.p)],stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
            else:Gio.AppInfo.launch_default_for_uri(self.p.as_uri(),None)
            self.win.destroy()
        except (GLib.Error,OSError):
            self.meta.set_text('未找到可打开此文件的应用')
    def select(self,step):
        if step and len(self.list)<2:return
        self.index=(self.index+step)%len(self.list)
        self.p=self.list[self.index];self.kind=classify(self.p)
        self.page=self.pages=1
        self.scale=1.;self.duration=0.;self.position=0.
        self.name.set_text(self.p.name or '文件系统')
        self.win.set_title('快速预览 · '+(self.p.name or '文件系统'))
        for b in self.left,self.right:b.set_sensitive(len(self.list)>1)
        self.open_btn.set_sensitive(self.kind!='file' and not self.p.is_symlink() and self.p.suffix.lower() not in ('.sh','.desktop','.py','.js'))
        self.refresh()
    def turn(self,step):
        if self.kind=='pdf' and 0<self.page+step<=self.pages:
            self.page+=step;self.refresh()
    def adjust(self,step):
        new=max(.55,min(3.,self.scale+step*.25))
        if self.kind in ('image','pdf') and new!=self.scale:
            self.scale=new;self.refresh()
    def key(self,w,e):
        k=e.keyval
        if k in (Gdk.KEY_Escape,Gdk.KEY_space):self.win.destroy()
        elif k in (Gdk.KEY_Right,Gdk.KEY_Left):self.select(1 if k==Gdk.KEY_Right else -1)
        elif k in (Gdk.KEY_Page_Down,Gdk.KEY_Page_Up,Gdk.KEY_Up,Gdk.KEY_Down) and self.kind=='pdf':
            self.turn(1 if k in (Gdk.KEY_Down,Gdk.KEY_Page_Down) else -1)
        elif k in (Gdk.KEY_KP_Add,Gdk.KEY_plus,Gdk.KEY_equal):self.adjust(1)
        elif k in (Gdk.KEY_KP_Subtract,Gdk.KEY_minus):self.adjust(-1)
        elif k in (Gdk.KEY_Return,Gdk.KEY_KP_Enter):self.open_file()
        elif k in (Gdk.KEY_p,Gdk.KEY_P) and self.kind=='video':self.play()
        else:return False
        return True
    def wheel(self,w,e):
        if not e.state&Gdk.ModifierType.CONTROL_MASK:return False
        self.adjust(-1 if e.direction==Gdk.ScrollDirection.DOWN or e.get_scroll_deltas()[2]>0 else 1)
        return True
    def card(self,sym,text,hint):
        for w in self.main.get_children():w.destroy()
        col=add(self.main,box(True,15),True)
        col.set_valign(Gtk.Align.CENTER)
        im=Gtk.Image.new_from_icon_name(sym,Gtk.IconSize.DIALOG);im.set_pixel_size(72)
        add(col,im)
        add(col,label(text,'large',True))
        add(col,label(hint,'subtle',True))
        col.show_all()
    def refresh(self):
        self.stop()
        self.loaded_box=(self.w,self.h)
        old=self.presented==(self.p,self.page) and self.kind in ('pdf','image','video')
        for c in ((self.foot,) if old else (self.main,self.foot)):
            for w in c.get_children():w.destroy()
        gen=self.gen
        self.seek.set_visible(self.kind=='video');self.seek.set_fraction(0)
        self.meta=add(self.foot,label('正在读取…','subtle',True),True)
        self.meta.set_xalign(0)
        self.watch=None
        if self.kind=='pdf':
            self.prev=add(self.foot,button('上一页',lambda:self.turn(-1),'go-up'))
            self.pageno=add(self.foot,label('…','timer'))
            self.next=add(self.foot,button('下一页',lambda:self.turn(1),'go-down'))
        if self.kind in ('pdf','image'):
            add(self.foot,button('缩小',lambda:self.adjust(-1),'zoom-out'))
            add(self.foot,label('适合窗口' if self.scale==1 else str(round(self.scale*100))+'%','subtle'))
            add(self.foot,button('放大',lambda:self.adjust(1),'zoom-in'))
        if self.kind=='video':
            self.timer=add(self.foot,label('','timer'))
            self.watch=add(self.foot,button('播放预览',self.play,on=True));self.watch.set_sensitive(False)
        if self.w>=780:
            hint=add(self.foot,label('空格关闭','subtle'))
            hint.set_margin_start(16)
        self.foot.show_all()
        if not old:self.card('document-open-symbolic','正在读取','')
        p=self.p
        kind=self.kind
        ww=max(210,min(3000,int((self.w-38)*self.scale)))
        hh=max(170,min(3000,int((self.h-146)*self.scale)))
        page,pages=self.page,self.pages
        self.presented=None if not old else self.presented
        def record(proc):
            if gen==self.gen:self.proc=proc
            elif proc:
                try:proc.kill()
                except OSError:pass
        def worker():
            try:
                st=p.lstat()
                if not stat.S_ISREG(st.st_mode) and not stat.S_ISDIR(st.st_mode):raise ValueError('type')
                meta=GLib.format_size(st.st_size)+'   ·   '+time.strftime('%Y-%m-%d   %H:%M',time.localtime(st.st_mtime))
                def take(op,size=184):return read(p,op,size,page,record=record)
                count=pages;dur=0.
                cache_key=(p,st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns,ww,hh,page)
                cached=self.cache.get(cache_key)
                if cached and gen==self.gen:
                    GLib.idle_add(self.display,gen,meta,*cached);return
                if kind=='folder':
                    with os.scandir(p) as files:
                        n=sum(not f.name.startswith('.') for f in itertools.islice(files,2001))
                    data=n
                elif kind=='file':data=None
                elif kind=='text':data=take('text').decode('utf8','ignore')
                else:
                    if kind=='pdf' and count==1:
                        m=re.search(rb'(?m)^Pages:\s+(\d+)',take('pages'))
                        if m:count=min(9999,int(m[1]))
                    if kind=='video':
                        try:dur=float(take('duration').strip())
                        except Exception:pass
                        if not math.isfinite(dur) or dur<0:dur=0
                    if gen!=self.gen:return
                    raw=take('rgb-'+kind,int(max(ww,hh)*1.1))
                    data=s8_rgb_image(raw,ww,hh)
                    if gen==self.gen:
                        self.cache[cache_key]=(data,count,dur)
                        while len(self.cache)>2 or sum(v[0].get_byte_length() for v in self.cache.values())>24*MIB:
                            self.cache.pop(next(iter(self.cache)))
                GLib.idle_add(self.display,gen,meta,data,count,dur)
            except Exception:
                GLib.idle_add(self.display,gen,'',None,0,0)
        threading.Thread(target=worker,daemon=True).start()
    def display(self,gen,meta,data,count,duration):
        if self.closed or gen!=self.gen:return False
        amount=('%d / %d     '%(self.index+1,len(self.list))) if len(self.list)>1 else ''
        self.meta.set_text(amount+meta)
        self.pages=count
        self.presented=(self.p,self.page) if count else None
        if not count:
            self.card('dialog-information-symbolic','暂时无法预览','文件可能过大、已加密或格式不受支持')
            return False
        if self.kind=='folder':
            self.card('folder',self.p.name or '文件系统',('超过 2,000 项' if data>2000 else f'{data} 个可见项目'))
            self.meta.set_text(amount+'文件夹     '+meta.split('·')[-1].strip())
            return False
        if self.kind=='file':
            self.card('text-x-generic',self.p.name,'此类型不支持快速预览')
            return False
        for w in self.main.get_children():w.destroy()
        area=add(self.main,Gtk.ScrolledWindow(),True)
        area.set_policy(Gtk.PolicyType.AUTOMATIC,Gtk.PolicyType.AUTOMATIC)
        if self.kind=='text':
            view=Gtk.TextView()
            view.set_editable(False);view.set_cursor_visible(False)
            view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            view.set_left_margin(40);view.set_top_margin(27)
            view.set_bottom_margin(30);view.set_right_margin(40)
            view.set_pixels_below_lines(6)
            view.get_buffer().set_text(data)
            area.add(view)
            self.meta.set_text(amount+('文本摘录' if self.p.suffix.lower() in ('.docx','.odt','.pptx','.xlsx','.ods','.odp','.rtf') else '内容预览')+'    '+meta)
        else:
            self.image=Gtk.Image.new_from_pixbuf(data)
            self.image.set_halign(Gtk.Align.CENTER);self.image.set_valign(Gtk.Align.CENTER)
            area.add(self.image)
            if self.kind=='pdf':
                self.pageno.set_text('%d / %d'%(self.page,count))
                self.prev.set_sensitive(self.page>1);self.next.set_sensitive(self.page<count)
            if self.kind=='video':
                self.duration=duration
                self.timer.set_text(seconds(self.position)+' / '+seconds(self.duration))
                self.watch.set_sensitive(True)
                self.meta.set_text('静音预览    ·    打开可收听原声')
        area.show_all()
        return False
    def play(self):
        if self.kind!='video' or not self.watch or not self.watch.get_sensitive():return
        if self.playing:
            self.stop()
            self.watch.get_child().set_text('继续播放')
            return
        stop=self.play_stop=threading.Event()
        self.playing=True
        gen=self.gen
        self.watch.get_child().set_text('暂 停')
        width=max(160,min(960,self.w-16,int((self.h-129)*16/9)))//2*2
        height=(width*9//16)//2*2
        start=max(0,int(self.position))
        p=self.p
        def paint(data,t,ready):
            try:
                if self.closed or self.gen!=gen or not self.playing:return False
                pix=GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data),GdkPixbuf.Colorspace.RGB,
                    False,8,width,height,width*3)
                self.image.set_from_pixbuf(pix)
                self.position=t
                self.timer.set_text(seconds(t)+' / '+seconds(self.duration))
                if self.duration:self.seek.set_fraction(min(1,t/self.duration))
            finally:ready.set()
            return False
        def ended(error):
            if gen==self.gen and not self.closed:
                self.playing=False;self.proc=None;self.position=0.
                self.watch.get_child().set_text('重新播放')
                if error:self.meta.set_text('预览已停止，可以用视频播放器打开')
            return False
        def worker():
            frame=0
            proc=None
            try:
                proc=reader(p,'play',width,start+1)
                if self.gen!=gen:return
                self.proc=proc
                last=0
                size=width*height*3
                ready=threading.Event();ready.set()
                while not stop.is_set():
                    data=proc.stdout.read(size)
                    if len(data)<size:break
                    if not frame:last=time.monotonic()
                    if stop.wait(max(0,last+frame/24.-time.monotonic())):break
                    if ready.is_set():
                        ready.clear()
                        GLib.idle_add(paint,data,start+frame/24.,ready)
                    frame+=1
            except (OSError,sp.SubprocessError,ValueError):pass
            finally:
                if proc:
                    if proc.poll() is None:proc.kill()
                    proc.wait()
                    proc.stdout.close()
                GLib.idle_add(ended,not frame)
        threading.Thread(target=worker,daemon=True).start()
def neighbours(paths):
    paths=list(dict.fromkeys(Path(p) for p in paths if os.path.isabs(p)))[:48]
    if len(paths)!=1 or classify(paths[0]) not in ('image','video','text','pdf'):return paths
    one=paths[0]
    try:
        with os.scandir(one.parent) as entries:
            nearby=[Path(f.path) for f in itertools.islice(entries,650) if not f.name.startswith('.') and
                    f.is_file(follow_symlinks=False) and Path(f.name).suffix[1:].lower() in (IMAGES|MOVIES|DOCS|{'pdf'})]
        if one in nearby:
            nearby.sort(key=lambda x:x.name.casefold())
            k=nearby.index(one)
            return nearby[k:]+nearby[:k]
    except OSError:pass
    return paths
if __name__=='__main__' and sys.argv[1:2]==['preview']:
    GLib.set_prgname('s800-quick-look')
    GLib.set_application_name('快速预览')
    css=Gtk.CssProvider();css.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION+20)
    items=neighbours(sys.argv[2:])
    if not items:sys.exit(1)
    ui=QuickLook(items)
    Gtk.main()
