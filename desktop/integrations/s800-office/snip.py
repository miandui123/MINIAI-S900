#!/usr/bin/python3 -IB
"""On-demand Wayland region capture. Pixels stay in memory until Save or Copy."""
import os,sys,math,subprocess as sp,time,fcntl,io,datetime
from pathlib import Path
# The desktop file manager uses X11. Layer shell needs the Wayland backend.
if os.environ.get("WAYLAND_DISPLAY"):os.environ["GDK_BACKEND"]="wayland"
import cairo,gi
gi.require_version('Gtk','3.0')
gi.require_version('GtkLayerShell','0.1')
gi.require_version('PangoCairo','1.0')
from gi.repository import Gtk,Gdk,GdkPixbuf,GLib,GtkLayerShell as Layer,Pango,PangoCairo
from PIL import Image
def notify(title,details):
    sp.Popen(['notify-send','-a','截图','-t','2300','-i','camera-photo',title,details],
             stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
def capture():
    mon=Gdk.Display.get_default().get_monitor(0)
    rect=mon.get_geometry()
    tools=[['grim','-t','ppm','-'],['/opt/m6-accel/bin/m6-printscreen']]
    if rect.width%4:tools.reverse()
    for cmd in tools:
        try:
            data=sp.check_output(cmd,timeout=5,stderr=sp.DEVNULL)
            im=Image.open(io.BytesIO(data)).convert('RGB')
            if im.width<32 or im.height<32:continue
            pix=GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(im.tobytes()),GdkPixbuf.Colorspace.RGB,
                                                False,8,im.width,im.height,3*im.width)
            return pix,Gdk.cairo_surface_create_from_pixbuf(pix,1,None)
        except Exception:continue
    raise OSError('无法读取屏幕')
def bounds(a,b):
    return min(a[0],b[0]),min(a[1],b[1]),abs(a[0]-b[0]),abs(a[1]-b[1])
def rounded(c,x,y,w,h,r):
    c.new_sub_path()
    for px,py,ang in ((x+w-r,y+r,-90),(x+w-r,y+h-r,0),(x+r,y+h-r,90),(x+r,y+r,180)):
        c.arc(px,py,r,ang*math.pi/180,(ang+90)*math.pi/180)
    c.close_path()
def text(c,value,x,y,px=14,color=(1,1,1),bold=False):
    lay=PangoCairo.create_layout(c);lay.set_text(value,-1)
    fd=Pango.FontDescription('Noto Sans CJK SC')
    fd.set_absolute_size(px*Pango.SCALE)
    if bold:fd.set_weight(Pango.Weight.BOLD)
    lay.set_font_description(fd)
    c.set_source_rgb(*color);c.move_to(x,y);PangoCairo.show_layout(c,lay)
def clamp(x,lo,hi):return max(lo,min(x,hi))
class Snip:
    def __init__(self):
        self.pix,self.bg=capture()
        self.iw,self.ih=self.pix.get_width(),self.pix.get_height()
        self.rect=self.drag=self.drawing=self.note=None
        self.done=[];self.tool='arrow';self.ink=0
        self.colors=[('#e43b46',(.90,.12,.19)),('#166aec',(.05,.37,.93)),('#ffb400',(1,.7,.0)),('#ffffff',(1,1,1))]
        self.win=win=Gtk.Window()
        win.set_title('截图与标注')
        win.set_decorated(False)
        Layer.init_for_window(win);Layer.set_namespace(win,'s800-snip')
        Layer.set_layer(win,Layer.Layer.OVERLAY)
        for e in (Layer.Edge.TOP,Layer.Edge.LEFT,Layer.Edge.RIGHT,Layer.Edge.BOTTOM):
            Layer.set_anchor(win,e,True)
        Layer.set_exclusive_zone(win,-1)
        Layer.set_keyboard_mode(win,Layer.KeyboardMode.EXCLUSIVE)
        css=Gtk.CssProvider()
        css.load_from_data(b'''
        #tools{background:#fcfdff;border:1px solid #bfcadd;border-radius:13px;padding:6px;}
        #tools button{background:transparent;border:0;box-shadow:none;text-shadow:none;color:#182338;
           border-radius:7px;min-height:32px;min-width:23px;padding:2px 9px;font-size:14px;}
        #tools button:hover{background:#edf2fb;}
        #tools button.active{background:#dbeaff;color:#074fa9;}
        #tools button:disabled{color:#93a1b3;}
        #tools button.go{background:#1766c7;color:white;padding:2px 15px;font-weight:600;}
        #tools button.go:hover{background:#085ebc;}
        #tools separator{background:#d8dfeb;min-width:1px;margin:6px 4px;}
        #editor{background:#ffffff;color:#172035;border-radius:6px;padding:3px 8px;font-size:16px;}
        ''')
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.overlay=overlay=Gtk.Overlay();win.add(overlay)
        self.canvas=a=Gtk.DrawingArea();a.set_can_focus(True);overlay.add(a)
        a.add_events(Gdk.EventMask.POINTER_MOTION_MASK|Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK)
        a.connect('draw',self.draw)
        a.connect('button-press-event',self.press)
        a.connect('button-release-event',self.release)
        a.connect('motion-notify-event',self.motion)
        a.connect('realize',lambda *_:self.cursor('crosshair'))
        self.entry=Gtk.Entry();self.entry.set_name('editor');self.entry.set_max_length(120);self.entry.set_width_chars(22)
        self.entry.set_placeholder_text('输入文字，回车确认')
        self.entry.connect('activate',lambda *_:self.finish_text())
        self.bar=Gtk.Box(spacing=2);self.bar.set_name('tools')
        self.buttons={}
        for item in [self.bar,self.entry]:
            item.set_halign(Gtk.Align.START);item.set_valign(Gtk.Align.START);overlay.add_overlay(item)
        def add(label,fn,hint=''):
            b=Gtk.Button.new_with_label(label);b.set_can_focus(False)
            b.connect('clicked',lambda *_:fn())
            if hint:b.get_accessible().set_name(hint)
            self.bar.pack_start(b,False,False,0)
            return b
        def sep():self.bar.add(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        for tag,label in [('arrow','箭头'),('rect','矩形'),('pen','画笔'),('text','文字'),('blur','马赛克'),('mask','涂黑')]:
            self.buttons[tag]=add(label,lambda t=tag:self.select(t))
        self.paint=add('●',self.color,'切换颜色');self.color(0)
        sep();self.undoBtn=add('撤销',self.undo,'撤销 Ctrl+Z')
        add('重选',self.reset)
        sep();add('取消',self.quit,'取消 Esc');add('保存',lambda:self.export(True),'保存 Ctrl+S')
        add('复制',lambda:self.export(False),'复制 Ctrl+C').get_style_context().add_class('go')
        self.bar.show_all();self.update()
        win.connect('key-press-event',self.key)
        win.connect('destroy',lambda *_:Gtk.main_quit())
        win.show_all();self.bar.hide();self.entry.hide();a.grab_focus()
        self.last_cursor=''
    def quit(self):self.win.destroy()
    def cursor(self,name):
        w=self.canvas.get_window()
        if w and getattr(self,'last_cursor','')!=name:
            w.set_cursor(Gdk.Cursor.new_from_name(w.get_display(),name));self.last_cursor=name
    def color(self,step=1):
        self.ink=(self.ink+step)%len(self.colors)
        self.paint.get_child().set_markup('<span foreground="'+self.colors[self.ink][0]+'" size="x-large">●</span>')
    def select(self,t):
        self.finish_text();self.tool=t;self.update()
    def update(self):
        for t,b in self.buttons.items():
            ctx=b.get_style_context()
            (ctx.add_class if t==self.tool else ctx.remove_class)('active')
        self.undoBtn.set_sensitive(bool(self.done))
        self.canvas.queue_draw()
    def reset(self):
        self.rect=self.drawing=self.drag=self.note=None
        self.done.clear();self.bar.hide();self.entry.hide()
        self.canvas.grab_focus();self.cursor('crosshair');self.update()
    def undo(self):
        if self.note:self.finish_text(False)
        elif self.done:self.done.pop()
        self.update()
    def finish_text(self,keep=True):
        if self.note is None:return
        value=self.entry.get_text().strip()
        if keep and value:self.done.append(('text',self.colors[self.ink][1],[self.note],value))
        self.note=None;self.entry.hide();self.canvas.grab_focus();self.update()
    def key(self,w,e):
        k=Gdk.keyval_name(e.keyval) or ''
        ctrl=e.state&Gdk.ModifierType.CONTROL_MASK
        if k=='Escape':
            if self.note:self.finish_text(False)
            else:self.quit()
        elif self.note:return False
        elif ctrl and k.lower()=='z':self.undo()
        elif ctrl and k.lower() in ('c','s') and self.rect:self.export(k.lower()=='s')
        elif k in ('Return','KP_Enter'):
            if self.rect:self.export(False)
            else:
                self.rect=(0,0,self.iw,self.ih);self.place();self.update()
        elif k in ('BackSpace','Delete'):self.undo()
        else:return False
        return True
    def place(self):
        x,y,w,h=self.rect;z=self.zoom
        self.bar.set_margin_start(0);self.bar.set_margin_top(0)
        self.bar.show_all()
        _,size=self.bar.get_preferred_size()
        width=max(size.width,1);height=max(48,size.height)
        left=clamp((x+w)/z-width,6,self.w-width-6)
        top=(y+h)/z+11
        if top+height>self.h-5:top=y/z-height-11
        if top<6:top=self.h-height-12
        self.bar.set_margin_start(int(left));self.bar.set_margin_top(int(top))
    def inside(self,p):
        if not self.rect:return False
        x,y,w,h=self.rect
        return x<=p[0]<x+w and y<=p[1]<y+h
    def pos(self,e):
        return (clamp(round(e.x*self.zoom),0,self.iw),clamp(round(e.y*self.zoom),0,self.ih))
    def edge(self,p):
        if not self.rect:return ''
        x,y,w,h=self.rect
        d=6*self.zoom
        if not(x-d<=p[0]<=x+w+d and y-d<=p[1]<=y+h+d):return ''
        return (('n' if abs(p[1]-y)<=d else 's' if abs(p[1]-y-h)<=d else '')+
                ('w' if abs(p[0]-x)<=d else 'e' if abs(p[0]-x-w)<=d else ''))
    def press(self,a,e):
        if e.button==3:self.quit();return True
        if e.button!=1:return False
        p=self.pos(e)
        if self.note:self.finish_text();return True
        if self.rect and e.type==Gdk.EventType._2BUTTON_PRESS and self.inside(p):
            self.drawing=None;self.export(False);return True
        if not self.rect:
            self.drag=('select',p);self.rect=(p[0],p[1],0,0)
        elif self.edge(p):
            self.drag=(self.edge(p),self.rect);self.bar.hide()
        elif not self.inside(p):
            self.drag=('move',p,self.rect);self.bar.hide()
        elif self.tool=='text':
            self.note=p;self.entry.set_text('')
            self.entry.set_margin_start(int(clamp(e.x,8,self.w-318)))
            self.entry.set_margin_top(int(clamp(e.y,8,self.h-60)))
            self.entry.show();self.entry.grab_focus()
        else:
            self.drawing=(self.tool,self.colors[self.ink][1],[p,p],None)
            self.bar.hide()
        a.queue_draw();return True
    def motion(self,a,e):
        p=self.pos(e)
        if self.drag:
            mode,orig,*coords=self.drag
            if mode=='select':self.rect=bounds(orig,p)
            elif mode=='move':
                x,y,w,h=coords[0]
                self.rect=(clamp(x+p[0]-orig[0],0,self.iw-w),clamp(y+p[1]-orig[1],0,self.ih-h),w,h)
            else:
                x,y,w,h=orig;xx=x+w;yy=y+h
                if 'w' in mode:x=min(p[0],xx-8)
                if 'n' in mode:y=min(p[1],yy-8)
                if 'e' in mode:xx=max(p[0],x+8)
                if 's' in mode:yy=max(p[1],y+8)
                self.rect=x,y,xx-x,yy-y
        elif self.drawing:
            t,_,pts,_=self.drawing
            x,y,w,h=self.rect
            p=clamp(p[0],x,x+w),clamp(p[1],y,y+h)
            if t=='pen':
                if p!=pts[-1]:pts.append(p)
            else:pts[-1]=p
        else:
            edge=self.edge(p)
            self.cursor(edge+'-resize' if edge else 'move' if self.rect and not self.inside(p) else 'text' if self.rect and self.tool=='text' else 'crosshair')
            return True
        a.queue_draw();return True
    def release(self,a,e):
        if e.button!=1 or not (self.drag or self.drawing):return False
        self.motion(a,e)
        if self.drawing:
            t,_,pts,_=self.drawing
            if len(pts)>2 or math.dist(pts[0],pts[-1])>=3:self.done.append(self.drawing)
            self.drawing=None
        if self.drag and self.drag[0]=='move':
            orig=self.drag[-1]
            dx=self.rect[0]-orig[0];dy=self.rect[1]-orig[1]
            self.done=[(t,k,[(x+dx,y+dy) for x,y in pts],s) for t,k,pts,s in self.done]
        self.drag=None
        if min(self.rect[2:])<8:self.reset()
        else:self.place();self.update()
        return True
    def paint_items(self,c):
        x,y,w,h=self.rect
        c.save();c.rectangle(x,y,w,h);c.clip();c.set_line_cap(cairo.LINE_CAP_ROUND);c.set_line_join(cairo.LINE_JOIN_ROUND)
        for tool,stroke,pts,caption in self.done+([self.drawing] if self.drawing else []):
            c.new_path();c.set_line_width(3*self.zoom);c.set_source_rgb(*stroke)
            a,b=pts[0],pts[-1]
            if tool=='text':
                text(c,caption,a[0],a[1],19*self.zoom,stroke,True)
            elif tool=='pen':
                c.move_to(*a)
                for p in pts[1:]:c.line_to(*p)
                c.stroke()
            elif tool=='arrow':
                length=math.dist(a,b)
                if length<2:continue
                angle=math.atan2(b[1]-a[1],b[0]-a[0]);r=min(18*self.zoom,length*.5)
                c.move_to(*a);c.line_to(b[0]-math.cos(angle)*r*.6,b[1]-math.sin(angle)*r*.6);c.stroke()
                c.move_to(*b)
                for theta in (angle-.47,angle+.47):c.line_to(b[0]-r*math.cos(theta),b[1]-r*math.sin(theta))
                c.close_path();c.fill()
            elif tool in ('rect','mask','blur'):
                l,t,r,d=bounds(a,b)
                if not r or not d:continue
                if tool=='mask':
                    c.set_source_rgb(.035,.05,.08);c.rectangle(l,t,r,d);c.fill()
                elif tool=='rect':
                    c.rectangle(l,t,r,d);c.stroke()
                else:
                    block=max(8,round(12*self.zoom))
                    clip=self.pix.new_subpixbuf(l,t,r,d)
                    small=clip.scale_simple(max(1,r//block),max(1,d//block),GdkPixbuf.InterpType.BILINEAR)
                    c.save();c.translate(l,t);c.rectangle(0,0,r,d);c.clip()
                    c.scale(r/small.get_width(),d/small.get_height())
                    Gdk.cairo_set_source_pixbuf(c,small,0,0);c.get_source().set_filter(cairo.FILTER_NEAREST)
                    c.paint();c.restore()
        c.restore()
    def draw(self,a,c):
        self.w,self.h=a.get_allocated_width(),a.get_allocated_height()
        self.zoom=self.iw/max(self.w,1)
        c.save();c.scale(1/self.zoom,1/self.zoom);c.set_source_surface(self.bg);c.paint()
        c.set_source_rgba(.02,.04,.09,.46)
        if self.rect:
            x,y,w,h=self.rect
            c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD);c.rectangle(0,0,self.iw,self.ih);c.rectangle(x,y,w,h);c.fill()
            self.paint_items(c);c.restore()
            z=self.zoom;u,v=x/z,y/z;rw,rh=w/z,h/z
            c.set_source_rgb(.2,.61,1);c.set_line_width(1.7);c.rectangle(u-.5,v-.5,rw+1,rh+1);c.stroke()
            if not self.drawing:
                for xx,yy in ((u,v),(u+rw,v),(u,v+rh),(u+rw,v+rh),(u+rw/2,v),(u+rw/2,v+rh),(u,v+rh/2),(u+rw,v+rh/2)):
                    c.arc(xx,yy,4,0,2*math.pi);c.set_source_rgb(1,1,1);c.fill_preserve();c.set_source_rgb(.06,.4,.83);c.set_line_width(1.4);c.stroke()
            if self.drag or v>=35:
                xx,yy=clamp(u,4,self.w-125),max(3,v-34)
                rounded(c,xx,yy,117,26,7);c.set_source_rgba(.035,.07,.14,.9);c.fill()
                text(c,f'{w} × {h}',xx+10,yy+3,13)
        else:
            c.paint();c.restore()
            xx=(self.w-378)/2
            rounded(c,xx,27,378,48,14);c.set_source_rgba(.04,.075,.14,.94);c.fill()
            text(c,'拖动选取区域',xx+22,39,16,(1,1,1),True)
            text(c,'Enter  全屏       Esc  取消',xx+168,41,14,(.84,.91,1))
        return True
    def export(self,save):
        if not self.rect or self.drag:return
        self.finish_text()
        x,y,w,h=self.rect
        surface=cairo.ImageSurface(cairo.FORMAT_RGB24,w,h)
        c=cairo.Context(surface);c.translate(-x,-y);c.set_source_surface(self.bg);c.paint();self.paint_items(c)
        try:
            if save:
                folder=Path.home()/'图片/截图';folder.mkdir(mode=0o700,exist_ok=True,parents=True)
                out=folder/('截图-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.png')
                with out.open('xb') as f:surface.write_to_png(f)
                notify('截图已保存','图片 / 截图 / '+out.name)
            else:
                buf=io.BytesIO();surface.write_to_png(buf)
                sp.run(['wl-copy','-t','image/png'],input=buf.getvalue(),check=True,timeout=4,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
                notify('截图已复制','按 Ctrl + V 粘贴到聊天或文档')
        except (OSError,sp.SubprocessError,cairo.Error):
            notify('截图未导出','可以重新选择保存或复制。');return
        self.quit()
def main():
    os.umask(0o077)
    if os.getuid()!=1000 or not os.environ.get('WAYLAND_DISPLAY'):return 2
    GLib.set_prgname('s800-snip')
    lock=Path(os.environ['XDG_RUNTIME_DIR'])/'s800-snip.lock'
    with lock.open('a') as f:
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        try:window=Snip()
        except OSError:notify('无法截图','请等待显示器就绪后重试。');return 1
        Gtk.main()
if __name__=='__main__':sys.exit(main())
