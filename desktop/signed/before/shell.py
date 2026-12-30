#!/usr/bin/python3
"""S800 desktop shell for Labwc / Wayland. Run as the unprivileged desktop user."""
import os, sys, time, subprocess as sp, re, calendar, datetime, signal, json, tempfile, shutil, logging
from pathlib import Path
from contextlib import contextmanager
from collections import OrderedDict
from functools import lru_cache
# Use the desktop's Simplified Chinese file descriptions in newly launched applications.
local_share='/opt/m6-accel/zh-share'
if Path(local_share,'mime').is_dir() and os.environ.get('LANG','').startswith('zh_CN'):
    os.environ['LANGUAGE']='zh_CN:zh-Hans-CN:zh'
    data_dirs=os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
    if local_share not in data_dirs.split(':'):os.environ['XDG_DATA_DIRS']=local_share+':'+data_dirs
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
gi.require_version("Libxfce4windowing", "0.0")
gi.require_version("GioUnix", "2.0")
from gi.repository import (Gtk, Gdk, Gio, GioUnix, GLib, GLibUnix, GdkPixbuf, Pango,
                           GtkLayerShell as LS, Libxfce4windowing as Xfw)
UI = Path('/opt/m6-shell')
ICONS = UI/'icons'
HOME = Path.home()
RUN = Path(os.environ['XDG_RUNTIME_DIR'])
CONF = HOME/'.config/m6-shell.json'
TEST = HOME.name == 'm6-ui-preview' and RUN.parent == HOME
SOUND_ENABLED = not TEST or (RUN.parent.parent.parent==Path('/tmp') and
    RUN.parent.parent.name.startswith('s800-qa.') and
    os.environ.get('PULSE_SERVER')=='unix:'+str(RUN/'pulse/native') and (RUN/'pulse/native').is_socket())
DESKTOP = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP) or HOME/'桌面')
DEVNULL=sp.DEVNULL
D=Gtk.Orientation.VERTICAL
A=Gtk.Align
EDGE=LS.Edge
T=Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
LUCIPATH='http://127.0.0.1/cgi-bin/luci/'
"""UI state, search and local file rules shared by the S800 panel and its tests."""
from pathlib import Path
import os
import re
import stat
import time
import unicodedata
from collections import deque

PRODUCT = 'S800'
WEB_NAME = PRODUCT + ' 浏览器'
START_DEFAULT = ('files','browser','workbuddy','notes','settings','router',
                 'photos','player','calc','terminal','sogou','taskmgr')
TASK_DEFAULT = ('files','browser','workbuddy','notes','router')
PLACES = ('downloads','documents','pictures','desktop','home','trash')
START_SETTINGS = {'settings','graphics','personal','taskbar','startsettings','network',
                  'defaults','display','sound','keys','about'}
FOLDER_KEYS = set(PLACES) | {'computer','music','videos','recent'}
PREFS = dict(accent='#096aca',position='center',bar=52,search=True,motion=True,
             pinned=list(TASK_DEFAULT),startPins=list(START_DEFAULT),showDate=True,
             taskView=True,searchIcon=False,showPlaces=True,showRecent=False,
             showDesktop=True,localFiles=True,m6browser=True)

def clean_ids(items, default):
    if not isinstance(items,list):
        return list(default)
    return list(dict.fromkeys(i for i in items if isinstance(i,str)
                            and 0 < len(i) <= 300 and not any(c in i for c in '\n\r\0')))[:256]

def preferences(raw):
    # Preserve existing pin order, unknown options and explicit empty lists.
    if not isinstance(raw,dict):
        raw={}
    prefs={**PREFS,**raw}
    for name,default in PREFS.items():
        if type(default) is bool and type(prefs[name]) is not bool:
            prefs[name]=default
    prefs['pinned']=clean_ids(prefs['pinned'],TASK_DEFAULT)
    prefs['startPins']=clean_ids(prefs['startPins'],START_DEFAULT)
    if prefs['position'] not in ('center','left'):prefs['position']='center'
    if prefs['bar'] not in (48,52):prefs['bar']=52
    if not isinstance(prefs['accent'],str) or not re.fullmatch('#[0-9a-fA-F]{6}',prefs['accent']):
        prefs['accent']=PREFS['accent']
    return prefs

def moved(order,key,dest):
    """Place key in the slot formerly occupied by dest, leaving other items stable."""
    result=list(order)
    if key!=dest and key in result and dest in result:
        target=result.index(dest)
        result.remove(key)
        result.insert(target,key)
    return result

def fold_text(text):
    return ' '.join(unicodedata.normalize('NFKC',text).casefold().split())

def app_rank(q,parts,key,name,words):
    if not q:return 0
    if not all(t in words for t in parts):return 3
    if key=='graphics' and q in {'gpu','cpu','硬件加速','性能','显卡','性能监控','vpu'}:return -2
    if key=='browser' and q in {'浏览器','上网','网页','liulanqi','s800','m6','browser'}:return -2
    if key=='taskbar' and q in {'任务栏','renwulan','taskbar'}:return -2
    if key=='defaults' and q in {'默认','默认应用','默认浏览器','moren'}:return -2
    if name==q or q==key.casefold():return -1
    if name.startswith(q):return 0
    if q in name:return 1
    return 2

# Only names in the standard user folders. Do not crawl network locations,
# dot-files, application profiles, symlinks or removable volumes.
LIBRARIES=('桌面','文档','下载','图片','音乐','视频')
SKIP_EXT={'.desktop','.exe','.appimage','.sh','.command','.bat','.cmd','.lnk',
          '.com','.ps1','.url','.vbs','.msi','.scr','.run','.pif','.jar'}
FILE_GLYPHS={
    'writer':'doc docx docm odt rtf', 'table':'xls xlsx ods csv tsv',
    'slides':'ppt pptx odp', 'pdf':'pdf', 'doc':'txt log md ini',
    'archive':'zip rar gz tgz 7z tar bz2 xz', 'vector':'svg svgz',
    'image':'bmp png jpg jpeg webp gif avif heic tif tiff',
    'music':'mp3 m4a aac ogg flac wav opus', 'video':'mp4 webm mkv mov avi flv m4v ts',
    'code':'py css cpp c js tsx h rs go yaml xml', 'config':'json toml conf',
    'html':'htm html',
}
FILE_ICONS={'.'+ext:key for key,names in FILE_GLYPHS.items() for ext in names.split()}
OPEN_TYPES={'.txt','.md','.log','.png','.jpg','.jpeg','.webp','.bmp','.gif',
            '.mp4','.webm','.mkv','.mov','.avi','.m4v','.mp3','.wav','.flac','.ogg'}

def valid_name(name):
    return (bool(name) and not name.startswith('.') and not name.endswith('~')
            and not any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in name))

def eligible_path(home,path):
    try:
        rel=path.relative_to(home)
        if len(rel.parts)<2 or rel.parts[0] not in LIBRARIES or not all(
                part!='..' and valid_name(part) for part in rel.parts):
            return False
        dev=home.stat().st_dev
        node=home
        for part in rel.parts:
            node/=part
            st=node.lstat()
            if st.st_dev!=dev or stat.S_ISLNK(st.st_mode):return False
        if stat.S_ISDIR(st.st_mode):return True
        return (stat.S_ISREG(st.st_mode) and not st.st_mode&0o111
                and path.suffix.casefold() not in SKIP_EXT)
    except (OSError,ValueError):
        return False

def file_icon(path,folder):
    return 'files' if folder else FILE_ICONS.get(path.suffix.casefold(),'doc')

def local_matches(home,query,limit=8,cancelled=lambda:False,budget=.18,kind='all'):
    query=fold_text(query)
    if not query:return []
    parts=query.split()
    end=time.monotonic()+budget
    matches=[]
    dev=home.stat().st_dev
    queue=deque((home/d,0) for d in LIBRARIES)
    checked=0
    while queue and checked<5000 and not cancelled() and time.monotonic()<end:
        d,level=queue.popleft()
        try:
            st=d.lstat()
            if not stat.S_ISDIR(st.st_mode) or st.st_dev!=dev:continue
            with os.scandir(d) as entries:
                for e in entries:
                    checked+=1
                    if checked>5000 or (checked%32==0 and (cancelled() or time.monotonic()>=end)):break
                    if not valid_name(e.name) or e.is_symlink():continue
                    folder=e.is_dir(follow_symlinks=False)
                    if folder and level<2:queue.append((Path(e.path),level+1))
                    if kind not in ('all','folder' if folder else 'file'):continue
                    name=fold_text(e.name)
                    if not all(t in name for t in parts):continue
                    path=Path(e.path)
                    if eligible_path(home,path):
                        matches.append((0 if name==query else 1 if name.startswith(query) else 2,
                            -e.stat(follow_symlinks=False).st_mtime_ns,name,path,folder))
                        if len(matches)>=110:break
        except OSError:continue
        if len(matches)>=110:break
    return [(p,folder) for _,_,_,p,folder in sorted(matches)[:limit]]

"""StatusNotifier watcher for this desktop's session bus. Never run commands supplied by icons."""
import re
from gi.repository import Gio, GLib

class TrayBroker:
    watcher='org.kde.StatusNotifierWatcher'
    obj='/StatusNotifierWatcher'
    sni='org.kde.StatusNotifierItem'
    dbus_menu='com.canonical.dbusmenu'
    dbus='org.freedesktop.DBus'
    xml="""<node><interface name="org.kde.StatusNotifierWatcher">
    <method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
    <method name="RegisterStatusNotifierHost"><arg type="s" direction="in"/></method>
    <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
    <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
    <property name="ProtocolVersion" type="i" access="read"/>
    <signal name="StatusNotifierItemRegistered"><arg type="s"/></signal>
    <signal name="StatusNotifierItemUnregistered"><arg type="s"/></signal>
    <signal name="StatusNotifierHostRegistered"/>
    </interface></node>"""
    def __init__(self,changed):
        self.items={}
        self.pending=set()
        self.changed=changed
        self.bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        self.spec=Gio.DBusNodeInfo.new_for_xml(self.xml)
        self.registration=self.bus.register_object(self.obj,self.spec.interfaces[0],
                                                  self.method,self.prop,None)
        self.subs=[self.bus.signal_subscribe(self.dbus,self.dbus,'NameOwnerChanged',
                         '/org/freedesktop/DBus',None,Gio.DBusSignalFlags.NONE,self.owner_event),
                   self.bus.signal_subscribe(None,self.sni,None,None,None,Gio.DBusSignalFlags.NONE,self.item_event)]
        # Do not replace a host that another session component already owns.
        self.owner=Gio.bus_own_name_on_connection(self.bus,self.watcher,
                       Gio.BusNameOwnerFlags.DO_NOT_QUEUE,self.acquired,None)
    def acquired(self,*_):
        self.bus.emit_signal(None,self.obj,self.watcher,'StatusNotifierHostRegistered',None)
    def release(self):
        for ident in self.subs:self.bus.signal_unsubscribe(ident)
        self.bus.unregister_object(self.registration)
        Gio.bus_unown_name(self.owner)
        self.items.clear()
    def prop(self,conn,sender,path,interface,name):
        if name=='RegisteredStatusNotifierItems':return GLib.Variant('as',list(self.items))
        if name=='IsStatusNotifierHostRegistered':return GLib.Variant('b',True)
        if name=='ProtocolVersion':return GLib.Variant('i',0)
    def announce(self,event,key):
        self.bus.emit_signal(None,self.obj,self.watcher,event,GLib.Variant('(s)',(key,)))
        props={'RegisteredStatusNotifierItems':GLib.Variant('as',list(self.items))}
        self.bus.emit_signal(None,self.obj,'org.freedesktop.DBus.Properties','PropertiesChanged',
                             GLib.Variant('(sa{sv}as)',(self.watcher,props,[])))
        self.changed()
    def method(self,conn,sender,path,interface,name,args,inv):
        if name=='RegisterStatusNotifierHost':
            inv.return_value(None)
            return
        requested=args.unpack()[0]
        if requested.startswith('/'):
            obj=requested
        else:
            obj='/StatusNotifierItem'
            try:
                owner=conn.call_sync(self.dbus,'/org/freedesktop/DBus',self.dbus,'GetNameOwner',
                    GLib.Variant('(s)',(requested,)),GLib.VariantType.new('(s)'),
                    Gio.DBusCallFlags.NO_AUTO_START,400,None).unpack()[0]
            except GLib.Error:owner=None
            if sender!=owner:
                inv.return_dbus_error('org.freedesktop.DBus.Error.InvalidArgs','Unknown session owner')
                return
        if not GLib.Variant.is_object_path(obj) or len(obj)>512 or len(self.items)>=48:
            inv.return_dbus_error('org.freedesktop.DBus.Error.InvalidArgs','Invalid tray object')
            return
        key=sender+obj
        inv.return_value(None)
        if key not in self.items:
            self.items[key]={'owner':sender,'obj':obj,'props':{},'ready':False}
            self.announce('StatusNotifierItemRegistered',key)
        self.refresh(key)
    def owner_event(self,conn,sender,path,interface,event,args):
        name,old,new=args.unpack()
        if not new and name.startswith(':'):
            for key in list(self.items):
                if self.items[key]['owner']==name:
                    self.items.pop(key)
                    self.announce('StatusNotifierItemUnregistered',key)
    def item_event(self,conn,sender,path,interface,event,args):
        key=sender+path
        if key not in self.items or key in self.pending:return
        self.pending.add(key)
        def deferred():
            self.pending.discard(key)
            self.refresh(key)
            return GLib.SOURCE_REMOVE
        GLib.timeout_add(100,deferred)
    def request(self,key,obj,iface,method,params,done):
        item=self.items.get(key)
        if not item:return
        def finish(conn,task,*_):
            try:reply=conn.call_finish(task)
            except GLib.Error:reply=None
            if self.items.get(key) is item:done(reply)
        self.bus.call(item['owner'],obj,iface,method,params,None,
                      Gio.DBusCallFlags.NO_AUTO_START,1450,None,finish,None)
    def refresh(self,key):
        if key not in self.items:return
        def ready(reply):
            if reply is None or reply.get_size()>4194304 or reply.get_type_string()!='(a{sv})':return
            # Only unpack simple properties. Avoid deserialising a multi-megabyte
            # pixmap or accepting an arbitrary path supplied by a sandboxed app.
            props={}
            d=reply.get_child_value(0)
            for prop,kind in [('Id','s'),('IconName','s'),('Title','s'),('Status','s'),('Menu','o'),('ItemIsMenu','b')]:
                v=d.lookup_value(prop,GLib.VariantType.new(kind))
                if v is not None and v.get_size()<=1024:props[prop]=v.unpack()
            tip=d.lookup_value('ToolTip',GLib.VariantType.new('(sa(iiay)ss)'))
            if tip is not None and (not props.get('Title') or props['Title'].startswith('chrome_status_icon_')):
                text=tip.get_child_value(2).get_string().strip()
                if text:props['Title']=text[:80]
            pix=d.lookup_value('IconPixmap',GLib.VariantType.new('a(iiay)'))
            if pix is not None:
                best=4096
                for i in range(min(pix.n_children(),12)):
                    p=pix.get_child_value(i)
                    w,h=p.get_child_value(0).get_int32(),p.get_child_value(1).get_int32()
                    if 1<=w<=256 and w==h and abs(40-w)<best:
                        data=p.get_child_value(2).get_data_as_bytes().get_data()
                        if len(data)!=4*w*h:continue
                        props['pixels']=(w,data)
                        best=abs(40-w)
            app=self.items[key]
            app['ready']=True
            if app['props']!=props:
                app['props']=props
                self.changed()
        self.request(key,self.items[key]['obj'],'org.freedesktop.DBus.Properties','GetAll',
                     GLib.Variant('(s)',(self.sni,)),ready)
    def visible(self):
        return [(key,row['props']) for key,row in self.items.items()
                if row['ready'] and row['props'].get('Status')!='Passive']
    def activate(self,key,done):
        if key in self.items:
            self.request(key,self.items[key]['obj'],self.sni,'Activate',
                         GLib.Variant('(ii)',(0,0)),lambda r:done(r is not None))
    def menu(self,key,index,done):
        if key not in self.items:return
        path=self.items[key]['props'].get('Menu')
        if not path or path in ('/','/NO_DBUSMENU'):
            done([]);return
        def got(reply):
            items=[]
            if reply and reply.get_size()<=131072 and reply.get_type_string()=='(u(ia{sv}av))':
                children=reply.unpack()[1][2]
                for node in children[:64]:
                    if not isinstance(node,(list,tuple)) or len(node)!=3:continue
                    ident,attrs,sub=node
                    if not isinstance(ident,int) or not isinstance(attrs,dict) or not attrs.get('visible',True):continue
                    if attrs.get('type')=='separator':
                        if items and items[-1]:items.append(None)
                        continue
                    text=attrs.get('label')
                    if not isinstance(text,str) or not text.strip():continue
                    text=re.sub('_(.)',r'\1',text).strip()[:120]
                    items.append((ident,text,attrs.get('enabled',True),
                                  bool(sub) or attrs.get('children-display')=='submenu',
                                  attrs.get('toggle-state')==1))
            done(items)
        def fetch(*_):
            names=['label','type','enabled','visible','children-display','toggle-state']
            self.request(key,path,self.dbus_menu,'GetLayout',GLib.Variant('(iias)',(index,1,names)),got)
        self.request(key,path,self.dbus_menu,'AboutToShow',GLib.Variant('(i)',(index,)),fetch)
    def clicked(self,key,ident,stamp):
        if key not in self.items:return
        path=self.items[key]['props'].get('Menu')
        if not path:return
        self.request(key,path,self.dbus_menu,'Event',GLib.Variant('(isvu)',
                     (ident,'clicked',GLib.Variant('s',''),stamp&0xffffffff)),lambda _:None)

"""The S800 shell bundles this mixin. There is no extra service or file index."""
class ComputerView:
    computer=None
    def show_computer(self):
        if self.computer:
            self.computer.present()
            wins=self.groups.get('computer',[])
            if wins:self.focus(wins[0])
            self.update_drives()
            return
        w=self.computer=Gtk.ApplicationWindow(application=self,title='此电脑')
        w.set_icon(pix('monitor',48))
        width,height=self.monitor_size()
        w.set_default_size(min(902,width-44),min(492,height-112))
        w.set_size_request(min(595,width-40),min(336,height-112))
        body=box('pc',v=True)
        w.add(body)
        head=pack(body,box('pchead',gap=10))
        pack(head,icon('monitor',35))
        pack(head,label('此电脑','device-name'))
        end(head,btn(icon('refresh',18),self.update_drives,'backbutton','刷新  (F5)'))
        end(head,btn('系统属性',lambda:self.show_settings('about'),'secondary'))
        scroll=pack(body,Gtk.ScrolledWindow(),True)
        scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        content=box('pcbody',v=True,gap=9)
        scroll.add(content)
        pack(content,label('文件夹','strong'))
        grid=pack(content,Gtk.Grid(column_spacing=10,row_spacing=10,column_homogeneous=True))
        folders=[('desktop','桌面','desktop'),('downloads','下载','folder-download'),
                 ('documents','文档','folder-doc'),('pictures','图片','photos'),
                 ('music','音乐','folder-music'),('videos','视频','player')]
        for i,(key,title,symbol) in enumerate(folders):
            line=box(gap=13)
            pack(line,icon(symbol,42))
            pack(line,label(title,limit=6),True)
            button=btn(line,lambda k=key:self.launch(k),'pcentry')
            grid.attach(button,i%3,i//3,1,1)
        disks=pack(content,box('pclabel',gap=8))
        pack(disks,label('设备和驱动器','strong'))
        end(disks,btn(row(None,'所有设备','@right',limit=8),
            lambda:run('thunar','--window','computer:///'),'pcmore'))
        self.drive_list=pack(content,box(v=True,gap=9))
        foot=pack(body,box('pcfoot',gap=8))
        for key in ('home','recent','trash'):
            title,symbol=self.apps[key][:2]
            pack(foot,btn(row(symbol,title,size=19,limit=14),lambda k=key:self.launch(k),'pcmore'))
        self.volumes=Gio.VolumeMonitor.get()
        self.drive_hooks=[self.volumes.connect(signal,lambda *_:self.update_drives())
                          for signal in ('mount-added','mount-removed','mount-changed')]
        def closed(*_):
            for hook in self.drive_hooks:self.volumes.disconnect(hook)
            self.volumes=self.computer=self.drive_list=None
            self.drive_token=None
        def handle(_,event):
            if event.keyval==Gdk.KEY_F5:self.update_drives();return True
            if event.keyval in (Gdk.KEY_w,Gdk.KEY_W) and event.state&Gdk.ModifierType.CONTROL_MASK:
                w.destroy();return True
            if event.keyval in (Gdk.KEY_Return,Gdk.KEY_KP_Enter) and event.state&Gdk.ModifierType.MOD1_MASK:
                self.show_settings('about');return True
            return False
        w.connect('destroy',closed)
        w.connect('key-press-event',handle)
        self.update_drives()
        # labwc reads the Wayland app ID at first map to select the title icon.
        previous=GLib.get_prgname()
        try:
            GLib.set_prgname('m6-computer')
            w.show_all()
            w.present()
        finally:GLib.set_prgname(previous)
    def update_drives(self):
        if not self.computer:return
        self.drive_token=token=object()
        target=self.drive_list
        clear(target)
        # Never auto-mount or inspect remote URI contents. GTK handles mount changes.
        drives=[('本地磁盘','disk','/',Path('/home') if TEST else HOME)]
        for item in self.volumes.get_mounts():
            if item.is_shadowed():continue
            root=item.get_root()
            if not root.is_native():continue
            path=root.get_path()
            if not path or path in ('/','/home',str(HOME)):continue
            if not any(path.startswith(base+'/') for base in ('/mnt','/media','/run/media')):continue
            drives.append((item.get_name(),'usb',path,Path(path)))
        for title,symbol,dest,path in drives:
            line=box(gap=17)
            pack(line,icon(symbol,48))
            txt=pack(line,box(v=True,gap=6),True)
            pack(txt,label(title,limit=32))
            bar=pack(txt,Gtk.ProgressBar())
            desc=pack(txt,label('正在读取可用空间…','muted',limit=38))
            end(line,icon('right',16))
            pack(target,btn(line,lambda loc=dest:run('thunar','--window',loc),'pcentry'))
            def usage(p=path):
                try:return shutil.disk_usage(p)
                except OSError:return None
            def render(data,b=bar,d=desc):
                if self.drive_token is not token:return
                if not data or data.total<=0:
                    b.hide();d.set_text('打开文件夹');return
                remain=min(1,max(0,data.free/data.total))
                b.set_fraction(1-remain)
                mark(b,'lowspace',remain<.1)
                unit='GB' if data.total>=2**30 else 'MB'
                n=2**30 if unit=='GB' else 2**20
                d.set_text(f'{data.free/n:.1f} {unit} 可用，共 {data.total/n:.1f} {unit}')
            self.async_io(usage,render)
        target.show_all()

S800_CSS = '.bar .viewbtn { min-width:40px; margin:1px 0; }\n.bar .moving, .tile.moving { opacity:.55; background-color:alpha(@ACCENT@,.2); }\n.bar .drophere, .tile.drophere { background:alpha(@ACCENT@,.12); box-shadow:inset 3px 0 @ACCENT@; }\n.bar .dropright, .tile.dropright { background:alpha(@ACCENT@,.12); box-shadow:inset -3px 0 @ACCENT@; }\n.taskmenu { padding:5px; }\n.taskmenu .listbtn { padding:5px 10px; min-height:27px; }\n.taskmenu separator { background:#dbe1e8; min-height:1px; margin:4px 2px; }\n.taskmenu .m6label {font-size:10.5pt;}\n.pagebtn {min-height:29px;min-width:25px;}\n.contextcard {background:#f8fafc; border:1px solid #d0d7e0; color:#1b2431; border-radius:9px; padding:5px; box-shadow:0 3px 9px alpha(#172f49,.18);}\n.contextcard .listbtn {border:none;padding:0 13px;min-height:38px;border-radius:5px;color:#1b2431;}\n.contextcard .listbtn:hover {background:alpha(@ACCENT@,.09);}\n.contextcard separator {min-height:1px;background:#dce1ea;margin:4px 0;}\n.searchtab {min-height:31px;padding:0 13px;background:#fff;border:1px solid #dae2ec;border-radius:18px;}\n.searchtab.selected {background:@ACCENT@;border-color:@ACCENT@;}\n.searchtab.selected label {color:white;}\n.results row {padding:9px 13px;}\n.results row .muted {font-size:9.5pt;}\n.sidebar {padding:16px 12px;}\n.account {padding:5px 9px 7px;}\n.account .strong {font-size:12pt;}\n.findsetting {margin:7px 2px 12px;border-radius:6px;box-shadow:none;background:#fff;color:#192532;border:1px solid #d5deea;border-bottom:1px solid #929faf;padding:0 9px;min-height:34px;}\n.findsetting:focus {border-bottom:2px solid @ACCENT@;}\n.findsetting image {color:#42546a;}\n.control scrolledwindow, .control viewport {border:0;box-shadow:none;}\n.control .nav {min-height:40px;}\n.control .nav.selected {background:alpha(@ACCENT@,.085);box-shadow:inset 3px 0 @ACCENT@;}\n.nav:focus {outline:0;}\n.titleband {padding:19px 25px 12px 21px;}\n.backbutton {min-height:34px;min-width:34px;}\n.backbutton:disabled {opacity:.34;}\n.detail {padding:2px 29px 25px 25px;}\n.page-title {margin:0;}\n.device-name {font-size:13pt;font-weight:600;}\n.machine {padding:7px 5px 12px;}\n.optionbtn.chosen {background:#e9f2fc;box-shadow:inset 3px 0 @ACCENT@;}\n.facts {padding:2px 17px;background:white;border-radius:8px;border:1px solid #dfe5ed;}\n.fact {padding:9px 0;min-height:22px;}\n.facts separator {background:#e8edf3;min-height:1px;}\n.statusok {color:#096447;background:#def3e9;border-radius:14px;padding:5px 12px;font-size:9.5pt;}\n.control .hint {font-size:10pt; margin:2px 4px 7px;color:#556578;}\n.control .secondary {min-height:23px;}\n.control .option {min-height:33px; padding:11px 16px;}\n.control combobox button.combo {background:white;box-shadow:0 1px 1px alpha(#233f52,.06);border-radius:6px;border:1px solid #d4dee8;padding:3px 10px;}\n.control combobox button.combo:hover {background:#f8fafc;}\n.sounditems {padding:0 12px;}\n.soundrow {padding:9px 14px;}\n.sounddevice.selected {background:alpha(@ACCENT@,.1);box-shadow:inset 3px 0 @ACCENT@;}\n.soundhead {padding:14px 15px 2px;}\n.quickkey.connected {background:alpha(@ACCENT@,.19);border-color:alpha(@ACCENT@,.53);}\n.notifyhead {padding:13px 16px 5px 11px;}\n.notifyhead .secondary {min-height:21px;}\n.notificationlist {padding:1px 12px 8px;}\n.notifyrow {padding:8px 15px 11px;background:white;border:1px solid #dde6f1;border-radius:9px;}\n.noticex {min-height:22px;min-width:23px;}\n.newnote {color:@ACCENT@;font-size:9pt;}\n.noevents {padding:10px 4px;}\n.newcal {padding:10px 18px 17px;}\n.newcal .strong {margin-left:9px;}\n.newcal .caldate {border-radius:21px;}\n.newcal .caldate.dim label {color:#8491a3;}\n.newcal .caldate.today {background:@ACCENT@;}\n.newcal .caldate.today label {color:white;}\n.newcal .caldate.selectedday {box-shadow:inset 0 0 0 1.5px @ACCENT@;}\n.bar .trayopen {min-width:28px;margin:1px 0;}\n.traygrid {padding:9px;}\n.trayitem {min-width:40px;min-height:40px;}\n.trayopen.attention,.trayitem.attention {background:alpha(#eb9800,.27);}\n.traytitle {padding:1px 7px;}\n.traymenu {padding:6px;}\n.pc, .pc viewport { background:#f7f9fc; color:#202c3b; }\n.pchead { background:#f2f6fb; border-bottom:1px solid #e0e6ee; padding:11px 21px; }\n.pcbody { padding:17px 26px 21px; }\n.pcentry { background:white; border-radius:8px; border:1px solid #dfe6ee; padding:13px 17px; }\n.pcentry:hover, .pcentry:focus { background:#eaf3fc; border-color:#c9dcf2; }\n.pcentry:focus, .pcmore:focus { outline:2px solid @ACCENT@; outline-offset:-2px; }\n.pclabel { margin-top:6px; }\n.pcmore { border-radius:6px; padding:5px 10px; }\n.pcmore:hover { background:#e5edf6; }\n.pcentry progressbar trough, .pcentry progressbar progress { min-height:8px; border:0; border-radius:5px; background:#e4ebf3; }\n.pcentry progressbar progress { background:@ACCENT@; }\n.pcentry progressbar.lowspace progress { background:#ce3740; }\n.pcfoot { padding:8px 16px; border-top:1px solid #e0e6ee; background:#f3f7fc; }\n'
APPS=OrderedDict([
    ('computer',('此电脑','monitor','computer','电脑 磁盘 设备 U盘 存储 我的电脑 diannao computer')),
    ('files',('文件资源管理器','files',['thunar','--window'],'thunar 文件夹 电脑 explorer wenjian ziyuan')),
    ('browser',(WEB_NAME,'browser',['/opt/m6-shell/s800/s800-browser'],'浏览器 网页 硬件加速 上网 互联网 M6 S800 web browser liulanqi gpu')),
    ('firefox',('Firefox','firefox',['firefox'],'浏览器 网络 火狐 browser liulanqi huohu')),
    ('workbuddy',('WorkBuddy','workbuddy',['workbuddy'],'腾讯 办公 AI 智能助手 gongzuo')),
    ('notes',('记事本','notes',['mousepad'],'mousepad 文本 编辑器 notepad jishiben')),
    ('graphics',('图形与性能','graphics','graphics','GPU CPU VPU 视频 硬件加速 性能监控 内存 桌面 渲染 图形 显卡 xingneng tuxing graphics')),
    ('taskbar',('任务栏设置','desktop','taskbar','搜索 图标 固定 居中 靠左 任务视图 renwulan taskbar')),
    ('startsettings',('开始菜单设置','start','startsettings','固定 应用 最近 常用位置 个性化 kaishi start')),
    ('defaults',('默认应用','appmenu','defaults','网页 默认浏览器 浏览器 默认软件 moren defaults browser')),
    ('network',('以太网','lan','network','IP 网络 网线 有线网络 路由 地址 连接 wangluo yitaiwang ethernet network')),
    ('keys',('键盘快捷键','keyboard','keys','帮助 使用指南 快捷键 快捷方式 kuaijiejian hotkey help')),
    ('about',('系统信息','info','about','关于 设备信息 版本 存储 空间 硬盘 guanyu xitong about info RK3588S S800 NanoPi')),
    ('settings',('设置','settings','settings','显示 声音 桌面 设置 系统 shezhi settings')),
    ('router',('路由管理','router',['firefox',LUCIPATH],'luci 网关 openwrt 网络 friendlywrt luyou')),
    ('photos',('照片','photos',['ristretto'],'图片 图像 查看器 image zhaopian tupian')),
    ('player',('视频播放器','player',['/opt/m6-accel/bin/m6-player'],'播放器 电影 视频 媒体 MP4 mkv mpv media video shipin bofangqi')),
    ('videos',('视频文件夹','video',['thunar','--window',str(HOME/'视频')],'视频 文件夹 videos shipin')),
    ('music',('音乐文件夹','music',['thunar','--window',str(HOME/'音乐')],'音乐 文件夹 music yinyue')),
    ('calc',('计算器','calc',['galculator'],'算数 算术 jisuanqi calc')),
    ('terminal',('终端','terminal',['foot'],'命令行 shell terminal cmd zhongduan')),
    ('sogou',('搜狗输入法','sogou',['/opt/sogou/chooser.py'],'sogou 拼音 输入法 键盘 汉字 shurufa')),
    ('taskmgr',('任务管理器','taskmgr',['xfce4-taskmanager'],'监控 cpu 内存 进程 task manager renwu')),
    ('personal',('个性化','brush','personal','墙纸 壁纸 任务栏 背景 外观 主题 颜色 gexinghua bizhi')),
    ('sound',('声音设置','volume',['pavucontrol','-t','3'],'音量 扬声器 输出设备 麦克风 volume yinliang')),
    ('display',('显示设置','screen',['r5s-display-settings'],'分辨率 缩放 刷新率 显示器 display xianshi')),
    ('capture',('截图','camera',['r5s-capture-screen'],'屏幕截图 截屏 print screen jietu')),
    ('trash',('回收站','trash',['thunar','--window','trash:///'],'垃圾桶 恢复 删除 huishouzhan')),
    ('run',('运行','open','run','运行 应用 网址 文件路径 run yunxing win+r')),
    ('calendar',('日历','calendar','date','时间 日期 日历 rili')),
    ('downloads',('下载','download',['thunar','--window',str(HOME/'下载')],'download 文件 xiazai')),
    ('recent',('最近使用','clock',['thunar','--window','recent:///'],'recent 最近 文件 zuijin')),
    ('documents',('文档','doc',['thunar','--window',str(HOME/'文档')],'documents wendang')),
    ('pictures',('图片','image',['thunar','--window',str(HOME/'图片')],'tupian 图片文件夹 photos')),
    ('home',('个人文件夹','home',['thunar','--window',str(HOME)],'home 主目录 用户')),
    ('desktop',('桌面文件','desktop',['thunar','--window',str(DESKTOP)],'desktop zhuomian')),
])
APPIDS={'m6-browser.desktop':'browser','mpv.desktop':'player','m6-player.desktop':'player','thunar.desktop':'files','firefox.desktop':'firefox','workbuddy.desktop':'workbuddy',
    'org.xfce.mousepad.desktop':'notes','r5s-display-settings.desktop':'display','r5s-luci.desktop':'router',
    'org.xfce.ristretto.desktop':'photos','galculator.desktop':'calc','foot.desktop':'terminal',
    'm6-sogou.desktop':'sogou','xfce4-taskmanager.desktop':'taskmgr',
    'org.pulseaudio.pavucontrol.desktop':'sound','m6-settings.desktop':'settings',
    'm6-personal.desktop':'personal','m6-computer.desktop':'computer','local.m6.Desktop.desktop':'settings','xfce-backdrop-settings.desktop':'personal'}
WINS={'m6-browser':'browser','mpv':'player','m6-player':'player','io.mpv.mpv':'player','thunar':'files','firefox':'firefox','firefox-esr':'firefox','org.mozilla.firefox':'firefox',
    'workbuddy':'workbuddy','org.xfce.mousepad':'notes','mousepad':'notes','foot':'terminal',
    'org.xfce.ristretto':'photos','galculator':'calc','xfce4-taskmanager':'taskmgr',
    'org.xfce.taskmanager':'taskmgr','org.pulseaudio.pavucontrol':'sound',
    'pavucontrol':'sound','local.m6.desktop':'settings','m6-computer':'computer','m6-settings':'settings','shell.py':'settings','timed.py':'settings'}
# On this RK3588S CPU4/5 share one A76 policy. Restrict only our GTK
# event loop. Processes started from the bar inherit the original CPU set.
CPUS=os.sched_getaffinity(0)
UI_CPUS=CPUS & {4,5}
def bind_ui():
    try:
        if UI_CPUS and (Path('/sys/devices/system/cpu/cpufreq/policy4/related_cpus').read_text().split()==['4','5']
                         and int(Path('/sys/devices/system/cpu/cpu4/cpu_capacity').read_text())>=900):
            os.sched_setaffinity(0,UI_CPUS)
    except (OSError,ValueError):pass
@contextmanager
def app_cpus():
    old=None
    try:
        try:
            old=os.sched_getaffinity(0)
            if old!=CPUS:os.sched_setaffinity(0,CPUS)
        except OSError:old=None
        yield
    finally:
        if old and old!=CPUS:
            try:os.sched_setaffinity(0,old)
            except OSError:pass
def run(*argv):
    with app_cpus():return spawn(*argv)
def spawn(*argv):
    try:
        return sp.Popen([str(x) for x in argv],stdin=DEVNULL,stdout=DEVNULL,stderr=DEVNULL,
                        start_new_session=True)
    except OSError as e:
        if argv and argv[0]!='notify-send':run('notify-send','无法打开应用',str(e))
        return None
def output(*args,limit=1.6):
    try:return sp.check_output(args,stderr=DEVNULL,timeout=limit).decode().strip()
    except (sp.SubprocessError,OSError,UnicodeError):return ''
def notice(title,text=''):
    run("notify-send",'-a','S800 桌面','-t','2600',title,text)
def style(widget,*classes):
    for cls in classes:
        if cls:widget.get_style_context().add_class(cls)
    return widget
def mark(widget,cls,visible):
    ctx=widget.get_style_context()
    (ctx.add_class if visible else ctx.remove_class)(cls)
def box(*classes,v=False,gap=0,**kw):
    return style(Gtk.Box(orientation=D if v else Gtk.Orientation.HORIZONTAL,spacing=gap,**kw),*classes)
def pack(parent,child,grow=False,fill=True,pad=0):
    parent.pack_start(child,grow,fill,pad)
    return child
def end(parent,child,grow=False):
    parent.pack_end(child,grow,True,0)
    return child
def label(text,cls='',align=0,limit=0):
    l=style(Gtk.Label(label=text,xalign=align),'m6label',cls)
    if limit:
        l.set_max_width_chars(limit);l.set_ellipsize(Pango.EllipsizeMode.END)
    return l
def clear(container):
    for child in list(container.get_children()):child.destroy()
def event_time(): return Gtk.get_current_event_time() or Gdk.CURRENT_TIME
def later(msec,func,*args):
    def call():
        func(*args)
        return GLib.SOURCE_REMOVE
    return GLib.timeout_add(msec,call)
def update_file(path,data):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode='w',encoding='utf8') as f:
        f.write(data)
    os.replace(f.name,path)
def params():
    try:return preferences(json.loads(CONF.read_text()))
    except (ValueError,OSError,TypeError):return preferences({})
@lru_cache(1)
def panel_art():
    import zipfile
    return zipfile.ZipFile(ICONS/'panel.zip','r')
def panel_pixels(name,size):
    if not isinstance(name,str) or '/' in name or not 16<=size<=48:return None
    try:
        pack=panel_art()
        key=str(size)+'/'+name+'.rgba'
        if key not in pack.NameToInfo or pack.getinfo(key).file_size!=size*size*4:return None
        raw=GLib.Bytes.new(pack.read(key))
        return GdkPixbuf.Pixbuf.new_from_bytes(raw,GdkPixbuf.Colorspace.RGB,True,8,size,size,4*size)
    except Exception:
        return None
@lru_cache(240)
def pix(name,size):
    try:
        cached=panel_pixels(name,size)
        if cached is not None:return cached
        if isinstance(name,str) and '/' not in name:
            image=ICONS/'raster'/str(size)/(name+'.png')
            if image.is_file():
                return GdkPixbuf.Pixbuf.new_from_file(str(image))
        f=Path(name) if str(name).startswith('/') else ICONS/(name+'.svg')
        if f.is_file():
            return GdkPixbuf.Pixbuf.new_from_file_at_scale(str(f),size,size,True)
        return Gtk.IconTheme.get_default().load_icon(name,size,Gtk.IconLookupFlags.FORCE_SIZE)
    except (GLib.Error,TypeError,ValueError):
        if name!='grid':return pix('grid',size)
        return None
def icon(name,size):
    if isinstance(name,GdkPixbuf.Pixbuf):return Gtk.Image.new_from_pixbuf(name)
    display=Gdk.Display.get_default()
    monitor=display.get_monitor(0) if display and display.get_n_monitors() else None
    scale=monitor.get_scale_factor() if monitor else 1
    if scale>1:
        glyph=name if isinstance(name,Gio.Icon) else None
        if isinstance(name,str):
            path=Path(name) if name.startswith('/') else ICONS/'raster'/str(size*scale)/(name+'.png')
            if not path.is_file():path=ICONS/(name+'.svg')
            glyph=Gio.FileIcon.new(Gio.File.new_for_path(str(path))) if path.is_file() else Gio.ThemedIcon.new(name)
        if glyph is not None:
            img=Gtk.Image.new_from_gicon(glyph,Gtk.IconSize.DIALOG)
            img.set_pixel_size(size)
            return img
    if isinstance(name,Gio.Icon):
        try:
            i=Gtk.IconTheme.get_default().lookup_by_gicon(name,size,Gtk.IconLookupFlags.FORCE_SIZE)
            if i:return Gtk.Image.new_from_pixbuf(i.load_icon())
        except GLib.Error:pass
        name='grid'
    return Gtk.Image.new_from_pixbuf(pix(name,size))
def btn(content,fn,cls='',tip=None):
    w=style(Gtk.Button(relief=Gtk.ReliefStyle.NONE),'m6button',cls)
    if content is not None:w.add(label(content,align=.5) if isinstance(content,str) else content)
    if fn:w.connect('clicked',lambda _w:fn())
    w.set_focus_on_click(False)
    if tip:
        w.set_tooltip_text(tip)
        w.get_accessible().set_name(tip)
    return w
def row(symbol,text,suffix=None,size=20,cls='',limit=22):
    h=box('row',gap=11)
    if symbol:pack(h,icon(symbol,size))
    pack(h,label(text,cls,limit=limit),True)
    if suffix:
        end(h,icon(suffix[1:],15) if isinstance(suffix,str) and suffix.startswith('@') else label(suffix,'muted'))
    return h
def layer(name,level,anchors,exclusive=0,keys=False):
    w=Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    w.set_title(name);w.set_decorated(False)
    w.set_visual(w.get_screen().get_rgba_visual())
    w.set_name('m6root')
    LS.init_for_window(w)
    LS.set_namespace(w,'m6-'+name)
    LS.set_layer(w,level)
    for a in anchors:LS.set_anchor(w,a,True)
    LS.set_exclusive_zone(w,exclusive)
    LS.set_keyboard_mode(w,LS.KeyboardMode.EXCLUSIVE if keys else LS.KeyboardMode.NONE)
    return w
def wfkey(win):
    ids=[e.lower() for e in (win.get_class_ids() or []) if e]
    for k in ids:
        if k in WINS:
            if WINS[k]=='settings' and win.get_name()=='此电脑':return 'computer'
            return WINS[k]
        if k.startswith('workbuddy'):return 'workbuddy'
        if k.startswith('firefox'):return 'firefox'
        if k.endswith('.thunar'):return 'files'
    return 'running:'+ (ids[0] if ids else str(id(win)))
def task_title(win):return (win.get_name() or '未命名窗口').strip()[:190]

class Desktop(Gtk.Application,ComputerView):
    def __init__(self):
        super().__init__(application_id='local.m6.Desktop',flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.cfg=params()
        self.overlay=None
        self.opened=''
        self.settings=None
        self.versions={}
        self.tasks={}
        self.links={}
        self.groups={}
        self.apps=OrderedDict(APPS)
        self.visible_ids=[]
        self.active_key=None
        self.desktop_windows=[]
        self.popup_stamp=0
        self._redraw=0
        self.drag_pin=None
        self._task_order=[]
        self._search_serial=0
        self._start_page=0
        self.dismissed_notices=set()
        self.notice_token=0
        self.notice_listener=0
        self.tray=None
        self.hold()
    def do_startup(self):
        Gtk.Application.do_startup(self)
        if not LS.is_supported() or os.getuid()==0:raise RuntimeError("需要用户 Wayland 会话")
        self.css=Gtk.CssProvider()
        self.apply_style(True)
        self.bar=layer('panel',LS.Layer.TOP,(EDGE.BOTTOM,EDGE.LEFT,EDGE.RIGHT),self.cfg['bar'])
        self.add_window(self.bar)
        self.screen=Xfw.Screen.get_default()
        self.screen.connect('window-opened',self.on_window)
        self.screen.connect('window-closed',self.on_close)
        self.screen.connect('active-window-changed',self.update_active)
        for w in self.screen.get_windows():self.on_window(self.screen,w)
        for name in ['start','search','quick','date','personal','settings','windows','desktop',
                     'graphics','taskbar','startsettings','network','defaults','keys','about','soundout','computer',
                     'input','reload','quit','menu','refresh','run','power','hide']+[f'slot{i}' for i in range(1,10)]+[f'new{i}' for i in range(1,10)]:
            a=Gio.SimpleAction.new(name,None)
            a.connect('activate',lambda _,p,n=name:self.command(n))
            self.add_action(a)
        self.vol=60; self.muted=False;self.linked=True;self.sink=''
        self.input_mode='搜'
        self.start_cache=None
        self.popup_cache={}
        self._volume_pending=None
        self._wp=None
        self._pulse=None
        self._pulse_retry=0
        self._timer=0
        self._monitors=[]
        self.pinwheel={}
        self.bar.connect('size-allocate',self.on_size)
        self.build_bar()
        self._time()
        self.check_link()
        self.connect_input()
        self.sync_sound()
        self.watch_sound()
        self.connect_guard()
        bind_ui()
        GLib.timeout_add_seconds(6,self.check_link)
        GLib.timeout_add_seconds(15,self.keep_alive)
        self.ready_path=RUN/'m6-shell.ready'
        self.ready_path.write_text(str(os.getpid())+'\n')
        self.apps_monitor=Gio.AppInfoMonitor.get()
        self.apps_monitor.connect("changed",lambda *_:self.reload_apps())
        later(230,self.prime)
        later(250,self.setup_tray)
        for sig in (signal.SIGTERM,signal.SIGINT):
            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT,sig,self.exit_shell)
    def do_activate(self):
        pass
    def apply_style(self,install=False):
        accent=self.cfg['accent']
        src=(UI/'shell.css').read_text().replace('@ACCENT@',accent)
        if not self.cfg['motion']:src+='\n.m6button, .m6button * { transition: none; }'
        src+='\n.metric,.gpuvideo { background:#fff; border-radius:10px; border:1px solid #dbe4ef; }\n.metric { padding:8px 13px; }\n.metricname { font-weight:600;color:#293e58; font-size:10pt; }\n.metricval { font-weight:600;font-size:13pt;color:#142c4c; }\n.metriccap { color:#52677f; font-size:9pt; }\n.gpumachine {padding:1px 2px 7px;}\n.gpuvideo {padding:8px 15px;margin-top:2px;}\n.hwyes,.hwno {padding:5px 10px;border-radius:15px;font-size:9pt;font-weight:500;}\n.hwyes {background:#dbf3e9;color:#096543;}\n.hwno {background:#e5e8f0;color:#47576d;}\n.gpuoption {padding:7px 16px;}\n.gpuhint {margin-top:4px;}\n'
        self.css.load_from_data((src+'\n'+S800_CSS.replace('@ACCENT@',accent)).encode())
        Gtk.Settings.get_default().set_property('gtk-enable-animations',self.cfg['motion'])
        if install:Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,T+2)
    def exit_shell(self):
        self.hide()
        if self.tray:self.tray.release();self.tray=None
        if getattr(self,'ready_path',None):
            try:
                if self.ready_path.read_text().strip()==str(os.getpid()):self.ready_path.unlink()
            except OSError:pass
        if getattr(self,'_pulse',None) is not None and self._pulse.poll() is None:
            try:self._pulse.terminate();self._pulse.wait(timeout=.4)
            except (OSError,sp.TimeoutExpired):pass
        if getattr(self,'guard_proc',None):
            try:
                self.guard_proc.stdin.close()
                self.guard_proc.wait(timeout=.3)
            except (OSError,sp.TimeoutExpired):self.guard_proc.terminate()
        if hasattr(self,'guard'):self.guard.destroy()
        self.quit()
        return False
    def keep_alive(self):
        if self.guard_proc is None and not self.overlay:self.connect_guard()
        if self._pulse is None:self.watch_sound()
        if self._wp is None:self.connect_input()
        return True
    def save(self,refresh=False):
        update_file(CONF,json.dumps(self.cfg,ensure_ascii=False,indent=2))
        if refresh:
            self.hide()
            self.apply_style()
            self.build_bar()
            self.invalidate_start()
            later(90,self.prepare_start)
    def prime(self):
        self.load_apps()
        self.prepare_start()
        for k in ('sound','monitor','gear','brush','lan','files','notes','router','taskmgr','terminal','power','doc','plus','check'):
            pix(k,20)
    def reload_apps(self):
        if getattr(self,'_rel_timer',0):GLib.source_remove(self._rel_timer)
        def work():
            self._rel_timer=0
            self.load_apps();self.invalidate_start()
        self._rel_timer=later(1100,work)
    def load_apps(self):
        self.apps=OrderedDict(APPS)
        others=[]
        for info in Gio.AppInfo.get_all():
            key=info.get_id()
            if (not key or key in APPIDS or not info.should_show() or
                key in ('panel-desktop-handler.desktop','footclient.desktop','foot-server.desktop','xfce4-notifyd-config.desktop')):continue
            n=info.get_display_name()
            if not n or n in [e[0] for e in APPS.values()]:continue
            k='app:'+key
            extra={'org.freedesktop.IBus.Setup.desktop':'ibus',
                   'thunar-settings.desktop':'filesettings','thunar-bulk-rename.desktop':'bulk'}
            others.append((k,(n,extra.get(key) or info.get_icon() or 'grid',info,(info.get_executable() or '')+' '+(info.get_description() or ''))))
        for k,desc in sorted(others,key=lambda x:x[1][0].casefold()):self.apps[k]=desc
        self.schedule_tasks()
    def on_size(self,w,alloc):
        if alloc.width<310:return
        if getattr(self,'bar_width',-1)!=alloc.width:
            self.bar_width=alloc.width
            if hasattr(self,'pins'):self.schedule_tasks()
    def monitor_size(self):
        d=Gdk.Display.get_default()
        mon=d.get_monitor_at_window(self.bar.get_window()) if self.bar.get_window() else d.get_monitor(0)
        r=mon.get_geometry()
        return r.width,r.height
    def build_bar(self):
        if self.bar.get_child():self.bar.get_child().destroy()
        self.tasks.clear();self.visible_ids=[];self.overflow=None
        h=self.cfg['bar']
        LS.set_exclusive_zone(self.bar,h)
        self.bar.set_size_request(-1,h)
        self.base=base=box('bar')
        self.bar.add(base)
        self.cancel_drag()
        self.cent=box('centerbar',gap=3)
        self.cent.set_halign(A.CENTER if self.cfg['position']=='center' else A.START)
        self.go=pack(self.cent,btn(icon('start',28),lambda:self.command('start'),'task','开始  Win'))
        self.go.connect("button-press-event",self.on_start_click)
        self.sbutton=pack(self.cent,btn(None,lambda:self.command('search'),'searchbutton','搜索  Win + S'))
        self.sbody=box(gap=9)
        pack(self.sbody,icon('search',17));self.slabel=pack(self.sbody,label('搜索','muted'),True)
        self.sbutton.add(self.sbody)
        self.leftmark=pack(self.cent,btn(icon('desktop',26),lambda:self.command('windows'),'viewbtn','任务视图  Win + Tab'))
        self.pins=pack(self.cent,box(gap=3))
        self.right=box('rightbar',gap=1)
        if self.cfg['position']=='center':base.set_center_widget(self.cent)
        else:pack(base,self.cent,True,False)
        end(base,self.right)
        self.tray_btn=pack(self.right,btn(icon('up',16),self.tray_view,'trayopen','显示隐藏的图标'))
        self.tray_btn.show_all()
        self.tray_btn.set_no_show_all(True)
        self.update_tray()
        self.language=pack(self.right,btn(self.input_mode,self.input_toggle,'lang','切换中英文  Ctrl + 空格\n右键打开输入法设置'))
        self.language.connect('button-press-event',self.on_input_click)
        self.soundpair=box(gap=9)
        self.netimg=pack(self.soundpair,icon('lan' if self.linked else 'offline',19))
        self.soundimg=pack(self.soundpair,icon('mute' if self.muted else 'sound',19))
        self.volume_key=pack(self.right,btn(self.soundpair,lambda:self.command('quick'),'traybtn','网络与音量  Win + A'))
        self.volume_key.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self.volume_key.connect('scroll-event',self.volume_scroll)
        self.volume_key.connect('button-press-event',self.on_volume_press)
        times=box(v=True)
        times.set_valign(A.CENTER)
        self.time_label=pack(times,label('','time',1))
        self.date_label=pack(times,label('','time',1))
        self.timebtn=pack(self.right,btn(times,lambda:self.command('date'),'clockbtn','通知中心和日历  Win + N'))
        self.strip=pack(self.right,btn(None,lambda:self.command('desktop'),'strip','显示桌面  Win + D'))
        base.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.bar.connect('button-press-event',self.bar_event) if not getattr(self,'first_bar',False) else None
        self.first_bar=True
        self.bar.show_all()
        self.date_label.set_visible(self.cfg['showDate'])
        self.strip.set_visible(self.cfg['showDesktop'])
        self.clock()
        self.render_tasks()
    def on_start_click(self,w,e):
        if e.button==3:self.command('menu');return True
        return False
    def bar_event(self,w,e):
        # Extend buttons to the physical screen edge without painting a
        # full-height selection. Normal clicks still go to the GTK button.
        if e.type!=Gdk.EventType.BUTTON_PRESS:return False
        x,y=e.get_root_coords()
        if Gtk.get_event_widget(e) is None:return False
        available=[self.go,self.sbutton,self.leftmark,self.tray_btn,self.language,self.volume_key,self.timebtn,self.strip]
        available.extend(self.pins.get_children())
        for b in available:
            if not b.get_mapped():continue
            pos=b.translate_coordinates(self.bar,0,0)
            if pos is None:continue
            left,top=pos
            right=left+b.get_allocated_width()
            if b==self.strip:right=self.bar.get_allocated_width()+1
            if not (left-1<=x<right+1):continue
            if left<=x<left+b.get_allocated_width() and top<=y<top+b.get_allocated_height():break
            if e.button==1:b.clicked();return True
            if b==self.volume_key:return self.on_volume_press(b,e)
            if b==self.language:return self.on_input_click(b,e)
            for key,item in self.tasks.items():
                if item[0]==b:return self.task_press(b,e,key)
            break
        if e.button==3:self.taskbar_menu(x);return True
        if e.button==1 and self.overlay:self.hide();return True
        return False
    def on_input_click(self,w,e):
        if e.button==3:self.launch('sogou');return True
        return False
    def on_volume_press(self,w,e):
        if e.button==2:self.toggle_mute();return True
        if e.button==3:self.launch('sound');return True
        return False
    def on_window(self,screen,w):
        if w not in self.links:
            self.links[w]=[w.connect(sig,self.schedule_tasks) for sig in ('class-changed','type-changed')]
            self.links[w].append(w.connect('state-changed',self.update_active))
            self.links[w].append(w.connect('name-changed',self.update_title))
        self.schedule_tasks()
    def on_close(self,screen,w):
        for cb in self.links.pop(w,[]):
            if w.handler_is_connected(cb):w.disconnect(cb)
        if w in self.desktop_windows:self.desktop_windows.remove(w)
        if self.opened.startswith('group:') or self.opened=='windows':self.hide()
        self.schedule_tasks()
    def update_title(self,w,*_):
        k=wfkey(w)
        if k in self.tasks and len(self.groups.get(k,[]))==1:
            self.tasks[k][0].set_tooltip_text(task_title(w))
    def schedule_tasks(self,*_):
        if not self._redraw:self._redraw=later(30,self.render_tasks)
    def update_active(self,*_):
        active=self.screen.get_active_window()
        self.active_key=wfkey(active) if active else None
        for k,(button,flag) in self.tasks.items():
            running=self.groups.get(k,[])
            mark(button,'active',k==self.active_key)
            mark(button,'attention',any(x.is_urgent() for x in running))
            mark(flag,'on',k==self.active_key)
            mark(flag,'off',not running)
            mark(flag,'grouped',len(running)>1)
    def render_tasks(self):
        self._redraw=0
        if not hasattr(self,'pins'):return
        self.groups={}
        for w in reversed(list(self.screen.get_windows())):
            if w.is_skip_tasklist():continue
            k=wfkey(w)
            self.groups.setdefault(k,[]).append(w)
        pinned=[k for k in self.cfg['pinned'] if k in self.apps]
        keys=list(dict.fromkeys(pinned+list(self.groups)))
        # Unpinned running apps can be dragged too. Only pinned order is saved.
        order=[k for k in self._task_order if k in keys]
        self._task_order=keys=order+[k for k in keys if k not in order]
        W=self.bar_width if hasattr(self,'bar_width') else self.monitor_size()[0]
        compact=self.cfg['searchIcon'] or W<1150 or len(keys)*48+670>W
        self.slabel.set_visible(not compact)
        view=self.cfg['taskView'] and W>=740
        self.leftmark.set_visible(view)
        search=self.cfg['search'] and W>620
        self.sbutton.set_visible(search)
        mark(self.sbutton,'compact',compact)
        self.sbutton.set_size_request(36 if compact else 164,32)
        self.sbutton.set_valign(A.CENTER)
        tray_pixels=31 if self.tray_btn.get_visible() else 0
        keep_right=(426+2*tray_pixels) if self.cfg['position']=='center' else (222+tray_pixels)
        cost=(46 if compact else 176) if search else 0
        count=max(1,(W-keep_right-48-cost-(44 if view else 0))//46)
        if len(keys)>count:keys=keys[:max(0,count-1)]+['more']
        if keys!=self.visible_ids:
            self.cancel_drag()
            self.visible_ids=keys
            # Keep existing GTK buttons, accessibility focus and hover states
            # when a window opens, closes or changes position.
            old=self.tasks
            if getattr(self,'overflow',None):
                self.overflow.destroy()
                self.overflow=None
            self.tasks={}
            for k,pair in old.items():
                if k not in keys:pair[0].destroy()
            for index,k in enumerate(keys):
                if k in old:
                    self.tasks[k]=old[k]
                    self.pins.reorder_child(old[k][0],index)
                    continue
                if k=='more':
                    self.overflow=pack(self.pins,btn(icon('more',21),self.show_overflow,'task','更多应用'))
                    continue
                app=self.apps.get(k)
                first=self.groups.get(k,[None])[0]
                sym=app[1] if app else (first.get_icon(27,1) if first else 'grid') or 'grid'
                title=app[0] if app else task_title(first)
                v=box('pin',v=True)
                pack(v,icon(sym,26 if self.cfg['bar']==48 else 28),True)
                f=pack(v,box('flag'))
                f.set_halign(A.CENTER)
                b=pack(self.pins,btn(v,lambda key=k:self.task_click(key),'task',title))
                self.draggable(b,k,'task')
                b.connect('button-press-event',self.task_press,k)
                self.tasks[k]=(b,f)
                self.pins.reorder_child(b,index)
            self.pins.show_all()
        for k,(b,f) in self.tasks.items():
            wins=self.groups.get(k,[])
            title=self.apps.get(k,(k,))[0]
            if len(wins)==1:title=task_title(wins[0])
            elif len(wins)>1:title=title+' · '+str(len(wins))+' 个窗口'
            b.set_tooltip_text(title)
        self.update_active()
    def draggable(self,widget,key,area):
        # Claim a drag only after the platform drag threshold. Ordinary mouse
        # clicks, keyboard activation, and the context menu stay GTK actions.
        drag=Gtk.GestureDrag.new(widget)
        drag.set_button(1)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        widget._pin_gesture=drag
        # Dispose the event controller before the underlying widget goes away.
        # Otherwise controller finalization can try to disconnect stale signals.
        def detach(w):
            if self.drag_pin and self.drag_pin['widget']==w:self.cancel_drag()
            w._pin_gesture=None
        widget.connect('destroy',detach)
        def begin(g,x,y):
            self.cancel_drag()
            self.drag_pin={'key':key,'widget':widget,'area':area,'gesture':g,
                           'from':(x,y),'active':False,'dest':None}
        def update(g,dx,dy):
            d=self.drag_pin
            if not d or d['gesture']!=g:return
            if not d['active']:
                if max(abs(dx),abs(dy))<8:return
                d['active']=True
                g.set_state(Gtk.EventSequenceState.CLAIMED)
                mark(widget,'moving',True)
            parent=widget.get_toplevel()
            x0,y0=d['from']
            pt=widget.translate_coordinates(parent,round(x0+dx),round(y0+dy))
            if not pt:return
            x,y=pt
            targets=self.drag_targets(area)
            dest=None
            for k,b in targets.items():
                if not b.get_mapped():continue
                point=b.translate_coordinates(parent,0,0)
                if not point:continue
                l,t=point
                if l-2<=x<l+b.get_allocated_width()+2 and t-2<=y<t+b.get_allocated_height()+2:
                    if k!=key:dest=k
                    break
            if dest==d['dest']:return
            d['dest']=dest
            keys=list(targets)
            after=dest is not None and keys.index(dest)>keys.index(key)
            for k,b in targets.items():
                mark(b,'drophere',k==dest and not after)
                mark(b,'dropright',k==dest and after)
        def finish(g,dx,dy):
            d=self.drag_pin
            if not d or d['gesture']!=g:return
            update(g,dx,dy)
            self.cancel_drag()
            if d['active'] and d['dest']:
                dest=d['dest']
                # Rebuild widgets after GTK finishes dispatching the release.
                later(1,self.move_pin,area,key,dest)
        drag.connect('drag-begin',begin)
        drag.connect('drag-update',update)
        drag.connect('drag-end',finish)
        drag.connect('cancel',lambda g,*_:self.cancel_drag() if self.drag_pin and self.drag_pin['gesture']==g else None)
    def drag_targets(self,area):
        if area=='start':return getattr(self,'start_buttons',{})
        return {k:v[0] for k,v in self.tasks.items()}
    def cancel_drag(self):
        current=self.drag_pin
        self.drag_pin=None
        if current and current['active']:
            for b in self.drag_targets(current['area']).values():
                for tag in ('moving','drophere','dropright'):mark(b,tag,False)
    def move_pin(self,area,key,dest):
        if area=='task':
            self._task_order=moved(self._task_order,key,dest)
            pins=self.cfg['pinned']
            shown=iter(k for k in self._task_order if k in pins)
            # Keep slots for applications on detached storage.
            self.cfg['pinned']=[next(shown) if k in self._task_order else k for k in pins]
            self.save()
            self.render_tasks()
        else:
            self.cfg['startPins']=moved(self.cfg['startPins'],key,dest)
            self.save()
            self.fill_start()
    def setup_tray(self):
        try:self.tray=TrayBroker(self.update_tray)
        except (GLib.Error,AttributeError,TypeError):
            logging.exception('无法连接系统托盘')
    def update_tray(self):
        items=self.tray.visible() if self.tray else []
        old=self.tray_btn.get_visible()
        self.tray_btn.set_visible(bool(items))
        self.tray_btn.set_tooltip_text('显示隐藏的图标（'+str(len(items))+'）')
        mark(self.tray_btn,'attention',any(a.get('Status')=='NeedsAttention' for k,a in items))
        if old!=bool(items):self.schedule_tasks()
        if self.opened=='tray':self.tray_view(True)
        elif self.opened=='tray-menu' and not any(k==getattr(self,'tray_active',None) for k,p in items):
            self.hide()
    def tray_image(self,props,size):
        ident=' '.join(str(props.get(k,'')) for k in ('Id','Title','IconName')).lower()
        if 'workbuddy' in ident:return icon('workbuddy',size)
        if 'sogou' in ident:return icon('sogou',size)
        glyph=props.get('IconName','')
        if re.fullmatch(r'[a-zA-Z0-9_+.-]{1,80}',glyph) and Gtk.IconTheme.get_default().has_icon(glyph):
            return icon(Gio.ThemedIcon.new(glyph),size)
        if props.get('pixels'):
            w,raw=props['pixels']
            rgba=bytearray(len(raw))
            rgba[0::4],rgba[1::4],rgba[2::4],rgba[3::4]=raw[1::4],raw[2::4],raw[3::4],raw[0::4]
            buf=GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgba)),GdkPixbuf.Colorspace.RGB,True,8,w,w,w*4)
            return icon(buf.scale_simple(size,size,GdkPixbuf.InterpType.BILINEAR),size)
        return icon('appmenu',size)
    def tray_view(self,refresh=False):
        if self.opened=='tray' and not refresh:self.hide();return
        items=self.tray.visible() if self.tray else []
        if not items:self.hide();return
        body=box('traygrid',v=True)
        grid=Gtk.Grid(column_spacing=3,row_spacing=3)
        for i,(key,props) in enumerate(items):
            title=props.get('Title') or props.get('Id') or '后台应用'
            if 'workbuddy' in title.lower():title='WorkBuddy'
            b=btn(self.tray_image(props,24),lambda k=key:self.tray_click(k),'trayitem',title)
            b.connect('button-press-event',self.tray_press,key)
            mark(b,'attention',props.get('Status')=='NeedsAttention')
            grid.attach(b,i%5,i//5,1,1)
        if len(items)>25:
            wrap=pack(body,Gtk.ScrolledWindow())
            wrap.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
            wrap.set_min_content_height(214)
            wrap.add(grid)
        else:pack(body,grid)
        body.show_all()
        self.pop('tray',body,'anchor',anchor=self.tray_btn)
    def tray_press(self,w,event,key):
        if event.button==3:self.tray_menu(key);return True
        return False
    def tray_click(self,key):
        item=self.tray.items.get(key)
        if not item:return
        if item['props'].get('ItemIsMenu'):self.tray_menu(key);return
        current=self.overlay
        def complete(ok):
            if current!=self.overlay:return
            if ok:self.hide()
            else:self.tray_menu(key)
        self.tray.activate(key,complete)
    def tray_menu(self,key,index=0,parents=()):
        item=self.tray.items.get(key)
        if not item:return
        props=item['props']
        title=props.get('Title') or props.get('Id') or '后台应用'
        if 'workbuddy' in title.lower():title='WorkBuddy'
        self.tray_active=key
        body=box('taskmenu','traymenu',v=True,gap=3)
        body.set_size_request(262,-1)
        head=pack(body,box('traytitle',gap=9))
        previous=lambda:self.tray_view() if not parents else self.tray_menu(key,parents[-1],parents[:-1])
        pack(head,btn(icon('left',15),previous,'sidebtn','返回'))
        pack(head,self.tray_image(props,20))
        pack(head,label(title,'strong',limit=12),True)
        pack(body,Gtk.Separator())
        area=pack(body,box(v=True,gap=2))
        pack(area,label('正在打开菜单…','muted',.5))
        body.show_all()
        self.pop('tray-menu',body,'anchor',anchor=self.tray_btn)
        def click(ident):
            self.tray.clicked(key,ident,event_time())
            self.hide()
        def render(items):
            if self.opened!='tray-menu' or body.get_toplevel()!=self.overlay:return
            clear(area)
            if not items:
                if not props.get('ItemIsMenu'):
                    pack(area,btn(row('open','打开应用'),lambda:self.tray.activate(key,lambda _:self.hide()),'listbtn'))
                else:pack(area,label('暂无可用操作','muted',.5))
            target=area
            if len(items)>8:
                scroll=pack(area,Gtk.ScrolledWindow())
                scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
                scroll.set_min_content_height(min(318,self.monitor_size()[1]-220))
                target=box(v=True,gap=2)
                scroll.add(target)
            for entry in items:
                if entry is None:pack(target,Gtk.Separator());continue
                ident,text,enabled,submenu,checked=entry
                action=(lambda idx=ident:self.tray_menu(key,idx,parents+(index,))) if submenu else (lambda idx=ident:click(idx))
                b=pack(target,btn(row('check' if checked else None,text,'@right' if submenu else None,18,limit=14),action,'listbtn'))
                b.set_sensitive(bool(enabled))
            area.show_all()
        self.tray.menu(key,index,render)
    def taskbar_menu(self,x):
        if self.opened=='taskbar-menu':self.hide();return
        body=box('taskmenu',v=True,gap=1)
        body.set_size_request(218,-1)
        pack(body,btn(row('taskmgr','任务管理器',size=20),lambda:self.launch('taskmgr'),'listbtn'))
        pack(body,Gtk.Separator())
        pack(body,btn(row('settings','任务栏设置',size=20),lambda:self.command('taskbar'),'listbtn'))
        body.show_all()
        self.pop('taskbar-menu',body,'point',anchor=x)
    def show_overflow(self):
        if self.opened=='overflow':self.hide();return
        body=box('padded',v=True,gap=5)
        more=[k for k in self._task_order if k not in self.visible_ids]
        if not more:return
        area=pack(body,Gtk.ScrolledWindow())
        area.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        area.set_min_content_height(min(300,((len(more)+4)//5)*48))
        grid=Gtk.Grid(column_spacing=4,row_spacing=4)
        area.add(grid)
        for i,k in enumerate(more):
            app=self.apps.get(k)
            first=next(iter(self.groups.get(k,())),None)
            if not app and not first:continue
            name=app[0] if app else task_title(first)
            sym=app[1] if app else first.get_icon(27,1) or 'grid'
            b=btn(icon(sym,28),lambda key=k:(self.hide(),self.task_click(key)),'sidebtn',name)
            b.set_size_request(42,42)
            b.connect('button-press-event',self.task_press,k)
            grid.attach(b,i%5,i//5,1,1)
        body.show_all()
        self.pop('overflow',body,'anchor',anchor=self.overflow)
    def start_pin(self,key,first=False):
        items=list(self.cfg['startPins'])
        if first:
            if key in items:items.remove(key)
            items.insert(0,key)
            self._start_page=0
        elif key in items:items.remove(key)
        elif key in self.apps:
            items.append(key)
            self._start_page=max(0,(len([i for i in items if i in self.apps])-1)//self.start_capacity)
        self.cfg['startPins']=items
        self.save()
        self.fill_start()
    def start_context(self,widget,event,key):
        if event is not None and event.button!=3:return False
        if key not in self.apps:return False
        actions=[('open','打开',lambda:self.launch(key))]
        if key in ('files','browser','firefox','notes','terminal'):
            actions.append(('plus','新建窗口',lambda:self.launch(key,True)))
        actions.append(None)
        pinned=key in self.cfg['startPins']
        if pinned and self.cfg['startPins'][0]!=key:
            actions.append(('up','移到最前面',lambda:self.start_pin(key,True)))
        actions.append(('start','从“开始”取消固定' if pinned else '固定到“开始”',lambda:self.start_pin(key)))
        actions.append(('pin','从任务栏取消固定' if key in self.cfg['pinned'] else '固定到任务栏',
                        lambda:self.pin(key,stay=True)))
        if key in ('browser','firefox'):
            actions.extend([None,('settings','默认浏览器设置',lambda:self.command('defaults'))])
        self.show_start_actions(widget,event,actions)
        return True
    def close_start_actions(self,*_,focus=True):
        if not getattr(self,'start_fly',None):return False
        current=self.start_fly
        self.start_fly=None
        self.action_buttons=[]
        current.destroy()
        if focus and self.start_cache:self.search.grab_focus()
        return True
    def show_start_actions(self,widget,event,actions):
        self.close_start_actions(focus=False)
        self.cancel_drag()
        container=self.start_cache
        x=widget.get_allocated_width()//2
        y=widget.get_allocated_height()//2
        pt=widget.translate_coordinates(container,x,y) or (30,100)
        if event is not None:
            pt=container.get_toplevel().translate_coordinates(container,int(event.x_root),int(event.y_root)) or pt
        cover=self.start_fly=Gtk.EventBox(visible_window=False)
        cover.set_hexpand(True);cover.set_vexpand(True)
        cover.connect('button-press-event',self.close_start_actions)
        fixed=Gtk.Fixed()
        cover.add(fixed)
        panel=box('taskmenu','contextcard',v=True,gap=1)
        panel.set_size_request(228,-1)
        self.action_buttons=[]
        def choose(cb):
            self.close_start_actions()
            later(1,cb)
        for entry in actions:
            if entry is None:pack(panel,Gtk.Separator());continue
            symbol,title,fn=entry
            b=pack(panel,btn(row(symbol,title,size=19),lambda cb=fn:choose(cb),'listbtn'))
            self.action_buttons.append(b)
        panel.show_all()
        w=panel.get_preferred_width()[1]
        h=panel.get_preferred_height()[1]
        left=max(10,min(pt[0]+2,container.get_allocated_width()-w-10))
        top=pt[1]+2
        if top+h+10>container.get_allocated_height():top=max(10,pt[1]-h)
        fixed.put(panel,left,top)
        container.add_overlay(cover)
        cover.show_all()
        self.action_buttons[0].grab_focus()
    def context_for(self,widget,key):
        widget.connect('button-press-event',self.start_context,key)
        widget.connect('popup-menu',lambda w:self.start_context(w,None,key))
    def fill_start(self):
        if not self.start_cache or not hasattr(self,'start_grid'):return
        self.cancel_drag()
        grid=self.start_grid
        clear(grid)
        self.start_buttons={}
        names=[k for k in self.cfg['startPins'] if k in self.apps]
        pages=max(1,(len(names)+self.start_capacity-1)//self.start_capacity)
        self._start_page=min(max(0,self._start_page),pages-1)
        self.page_nav.set_visible(pages>1)
        self.page_label.set_text(f'{self._start_page+1} / {pages}')
        self.page_prev.set_sensitive(self._start_page>0)
        self.page_next.set_sensitive(self._start_page+1<pages)
        start=self._start_page*self.start_capacity
        if not names:
            b=btn('从“所有应用”中选择要固定的应用',lambda:self.results(''),'place')
            grid.attach(b,0,0,self.start_columns,1)
        for i,k in enumerate(names[start:start+self.start_capacity]):
            name,im,_,_=self.apps[k]
            body=box(v=True,gap=5)
            body.set_valign(A.CENTER)
            pack(body,icon(im,34 if self.start_compact else 40))
            short={'files':'文件管理','sogou':'搜狗拼音','taskbar':'任务栏','startsettings':'开始菜单'}.get(k,name)
            caption=label(short,'caption',.5,8)
            caption.set_ellipsize(Pango.EllipsizeMode.END)
            pack(body,caption)
            tile=btn(body,lambda key=k:self.launch(key),'tile',name)
            tile.set_size_request(72,self.tile_height)
            self.draggable(tile,k,'start')
            self.context_for(tile,k)
            self.start_buttons[k]=tile
            grid.attach(tile,i%self.start_columns,i//self.start_columns,1,1)
        grid.show_all()
    def turn_start(self,delta):
        if self.opened not in ('start','search'):return
        self._start_page+=delta
        self.fill_start()
        self.search.grab_focus()
    def task_click(self,key):
        wins=self.groups.get(key,[])
        if not wins:self.launch(key)
        elif len(wins)==1:self.focus(wins[0],True)
        else:self.show_group(key)
    def task_press(self,w,e,key):
        if e.button==3:self.show_group(key,True);return True
        if e.button==2 and key in self.apps:self.launch(key,True);return True
        return False
    def focus(self,win,toggle=False):
        stamp=event_time()
        self.hide()
        if win not in self.screen.get_windows():return
        try:
            if toggle and win.is_active() and not win.is_minimized():
                win.set_minimized(True)
            else:
                if win.is_minimized():win.set_minimized(False)
                seats=self.screen.get_seats()
                win.activate(seats[0] if seats else None,stamp)
        except GLib.Error:notice('窗口操作暂不可用')
    def show_desktop(self):
        self.hide()
        active=[w for w in self.screen.get_windows() if not w.is_skip_tasklist() and not w.is_minimized()]
        if active:
            self.desktop_windows=list(active)
            for w in active:
                try:w.set_minimized(True)
                except GLib.Error:pass
        elif self.desktop_windows:
            for w in self.desktop_windows:
                if w in self.screen.get_windows():
                    try:w.set_minimized(False)
                    except GLib.Error:pass
            self.desktop_windows=[]
        else:run('wtype','-M','logo','-k','d','-m','logo')

    def clock(self):
        t=datetime.datetime.now()
        self.time_label.set_text(t.strftime("%H:%M"))
        self.date_label.set_text(f"{t.year}/{t.month}/{t.day}")
        self.timebtn.set_tooltip_text(f"{t.month}月{t.day}日  星期{'一二三四五六日'[t.weekday()]}")
    def _time(self):
        self.clock()
        later(int((60-time.time()%60)*1000)+80,self._time)
    def input_toggle(self):
        self.hide()
        if TEST:self.set_input('xkb:us::eng' if self.input_mode!='英' else 'm6-sogou')
        else:
            run('r5s-input','toggle')
            later(300,self.input_check)
    def set_input(self,key):
        self.input_mode='搜' if key=='m6-sogou' else '中' if key=='libpinyin' else '英' if key.startswith('xkb:') else '键'
        self.language.get_child().set_text(self.input_mode)
    def input_check(self):
        if TEST:return
        self.set_input(output('ibus','engine',limit=.6))
    def connect_input(self):
        if TEST:return
        bus=os.environ.get('IBUS_ADDRESS','')
        if not bus:return
        try:
            c=Gio.DBusConnection.new_for_address_sync(bus,Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT|Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,None,None)
            c.set_exit_on_close(False)
            c.connect('closed',lambda *_:setattr(self,'_wp',None))
            def changed(_conn,_src,_path,_iface,_sig,data):
                self.set_input(data.unpack()[0])
            c.signal_subscribe('org.freedesktop.IBus','org.freedesktop.IBus','GlobalEngineChanged','/org/freedesktop/IBus',None,Gio.DBusSignalFlags.NONE,changed)
            self._wp=c;self.input_check()
        except GLib.Error:pass
    def check_link(self):
        try:link=Path('/sys/class/net/eth0/carrier').read_text().strip()=='1'
        except OSError:link=False
        if link!=self.linked:
            self.linked=link
            self.netimg.set_from_pixbuf(pix('lan' if link else 'offline',19))
        return True
    def sync_sound(self):
        self._volume_pending=None
        if not SOUND_ENABLED:return
        def read():
            return output('pactl','get-sink-volume','@DEFAULT_SINK@'),output('pactl','get-sink-mute','@DEFAULT_SINK@')
        def show(result):
            vol,mute=result
            pct=re.search(r'(\d+)%',vol)
            if pct:self.vol=min(100,int(pct[1]))
            if mute:self.muted=mute.endswith('yes') or mute.endswith('是')
            self.refresh_audio()
        self.async_io(read,show)
    def refresh_audio(self):
        name='mute' if self.muted or self.vol==0 else 'sound'
        self.soundimg.set_from_pixbuf(pix(name,19))
        self.volume_key.set_tooltip_text(('有线网络' if self.linked else '网线未连接')+'  ·  '+('已静音' if self.muted else str(self.vol)+'%')+'\n滚轮调音量，单击打开快捷设置')
        if self.opened=='quick' and getattr(self,'slide',None):
            self.mute_icon.set_from_pixbuf(pix(name,21))
            if abs(self.slide.get_value()-self.vol)>.9:self.slide.set_value(self.vol)
            self.vlabel.set_text(str(self.vol))
    def async_io(self,work,done):
        import threading
        def f():
            try:result=work()
            except Exception:return
            GLib.idle_add(lambda:(done(result),False)[1])
        threading.Thread(target=f,daemon=True).start()
    def watch_sound(self):
        if not SOUND_ENABLED or self._pulse is not None:return
        try:
            self._pulse=sp.Popen(['pactl','subscribe'],stdin=DEVNULL,stdout=sp.PIPE,stderr=DEVNULL,env={**os.environ,'LC_ALL':'C'},bufsize=0)
            def pulse(fd,cond):
                try:
                    data=os.read(fd,8192)
                    if not data:raise OSError()
                except OSError:
                    self._pulse=None;return False
                if b"on sink " in data or b"on server " in data:
                    if self._volume_pending is None:self._volume_pending=later(120,self.sync_sound)
                return True
            GLib.io_add_watch(self._pulse.stdout.fileno(),GLib.PRIORITY_DEFAULT,GLib.IO_IN|GLib.IO_HUP|GLib.IO_ERR,pulse)
        except OSError:self._pulse=None
    def volume_scroll(self,w,e):
        ok,d=e.get_scroll_direction()
        if ok:delta=1 if d in (Gdk.ScrollDirection.UP,Gdk.ScrollDirection.RIGHT) else -1
        else:
            _,dx,dy=e.get_scroll_deltas()
            if dy==0:return False
            delta=1 if dy<0 else -1
        self.set_volume(self.vol+delta*3)
        return True
    def toggle_mute(self):
        self.muted=not self.muted
        self.refresh_audio()
        if SOUND_ENABLED:run('pactl','set-sink-mute','@DEFAULT_SINK@','1' if self.muted else '0')
    def set_volume(self,n):
        n=max(0,min(100,round(n)))
        if n==self.vol:return
        self.vol=n
        if self.muted and n>0:self.toggle_mute()
        self.refresh_audio()
        if not SOUND_ENABLED:return
        if not getattr(self,'_upvol',0):
            def update():
                self._upvol=0
                run('pactl','set-sink-volume','@DEFAULT_SINK@',str(self.vol)+'%')
            self._upvol=later(54,update)
    def pin(self,key,stay=False):
        p=list(self.cfg['pinned'])
        if key in p:p.remove(key)
        elif key in self.apps:p.append(key)
        self.cfg['pinned']=p
        self._task_order=[]
        if not stay:self.hide()
        self.save();self.render_tasks()
    def launch(self,key,new=False):
        if key not in self.apps:
            self.hide();return
        name,ico,action,words=self.apps[key]
        self.hide()
        if isinstance(action,str):
            later(20,self.command,action)
            return
        if TEST and key in ['workbuddy','firefox','router','sogou','capture']:
            (HOME/'actions').open('a').write(key+'\n')
            return
        if not new and key in ('workbuddy','firefox','browser') and self.groups.get(key):
            self.focus(self.groups[key][0])
            return
        if isinstance(action,Gio.AppInfo):
            try:
                with app_cpus():action.launch([],Gdk.Display.get_default().get_app_launch_context())
            except GLib.Error:notice('无法启动',name)
        else:
            cmd=list(action)
            if key=='notes' and new:cmd.extend(['--opening-mode=window'])
            if key in ('firefox','browser') and new:cmd.append('--new-window')
            if key=='capture':later(240,run,*cmd)
            else:run(*cmd)
        if key in self.tasks:
            b=self.tasks[key][0]
            mark(b,'opening',True)
            later(800,mark,b,'opening',False)
    def command(self,action):
        if re.fullmatch(r'(?:slot|new)[1-9]',action):
            self.hide()
            slot=int(action[-1])-1
            if slot<len(self.visible_ids):
                key=self.visible_ids[slot]
                if key=='more':self.show_overflow()
                elif action.startswith('new') and key in self.apps:self.launch(key,True)
                else:self.task_click(key)
            return
        if action=='quit':self.exit_shell();return
        if action=='hide':self.hide();return
        if action=='reload':
            self._task_order=[];self.cfg=params();self.save(True)
            return
        if action=='soundout':self.sound_output();return
        if action=='computer':self.hide();self.show_computer();return
        if action in START_SETTINGS-{'display','sound'}:
            self.hide()
            self.show_settings(action)
            return
        if action=='desktop':self.show_desktop();return
        if action=='input':self.input_toggle();return
        if action=='refresh':run('/opt/m6-shell/bin/xfdesktop-m6','--reload');return
        if action==self.opened:
            self.hide();return
        self.hide()
        if action in ('start','search'):self.open_start(action)
        elif action=='quick':self.quick()
        elif action=='date':self.date_view()
        elif action=='menu':self.show_shortcuts()
        elif action=='windows':self.show_group(None)
        elif action=='power':self.power()
        elif action=='run':self.run_dialog()
    def hide(self,*_):
        self.popup_stamp+=1
        self.close_start_actions(focus=False)
        self.cancel_drag()
        if not self.overlay:return
        if self.opened=='date':self.leave_notifications()
        self.opened=''
        self._search_serial+=1
        overlay,self.overlay=self.overlay,None
        self.release_guard()
        if overlay in self.popup_cache.values():overlay.hide()
        else:overlay.destroy()
        mark(self.go,'active',False)
        mark(self.sbutton,'active',False)
        if getattr(self,'_invalidate_on_hide',False):
            self.invalidate_start()
    def pop(self,kind,content,pos='center',focus=None,anchor=None):
        self.hide()
        self.opened=kind
        if kind in ('start','search'):cache_key='start'
        elif kind in ('quick','date'):cache_key=kind
        else:cache_key=None
        if cache_key and cache_key in self.popup_cache:
            w=self.overlay=self.popup_cache[cache_key]
            self.reveal(w,kind,focus)
            return
        w=self.overlay=layer('flyout',LS.Layer.OVERLAY,(EDGE.BOTTOM,),0,True)
        if pos in ('start','anchor','point'):
            LS.set_anchor(w,EDGE.LEFT,True)
            left=11
            if pos=='point':
                width=content.get_preferred_width()[1] or 200
                left=max(10,min(self.monitor_size()[0]-width-14,round(anchor)-width//2))
            if pos=='anchor' and anchor is not None:
                xy=anchor.translate_coordinates(self.bar,0,0) or (0,0)
                width=content.get_preferred_width()[1] or 340
                left=max(10,min(self.monitor_size()[0]-width-14,xy[0]+anchor.get_allocated_width()//2-width//2))
            LS.set_margin(w,EDGE.LEFT,max(0,left-10))
        elif pos=='end':
            LS.set_anchor(w,EDGE.RIGHT,True)
            LS.set_margin(w,EDGE.RIGHT,1)
        frame=box(v=True)
        frame.set_margin_start(10);frame.set_margin_end(10)
        frame.set_margin_top(9);frame.set_margin_bottom(9)
        card=pack(frame,box('card',v=True))
        pack(card,content,True)
        w.add(frame)
        # The compositor can report focus-out during pointer movement.
        # Only a real outside click, Escape or a command should dismiss a flyout.
        w.connect('key-press-event',self.key)
        if cache_key:self.popup_cache[cache_key]=w
        self.reveal(w,kind,focus)
    def connect_guard(self):
        self.guard_proc=None
        self.guard_ready=False
        self.guard_id=0
        self.guard_native=False
        try:
            proc=sp.Popen([str(UI/'bin/m6-dismiss')],stdin=sp.PIPE,stdout=sp.PIPE,stderr=DEVNULL,bufsize=0)
        except OSError:return
        self.guard_proc=proc
        def event(fd,cond):
            try:tokens=os.read(fd,256)
            except OSError:tokens=b''
            if not tokens:
                if self.guard_native:self.hide()
                self.guard_ready=False
                self.guard_proc=None
                proc.poll()
                return False
            for i in tokens:
                if i==0:self.guard_ready=True
                elif self.guard_native and i==self.guard_id:self.hide()
            return True
        GLib.io_add_watch(proc.stdout.fileno(),GLib.PRIORITY_HIGH,GLib.IO_IN|GLib.IO_HUP|GLib.IO_ERR,event)
    def release_guard(self):
        if self.guard_native:
            self.guard_native=False
            try:self.guard_proc.stdin.write(bytes([0]))
            except (AttributeError,OSError):pass
        elif hasattr(self,'guard'):self.guard.hide()
    def ensure_guard(self):
        if self.guard_ready and self.guard_proc and self.guard_proc.poll() is None:
            self.guard_id=self.guard_id%255+1
            try:
                self.guard_proc.stdin.write(bytes([self.guard_id]))
                self.guard_native=True
                return
            except OSError:self.guard_ready=False
        if not hasattr(self,'guard'):
            surface=self.guard=layer('dismiss',LS.Layer.TOP,(EDGE.TOP,EDGE.BOTTOM,EDGE.LEFT,EDGE.RIGHT),0,False)
            surface.set_app_paintable(True)
            catcher=Gtk.EventBox(visible_window=False)
            catcher.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.TOUCH_MASK)
            surface.add(catcher)
            catcher.connect('button-press-event',lambda *_:(self.hide(),True)[1])
            catcher.connect('touch-event',lambda *_:(self.hide(),True)[1])
        self.guard.show_all()
    def reveal(self,w,kind,focus):
        self.ensure_guard()
        if getattr(w,'_shown_once',False):w.show()
        else:
            w.show_all()
            w._shown_once=True
        if focus:focus.grab_focus()
        mark(self.go,'active',kind=='start')
        mark(self.sbutton,'active',kind=='search')
    def key(self,w,e):
        if getattr(self,'start_fly',None):
            key=e.keyval
            if key==Gdk.KEY_Escape:return self.close_start_actions()
            buttons=self.action_buttons
            idx=next((i for i,b in enumerate(buttons) if b.has_focus()),0)
            if key in (Gdk.KEY_Return,Gdk.KEY_KP_Enter,Gdk.KEY_space):
                buttons[idx].clicked()
            elif key in (Gdk.KEY_Down,Gdk.KEY_Up,Gdk.KEY_Tab,Gdk.KEY_ISO_Left_Tab):
                step=-1 if key in (Gdk.KEY_Up,Gdk.KEY_ISO_Left_Tab) else 1
                buttons[(idx+step)%len(buttons)].grab_focus()
            elif key in (Gdk.KEY_Home,Gdk.KEY_End):
                buttons[0 if key==Gdk.KEY_Home else -1].grab_focus()
            return True
        if e.keyval==Gdk.KEY_Escape:
            if self.opened=='tray-menu':
                self.tray_view();return True
            if self.opened=='soundout':
                self.quick();return True
            if self.drag_pin:
                self.cancel_drag()
            elif self.opened in ('start','search') and self.search.has_focus() and self.search_composing:
                return False
            else:self.hide()
            return True
        if self.opened in ('start','search'):
            if e.keyval in (Gdk.KEY_Menu,Gdk.KEY_F10) and (e.keyval==Gdk.KEY_Menu or e.state & Gdk.ModifierType.SHIFT_MASK):
                if self.start_stack.get_visible_child_name()=='results':
                    r=self.results_list.get_selected_row()
                    if r:
                        if hasattr(r,'local_path'):return self.file_context(r,None,r.local_path)
                        return self.start_context(r,None,r.appkey)
            # Let the Chinese input method handle arrows and Enter while a
            # preedit is active. Do not launch an app when accepting a word.
            if self.search.has_focus() and self.search_composing:return False
            key=e.keyval
            arrow=key in (Gdk.KEY_Down,Gdk.KEY_KP_Down,Gdk.KEY_Up,Gdk.KEY_KP_Up)
            if any(e.state & m for m in (Gdk.ModifierType.CONTROL_MASK,Gdk.ModifierType.MOD1_MASK,Gdk.ModifierType.SUPER_MASK)):
                return False
            on_entry=self.search.has_focus()
            selected=self.results_list.get_selected_row()
            on_row=bool(selected and selected.has_focus())
            if on_entry and key in (Gdk.KEY_Return,Gdk.KEY_KP_Enter):
                self.launch_first();return True
            if on_entry and key in (Gdk.KEY_Down,Gdk.KEY_KP_Down) and self.start_stack.get_visible_child_name()!='results':
                self.results('')
                first=self.results_list.get_selected_row()
                if first:first.grab_focus()
                return True
            if self.start_stack.get_visible_child_name()=='results' and (on_entry or on_row):
                if on_row and key in (Gdk.KEY_Return,Gdk.KEY_KP_Enter):
                    self.launch_first();return True
                pages=(Gdk.KEY_Page_Down,Gdk.KEY_Page_Up)
                edgekeys=(Gdk.KEY_Home,Gdk.KEY_End)
                if arrow or key in pages or (on_row and key in edgekeys):
                    visible=[r for r in self.results_list.get_children() if r.weight<3]
                    if not visible:return True
                    current=visible.index(selected) if selected in visible else 0
                    if key in (Gdk.KEY_Down,Gdk.KEY_KP_Down):n=current+1
                    elif key in (Gdk.KEY_Up,Gdk.KEY_KP_Up):
                        if current==0:self.search.grab_focus();return True
                        n=current-1
                    elif key in edgekeys:n=0 if key==Gdk.KEY_Home else len(visible)-1
                    else:
                        height=max(36,visible[current].get_allocation().height)
                        page=max(1,int(self.results_scroll.get_vadjustment().get_page_size()/height)-1)
                        n=current+(page if key==Gdk.KEY_Page_Down else -page)
                    target=visible[max(0,min(n,len(visible)-1))]
                    self.results_list.select_row(target)
                    target.grab_focus()
                    return True
        return False

    def invalidate_start(self):
        if self.opened in ('start','search'):
            self._invalidate_on_hide=True
            return
        self._invalidate_on_hide=False
        layer_window=self.popup_cache.pop('start',None)
        if layer_window:layer_window.destroy()
        elif self.start_cache is not None:self.start_cache.destroy()
        self.start_cache=None
    def prepare_start(self):
        width,height=self.monitor_size()
        mode=(min(610,width-36),min(638,height-self.cfg['bar']-50))
        if self.start_cache and getattr(self,'start_mode',None)==mode:return
        self.invalidate_start()
        self.start_mode=mode
        compact=mode[1]<585
        self.start_cache=Gtk.Overlay()
        content=box('startbody',v=True)
        self.start_cache.add(content)
        self.start_fly=None
        content.set_size_request(*mode)
        inner=pack(content,box('startin',v=True,gap=14),True)
        entrywrap=pack(inner,Gtk.Overlay())
        self.search=style(Gtk.SearchEntry(),'appsearch')
        entrywrap.add(self.search)
        hint_text='搜索应用、设置和文档' if self.cfg['localFiles'] else '搜索应用和设置'
        hint=label(hint_text,'muted')
        hint.set_margin_start(42)
        hint.set_halign(A.START)
        hint.set_valign(A.CENTER)
        hint.set_no_show_all(True)
        entrywrap.add_overlay(hint)
        entrywrap.set_overlay_pass_through(hint,True)
        self.search.set_tooltip_text(hint_text+'  ·  支持拼音搜索应用')
        self.search.get_accessible().set_name(hint_text)
        self.search_composing=False
        def composition(entry,text):
            self.search_composing=bool(text)
            hint.set_visible(not entry.get_text() and not text)
        self.search.connect('preedit-changed',composition)
        self.search.connect('changed',lambda e:hint.set_visible(not e.get_text() and not self.search_composing))
        self.search_hint=hint
        hint.show()
        self.search.connect('changed',self.search_changed)
        self.search.connect('stop-search',self.hide)
        self.search.connect('activate',lambda *_:self.launch_first())
        self.start_stack=stack=Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        pack(inner,stack,True)
        page=box(v=True,gap=8)
        head=pack(page,box(gap=8))
        pack(head,label('已固定','section'),True)
        end(head,btn(row('appmenu','所有应用','@right',cls='small'),lambda:self.results(''),'secondary'))
        self.start_compact=compact
        self.start_columns=6 if mode[0]>=540 else 5 if mode[0]>=466 else 4
        self.start_capacity=self.start_columns*2
        self.tile_height=76 if compact else 89
        self.page_nav=pack(head,box(gap=3))
        self.page_prev=pack(self.page_nav,btn(icon('left',14),lambda:self.turn_start(-1),'pagebtn','上一页'))
        self.page_label=pack(self.page_nav,label('','small',.5))
        self.page_next=pack(self.page_nav,btn(icon('right',14),lambda:self.turn_start(1),'pagebtn','下一页'))
        self.page_nav.show_all()
        self.page_nav.set_no_show_all(True)
        self.start_grid=pack(page,Gtk.Grid(column_homogeneous=True,row_homogeneous=True,row_spacing=3,column_spacing=2))
        self.start_grid.set_size_request(-1,self.tile_height*2+3)
        self.fill_start()
        self.rec_head=folders=pack(page,box(gap=5))
        folders.set_margin_top(4 if compact else 12)
        self.rec_title=pack(folders,label('常用位置','section'),True)
        end(folders,btn(row(None,'最近使用','@right',cls='small'),lambda:self.launch('recent'),'secondary'))
        self.places=pack(page,Gtk.Grid(column_homogeneous=True,row_spacing=3,column_spacing=6),True)
        self.rec_signature=None
        self.fill_places()
        stack.add_named(page,'pinned')
        resultpage=box(v=True,gap=10)
        controls=pack(resultpage,box(gap=5))
        self.section=pack(controls,label("所有应用",'section'),True)
        self.section.set_no_show_all(True)
        self.tabs=pack(controls,box(gap=6),True)
        self.tab_buttons={}
        categories=[('all','全部'),('app','应用'),('setting','设置')]
        if self.cfg['localFiles']:categories.extend([('file','文件'),('folder','文件夹')])
        for key,text in categories:
            self.tab_buttons[key]=pack(self.tabs,btn(text,lambda k=key:self.filter_search(k),'searchtab'))
        self.tabs.show_all()
        self.tabs.set_no_show_all(True)
        self.search_scope='all'
        end(controls,btn(row('left','返回',size=13,cls='small'),self.reset_search,'secondary'))
        scroll=pack(resultpage,Gtk.ScrolledWindow(),True)
        scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        self.results_list=style(Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE),'results')
        self.results_list.connect("row-activated",lambda _,r:self.launch_row(r))
        self.results_list.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.results_list.connect('button-press-event',self.result_context)
        self.results_scroll=scroll
        self.empty_label=placeholder=label('没有找到匹配的项目','muted',.5)
        placeholder.set_valign(A.START)
        placeholder.set_margin_top(22)
        placeholder.show()
        self.results_list.set_placeholder(placeholder)
        self.prepare_app_rows()
        scroll.add(self.results_list)
        stack.add_named(resultpage,'results')
        footer=pack(content,box('footer',gap=8))
        pack(footer,btn(row('user',PRODUCT,size=21),lambda:self.launch('home'),'userbtn','个人文件夹'))
        pack(footer,box(),True)
        for im,action,tip in [('brush','personal','个性化'),('settings','settings','设置'),('power','power','电源')]:
            pack(footer,btn(icon(im,20),lambda a=action:self.launch(a) if a=='home' else self.command(a),'sidebtn',tip))
        content.show_all()
    def reset_search(self,show_all=False):
        self.search_scope='all'
        self._search_serial+=1
        if self.active_query!=('','all'):self.active_query=None
        if self.search.get_text():self.search.set_text('')
        if show_all:self.results('')
        else:self.start_stack.set_visible_child_name("pinned")
        self.search.grab_focus()
    def open_start(self,kind):
        self.prepare_start()
        if self._start_page:self._start_page=0;self.fill_start()
        if self.cfg['showRecent']:self.fill_places()
        self.reset_search(kind=='search')
        self.search_hint.show()
        self.pop(kind,self.start_cache,self.cfg['position'] if self.cfg['position']=='center' else 'start',self.search)
    def search_changed(self,entry):
        if entry!=getattr(self,'search',None):return
        q=entry.get_text().strip()
        if q:self.results(q)
        else:
            self._search_serial+=1
            self.active_query=None
            self.search_scope='all'
            self.start_stack.set_visible_child_name('pinned')
    def prepare_app_rows(self):
        # Build widgets once per app inventory, never during key repeat.
        clear(self.results_list)
        self.result_apps=self.apps
        self.result_rows=[]
        self.file_rows=[]
        self.active_query=None
        for key,(name,image,cmd,keywords) in self.apps.items():
            item=Gtk.ListBoxRow()
            item.appkey=key
            item.connect('popup-menu',lambda w,k=key:self.start_context(w,None,k))
            item.fold=fold_text(name)
            item.lookup=' '.join((item.fold,key.casefold(),keywords.casefold()))
            item.weight=0
            item.kind='setting' if key in START_SETTINGS else 'folder' if key in FOLDER_KEYS else 'app'
            category={'app':'应用','setting':'设置','folder':'文件夹'}[item.kind]
            if key=='browser':category='硬件加速'
            if key=='firefox':category='原版浏览器'
            item.add(row(image,name,category,25,limit=29))
            self.result_rows.append(item)
            self.results_list.add(item)
        self.results_list.set_sort_func(lambda a,b:
            ((a.weight,a.fold)>(b.weight,b.fold))-((a.weight,a.fold)<(b.weight,b.fold)))
        self.results_list.set_filter_func(lambda item:item.weight<3)
        self.results_list.show_all()
    def filter_search(self,scope):
        self.search_scope=scope
        self.results(self.search.get_text())
        self.search.grab_focus()
    def results(self,text):
        q=fold_text(text)
        if self.result_apps is not self.apps:self.prepare_app_rows()
        scope=self.search_scope if q else 'all'
        if self.active_query!=(q,scope):
            self._search_serial+=1
            serial=self._search_serial
            self.section.set_visible(not q)
            self.tabs.set_visible(bool(q))
            for k,b in self.tab_buttons.items():mark(b,'selected',k==scope)
            self.empty_label.set_text('没有找到匹配的项目')
            for item in self.file_rows:item.destroy()
            self.file_rows=[]
            parts=q.split()
            for item in self.result_rows:
                match=scope in ('all',item.kind)
                item.weight=app_rank(q,parts,item.appkey,item.fold,item.lookup) if match else 3
            self.results_list.invalidate_sort()
            self.results_list.invalidate_filter()
            self.active_query=(q,scope)
            if q and self.cfg['localFiles'] and scope in ('all','file','folder'):
                def cancelled():return self._search_serial!=serial
                def search():
                    if cancelled():return
                    def ready(items):
                        if cancelled():return
                        self._loading_search=None
                        self.add_file_results(items,scope)
                        if getattr(self,'_enter_after_search',None)==serial:
                            self._enter_after_search=None
                            if not getattr(self,'start_fly',None):self.launch_first()
                    self.async_io(lambda:local_matches(HOME,q,16,cancelled,kind=scope),ready)
                self._loading_search=serial
                self.empty_label.set_text('正在搜索文件…')
                later(110,search)
        first=self.results_list.get_row_at_index(0)
        if first and first.weight<3:self.results_list.select_row(first)
        else:self.results_list.unselect_all()
        self.results_scroll.get_vadjustment().set_value(0)
        self.start_stack.set_visible_child_name('results')
    def result_context(self,listing,event):
        if event.button!=3:return False
        p=listing.get_toplevel().translate_coordinates(listing,int(event.x_root),int(event.y_root))
        if not p:return False
        item=listing.get_row_at_y(p[1])
        if not item:return False
        listing.select_row(item)
        if hasattr(item,'local_path'):return self.file_context(item,event,item.local_path)
        return self.start_context(item,event,item.appkey)
    def add_file_results(self,items,scope):
        had_choice=any(i.weight<3 for i in self.result_rows)
        for path,folder in items:
            if scope not in ('all','folder' if folder else 'file'):continue
            r=Gtk.ListBoxRow()
            r.local_path=path
            r.weight=2
            r.fold='\uffff%02d' % len(self.file_rows)
            r.connect('popup-menu',lambda w,p=path:self.file_context(w,None,p))
            line=box(gap=12)
            pack(line,icon(file_icon(path,folder),28))
            txt=pack(line,box(v=True,gap=1),True)
            pack(txt,label(path.name,limit=30))
            pack(txt,label('  ›  '.join(path.parent.relative_to(HOME).parts),'muted',limit=36))
            end(line,label('文件夹' if folder else '文件','muted'))
            r.add(line)
            r.set_tooltip_text(path.name)
            self.results_list.add(r);r.show_all()
            self.file_rows.append(r)
            if len(self.file_rows)>=(6 if scope=='all' else 12):break
        if not had_choice and self.file_rows:
            self.results_list.select_row(self.file_rows[0])
        if not had_choice and not self.file_rows:
            self.empty_label.set_text('未找到匹配项，请换个关键词试试')
    def open_file(self,path,locate=False):
        if not eligible_path(HOME,path):
            notice('找不到该项目','文件可能已移动或删除。')
            return
        self.hide()
        if not locate and path.is_dir():
            run('thunar','--window',str(path))
            return
        if not locate and path.suffix.casefold() in OPEN_TYPES:
            try:
                uri=path.as_uri()
                with app_cpus():Gio.AppInfo.launch_default_for_uri(uri,None)
                return
            except (GLib.Error,OSError,ValueError):pass
        run('thunar','--select',str(path))
    def file_context(self,widget,event,path):
        if event is not None and event.button!=3:return False
        actions=[]
        if path.is_dir() or path.suffix.casefold() in OPEN_TYPES:
            actions.append(('open','打开',lambda:self.open_file(path)))
        actions.append(('files','打开文件所在位置',lambda:self.open_file(path,True)))
        actions.append(('doc','复制路径',lambda:self.copy_value(str(path))))
        self.show_start_actions(widget,event,actions)
        return True
    def launch_row(self,r):
        if r is None or r.weight>=3:return
        if hasattr(r,'local_path'):self.open_file(r.local_path)
        else:self.launch(r.appkey)
    def launch_first(self):
        if self.start_stack.get_visible_child_name()=='results':
            choice=self.results_list.get_selected_row()
            if choice is None and self._search_serial==getattr(self,'_loading_search',None):
                self._enter_after_search=self._search_serial
                return
            self.launch_row(choice)
    def fill_places(self):
        if not self.start_cache:return
        recent=[]
        count=4 if self.start_compact else 6
        if self.cfg['showRecent']:
            try:
                view=Gtk.RecentManager.get_default()
                for record in sorted(view.get_items(),key=lambda item:item.get_modified(),reverse=True)[:45]:
                    if record.get_private_hint() or not record.is_local():continue
                    local=Gio.File.new_for_uri(record.get_uri()).get_path()
                    if not local:continue
                    path=Path(local)
                    if path not in recent and eligible_path(HOME,path) and path.is_file():recent.append(path)
                    if len(recent)>=count:break
            except (GLib.Error,ValueError,OSError):pass
        common=list(PLACES[:count-len(recent)]) if self.cfg['showPlaces'] else []
        items=recent+common
        if items==self.rec_signature:return
        self.rec_signature=items
        self.rec_title.set_text('推荐的项目' if recent or not common else '常用位置')
        clear(self.places)
        if not items:
            self.places.attach(btn('选择在“开始”中显示的项目',lambda:self.command('startsettings'),'place'),0,0,2,1)
        for i,k in enumerate(items):
            if isinstance(k,Path):
                line=box(gap=10)
                pack(line,icon(file_icon(k,False),30))
                desc=pack(line,box(v=True,gap=0),True)
                pack(desc,label(k.name,'placelabel',limit=15))
                pack(desc,label(k.parent.name,'muted',limit=15))
                b=btn(line,lambda p=k:self.open_file(p),'place',k.name)
                b.connect('button-press-event',self.file_context,k)
            else:
                name,img,*_=self.apps[k]
                b=btn(row(img,name,None,24,'placelabel'),lambda key=k:self.launch(key),'place')
                self.context_for(b,k)
            b.set_size_request(100,44 if self.start_compact else 51)
            self.places.attach(b,i%2,i//2,1,1)
        self.places.show_all()
    def copy_value(self,text,button=None):
        cb=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        cb.set_text(text,-1)
        if button:
            title=button.get_child()
            original=title.get_text()
            title.set_text('已复制')
            later(1400,lambda:title.set_text(original) if title.get_parent() else None)
    def show_group(self,key,context=False):
        kind='windows' if not key else 'group:'+key
        if kind==self.opened:self.hide();return
        body=box('padded',v=True,gap=4)
        body.set_size_request(348,-1)
        wins=self.groups.get(key,[]) if key else [w for w in self.screen.get_windows() if not w.is_skip_tasklist()]
        app=self.apps.get(key)
        title='任务视图' if not key else app[0] if app else '应用窗口'
        pack(body,label(title,'section'))
        if not wins and not key:pack(body,label('没有打开的窗口','muted'))
        target=body
        if len(wins)>6:
            wrap=pack(body,Gtk.ScrolledWindow(),True)
            wrap.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
            wrap.set_min_content_height(276)
            target=box(v=True,gap=4)
            wrap.add(target)
        for win in wins:
            h=pack(target,box(gap=3))
            im=self.apps.get(wfkey(win),('',None))[1] or win.get_icon(23,1) or 'grid'
            button=btn(row(im,task_title(win),size=24,limit=19),lambda w=win:self.focus(w),'listbtn',task_title(win))
            pack(h,button,True)
            mark(button,'selected',win.is_active())
            end(h,btn(icon('close',15),lambda w=win:self.close_win(w),'closebtn','关闭窗口'))
        if key and app:
            if wins:pack(body,Gtk.Separator())
            pack(body,btn(row('plus','新建窗口' if key in ('files','firefox','browser','notes','terminal') else '打开应用'),lambda:self.launch(key,True),'listbtn'))
            pack(body,btn(row('pin','从任务栏取消固定' if key in self.cfg['pinned'] else '固定到任务栏'),lambda:self.pin(key),'listbtn'))
            if key in ('browser','firefox'):
                pack(body,btn(row('settings','默认浏览器设置'),lambda:self.command('defaults'),'listbtn'))
            if key=='files':
                pack(body,Gtk.Separator())
                for folder in ('downloads','documents','desktop'):
                    name,symbol,*_=self.apps[folder]
                    pack(body,btn(row(symbol,name),lambda k=folder:self.launch(k),'listbtn'))
        if key and len(wins)==1:
            single=wins[0]
            pack(body,btn(row('max','向下还原' if single.is_maximized() else '最大化'),lambda:self.maximize(single),'listbtn'))
        if not key:
            pack(body,Gtk.Separator())
            pack(body,btn(row('desktop','显示桌面','Win+D'),self.show_desktop,'listbtn'))
            pack(body,btn(row('task','任务管理器','Ctrl+Shift+Esc'),lambda:self.launch('taskmgr'),'listbtn'))
        body.show_all()
        b=self.tasks.get(key,(None,))[0]
        self.pop(kind,body,'anchor' if b else 'center',anchor=b)
    def close_win(self,w):
        self.hide()
        try:w.close(event_time())
        except GLib.Error:pass
    def maximize(self,w):
        self.focus(w)
        try:w.set_maximized(not w.is_maximized())
        except GLib.Error:pass
    def show_shortcuts(self):
        body=box('padded',v=True,gap=1)
        body.set_size_request(295,-1)
        for im,text,k,hot in [('taskmgr','任务管理器','taskmgr','Ctrl+Shift+Esc'),('settings','设置','settings','Win+I'),
            ('brush','个性化','personal',None),('screen','显示设置','display',None),
            ('files','文件资源管理器','files','Win+E'),('terminal','终端','terminal','Win+T'),
            ('router','路由管理','router',None),('sogou','输入法设置','sogou',None),
            ('open','运行','run','Win+R'),
            ('desktop','显示桌面','desktop','Win+D')]:
            if k in ('files','desktop'):pack(body,Gtk.Separator())
            pack(body,btn(row(im,text,hot,size=19),lambda a=k:self.command(a) if a in ('desktop','run') else self.launch(a),'listbtn'))
        body.show_all()
        self.pop('menu',body,'anchor',anchor=self.go)
    def power(self):
        body=box('padded',v=True,gap=4)
        body.set_size_request(300,-1)
        pack(body,label('电源与系统','section'))
        pack(body,btn(row('power','打开系统重启页面','@right'),self.system_page,'listbtn'))
        pack(body,label('在路由管理页面确认后才会重启。','muted'))
        self.pop('power',body)
    def system_page(self):
        self.hide()
        if not TEST:run('firefox',LUCIPATH+'admin/system/reboot')
    def run_dialog(self):
        body=box('padded',v=True,gap=11)
        body.set_size_request(min(448,self.monitor_size()[0]-44),-1)
        head=pack(body,box(gap=1))
        pack(head,icon('terminal',24))
        pack(head,label('运行','section'),True)
        end(head,btn(icon('close',15),self.hide,'sidebtn','关闭'))
        pack(body,label('输入应用名称、网址或文件路径。','muted'))
        entry=pack(body,style(Gtk.Entry(placeholder_text='例如 calc、notepad、explorer'),'appsearch'))
        note=pack(body,label('','muted',limit=36))
        actions=pack(body,box(gap=8))
        actions.set_halign(A.END)
        def submit(*_):
            text=entry.get_text().strip()
            if not text:return
            aliases={'explorer':'files','explorer.exe':'files','notepad':'notes','notepad.exe':'notes',
                     'calc':'calc','calc.exe':'calc','cmd':'terminal','cmd.exe':'terminal','wt':'terminal',
                     'taskmgr':'taskmgr','control':'settings','ms-settings:':'settings','shell:mycomputerfolder':'computer',
                     'ms-settings:taskbar':'taskbar','ms-settings:personalization-start':'startsettings',
                     'ms-settings:network':'network','ms-settings:defaultapps':'defaults',
                     'ms-settings:about':'about','ms-settings:display':'display',
                     'ms-settings:sound':'sound','ms-settings:personalization':'personal',
                     'm6 浏览器':'browser','%userprofile%':'home'}
            key=aliases.get(text.casefold())
            if not key:
                for k,(name,_,action,_) in self.apps.items():
                    if text.casefold() in (k,name.casefold()) or isinstance(action,list) and text==Path(action[0]).name:
                        key=k;break
            if key:
                if key=='run':entry.set_text('');entry.grab_focus();return
                self.launch(key);return
            if re.match(r'^https?://[^\s]+$',text,re.I):
                self.hide()
                if not TEST:
                    with app_cpus():
                        try:Gio.AppInfo.launch_default_for_uri(text,None)
                        except GLib.Error:notice('无法打开网页','请在设置中选择默认浏览器。')
                return
            try:
                path=Path(os.path.expanduser(text))
                if not path.is_absolute():path=HOME/path
                if path.is_dir():
                    self.hide();run('thunar','--window',str(path));return
                if path.is_file():
                    self.hide();run('thunar','--select',str(path));return
            except (ValueError,OSError):pass
            note.set_text('找不到该项目，请检查名称或路径。')
            entry.grab_focus();entry.select_region(0,-1)
        entry.connect('activate',submit)
        pack(actions,btn('确定',submit,'primary'))
        pack(actions,btn('取消',self.hide,'secondary'))
        self.pop('run',body,'start',entry)
    def quick(self):
        self.check_link()
        if 'quick' in self.popup_cache and self.linked==self._quick_link:
            self.pop('quick',None,'end');self.refresh_audio();self.sync_sound();return
        old=self.popup_cache.pop('quick',None)
        if old:old.destroy()
        self._quick_link=self.linked
        body=box('quickbody',v=True)
        body.set_size_request(356,-1)
        grid=Gtk.Grid(row_spacing=15,column_spacing=11,column_homogeneous=True)
        main=pack(body,box('quickinner',v=True,gap=20))
        pack(main,grid)
        for i,(ic,text,key) in enumerate([('lan','有线网络' if self.linked else '网线未连接','network'),
                ('screen','显示设置','display'),('keyboard','输入法','sogou'),
                ('camera','截图','capture'),('volume','声音输出','soundout'),('brush','个性化','personal')]):
            group=box(v=True,gap=6)
            b=btn(icon(ic,22),lambda k=key:self.sound_output() if k=='soundout' else self.launch(k),'quickkey',text)
            b.set_size_request(-1,50)
            if i==0 and self.linked:mark(b,'connected',True)
            pack(group,b)
            pack(group,label(text,'small',.5))
            grid.attach(group,i%3,i//3,1,1)
        h=pack(main,box(gap=10))
        self.mute_icon=icon('mute' if self.muted else 'sound',21)
        pack(h,btn(self.mute_icon,self.toggle_mute,'sidebtn','静音或取消静音'))
        slider=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,100,1)
        slider.set_draw_value(False)
        slider.set_value(self.vol)
        slider.set_hexpand(True)
        self.vlabel=label(str(self.vol),'caption',.5)
        self.vlabel.set_width_chars(3)
        slider.connect('value-changed',lambda s:self.set_volume(s.get_value()))
        pack(h,slider,True)
        pack(h,self.vlabel)
        pack(h,btn(icon('right',15),self.sound_output,'sidebtn','选择声音输出设备'))
        footer=pack(body,box('quickfoot',gap=4))
        pack(footer,btn(row('router','路由管理',size=18),lambda:self.launch('router'),'userbtn'))
        end(footer,btn(icon('gear',19),lambda:self.command('settings'),'sidebtn','打开设置'))
        self.pop('quick',body,'end')
        self.slide=slider
        self.sync_sound()
    def sound_output(self):
        body=box(v=True,gap=10)
        body.set_size_request(370,-1)
        head=pack(body,box('soundhead',gap=6))
        pack(head,btn(icon('back',17),self.quick,'sidebtn','返回快捷设置'))
        pack(head,label('声音输出','section'),True)
        end(head,btn(icon('refresh',18),self.sound_output,'sidebtn','刷新设备'))
        items=pack(body,box('sounditems',v=True,gap=4))
        pack(items,label('正在查找输出设备…','muted'))
        footer=pack(body,box('quickfoot',gap=7))
        pack(footer,btn(row('gear','更多声音设置','@right',size=18),lambda:self.launch('sound'),'listbtn'),True)
        self.pop('soundout',body,'end')
        def read():
            try:
                info=json.loads(output('pactl','-f','json','list','sinks')) if SOUND_ENABLED else []
                current=output('pactl','get-default-sink') if info else ''
                return [(x['name'],x.get('description') or x['name'],x['name']==current)
                        for x in info if x.get('name') and x.get('name')!='auto_null']
            except (ValueError,TypeError,KeyError):return []
        def show(devices):
            if self.opened!='soundout' or body.get_toplevel()!=self.overlay:return
            clear(items)
            if not devices:
                pack(items,label('未发现声音输出设备','muted',.5))
            target=items
            if len(devices)>5:
                scroll=pack(items,Gtk.ScrolledWindow())
                scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
                scroll.set_min_content_height(284)
                target=box(v=True,gap=4)
                scroll.add(target)
            for name,desc,chosen in devices:
                if 'platform-hdmi' in name:
                    title='HDMI 显示器'
                    subtitle='通过 HDMI 线输出声音'
                    glyph='monitor'
                elif 'platform-es8389' in name:
                    title='耳机和音箱'
                    subtitle='使用设备的音频接口'
                    glyph='volume'
                else:
                    title=desc
                    subtitle='USB 音频设备' if 'usb-' in name else '音频输出'
                    glyph='sound'
                line=box('soundrow',gap=13)
                pack(line,icon(glyph,26))
                words=pack(line,box(v=True,gap=2),True)
                pack(words,label(title,'strong',limit=18))
                pack(words,label(subtitle,'muted',limit=20))
                if chosen:end(line,icon('check',18))
                button=pack(target,btn(line,lambda target=name:self.set_output(target,items),'sounddevice',title))
                mark(button,'selected',chosen)
            items.show_all()
        self.async_io(read,show)
    def set_output(self,name,widget):
        if not SOUND_ENABLED or not re.fullmatch('[a-zA-Z0-9_:.+-]{1,240}',name) or name.startswith('-'):return
        widget.set_sensitive(False)
        def switch():
            try:
                if sp.run(['pactl','set-default-sink',name],stdout=DEVNULL,stderr=DEVNULL,timeout=2).returncode:return False
                for i in range(5):
                    time.sleep(.07)
                    if output('pactl','get-default-sink',limit=.5)==name:return True
            except (OSError,sp.TimeoutExpired):pass
            return False
        def done(ok):
            if self.opened=='soundout' and widget.get_toplevel()==self.overlay:self.sound_output()
            if not ok:notice('未能切换输出设备','请确认音频设备仍然连接。')
            self.sync_sound()
        self.async_io(switch,done)
    def start_notifications(self):
        # Read only on demand. No additional notification log is kept.
        self.notice_bus=self.get_dbus_connection()
        if not self.notice_listener:
            self.notice_listener=self.notice_bus.signal_subscribe(
                'org.freedesktop.Notifications','org.freedesktop.DBus.Properties',
                'PropertiesChanged','/fr/emersion/Mako','fr.emersion.Mako',
                Gio.DBusSignalFlags.NONE,lambda *_:self.refresh_notices())
        # Load the session list after the calendar maps. A close invalidates
        # the deferred request, including when opened twice in succession.
        token=self.notice_token
        GLib.idle_add(lambda: self.refresh_notices() if self.notice_token==token else False)
    def leave_notifications(self):
        self.notice_token+=1
        if self.notice_listener:
            self.notice_bus.signal_unsubscribe(self.notice_listener)
            self.notice_listener=0
        self.notice_items={}
        if hasattr(self,'notification_box'):
            clear(self.notification_box)
            self.clear_button.hide()
    def refresh_notices(self):
        if self.opened!='date':return
        self.notice_token+=1
        token=self.notice_token
        bus=self.notice_bus
        values={}
        def got(conn,result,method):
            if self.notice_token!=token or self.opened!='date':return
            try:
                message=conn.call_finish(result)
                values[method]=message.unpack()[0] if message.get_size()<1048576 else []
            except (GLib.Error,TypeError,ValueError):
                values[method]=None
            if len(values)!=2:return
            self.render_notices(values['ListNotifications'],values['ListHistory'])
        for method in ('ListNotifications','ListHistory'):
            bus.call('org.freedesktop.Notifications','/fr/emersion/Mako','fr.emersion.Mako',
                     method,None,GLib.VariantType.new('(aa{sv})'),Gio.DBusCallFlags.NO_AUTO_START,900,None,got,method)
    def render_notices(self,active,history):
        import html
        def clean(text):
            return ' '.join(html.unescape(re.sub(r'<[^>]{1,200}>','',str(text or '')[:640])).split())
        entries={}
        for is_live,batch in ((True,active),(False,history)):
            for data in (batch or [])[:80]:
                n=data.get('id')
                if not isinstance(n,int) or n in entries or n in self.dismissed_notices:continue
                name=clean(data.get('app-name')) or '应用'
                if name=='IBus':continue
                if name=='M6 桌面':name='S800 桌面'
                subject=clean(data.get('summary'))
                detail=clean(data.get('body'))
                if not subject and not detail:continue
                entries[n]=(is_live,name,subject,detail,is_live and 'default' in (data.get('actions') or {}))
        clear(self.notification_box)
        self.clear_button.set_visible(bool(entries))
        self.notice_items=entries
        if not entries:
            empty='暂无通知' if active is not None or history is not None else '通知服务暂不可用'
            empty_row=pack(self.notification_box,box('noevents',gap=10))
            empty_row.set_halign(A.CENTER)
            pack(empty_row,icon('bell',20))
            pack(empty_row,label(empty,'muted'))
        for n,(is_live,name,subject,detail,opens) in list(entries.items())[:20]:
            card=pack(self.notification_box,box('notifyrow',v=True,gap=2))
            line=pack(card,box(gap=7))
            glyph={'S800 桌面':'monitor','WorkBuddy':'workbuddy','Firefox':'firefox',WEB_NAME:'browser',
                   '文件管理器':'files','记事本':'notes'}.get(name,'bell')
            pack(line,icon(glyph,18))
            pack(line,label(name,'caption',limit=15),True)
            if is_live:pack(line,label('新通知','newnote'))
            end(line,btn(icon('close',13),lambda k=n:self.dismiss_notice(k),'noticex','关闭通知'))
            text=box(v=True,gap=2)
            if subject:pack(text,label(subject,'strong',limit=22))
            if detail:pack(text,label(detail,'muted',limit=23))
            if opens:pack(card,btn(text,lambda k=n:self.open_notice(k),'noticeopen',subject))
            else:pack(card,text)
        self.notification_box.show_all()
        self.notification_scroll.get_vadjustment().set_value(0)
    def open_notice(self,n):
        self.hide()
        run('makoctl','invoke','-n',str(n),'default')
    def dismiss_notice(self,n=None):
        selected=[n] if n is not None else list(self.notice_items)
        if len(self.dismissed_notices)>1000:self.dismissed_notices=set(sorted(self.dismissed_notices)[-400:])
        self.dismissed_notices.update(selected)
        live=[k for k in selected if self.notice_items.get(k,(False,))[0]]
        def dismiss():
            for k in live:
                output('makoctl','dismiss','-n',str(k),'-h',limit=.5)
        if live:self.async_io(dismiss,lambda _:None)
        self.refresh_notices()
    def date_view(self):
        now=datetime.date.today()
        monitor_height=self.monitor_size()[1]
        if 'date' in self.popup_cache and now==self._date_page and self._date_h==monitor_height and not self._offset and self.chosen_date==now:
            self.pop('date',None,'end')
            self.start_notifications()
            return
        old=self.popup_cache.pop('date',None)
        if old:old.destroy()
        self._date_page=self.chosen_date=now
        self._date_h=monitor_height
        body=box('notifycenter',v=True,gap=3)
        body.set_size_request(376,-1)
        toprow=pack(body,box('notifyhead',gap=3))
        pack(toprow,label('通知','section'),True)
        self.clear_button=pack(toprow,btn('全部清除',self.dismiss_notice,'secondary','从本次桌面会话的通知中心清除'))
        self.clear_button.show_all()
        self.clear_button.set_no_show_all(True)
        self.clear_button.hide()
        self.notification_scroll=area=pack(body,Gtk.ScrolledWindow())
        area.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        area.set_min_content_height(max(55,min(207,monitor_height-470)))
        self.notification_box=box('notificationlist',v=True,gap=6)
        area.add(self.notification_box)
        pack(body,Gtk.Separator())
        cal=pack(body,box('calendar','newcal',v=True,gap=5))
        row1=pack(cal,box(gap=1))
        title=pack(row1,label('','section'),True)
        end(row1,btn('今天',lambda:draw(0,now),'secondary','回到今天'))
        surface=pack(cal,box(v=True,gap=5))
        def draw(offset,date=None):
            if date is not None:self.chosen_date=date
            self._offset=offset
            dt=self.chosen_date
            title.set_text(f"{dt.month}月{dt.day}日   星期{'一二三四五六日'[dt.weekday()]}")
            clear(surface)
            n=now.year*12+now.month-1+offset
            year,month=n//12,n%12+1
            h=pack(surface,box(gap=1))
            pack(h,label(f'{year}年{month}月','strong'),True)
            for s,t,k in [('up','上个月',-1),('down','下个月',1)]:
                b=pack(h,btn(icon(s,15),lambda d=k:draw(offset+d),'sidebtn',t))
                b.set_sensitive(12*2<=n+k<12*9999)
            grid=Gtk.Grid(column_homogeneous=True,row_spacing=1,column_spacing=2)
            pack(surface,grid)
            for i,ch in enumerate('一二三四五六日'):grid.attach(label(ch,'weekday',.5),i,0,1,1)
            first=datetime.date(year,month,1)
            first-=datetime.timedelta(days=first.weekday())
            for i in range(42):
                d=first+datetime.timedelta(days=i)
                delta=offset+(1 if d>datetime.date(year,month,1) else -1) if d.month!=month else offset
                b=btn(str(d.day),lambda day=d,off=delta:draw(off,day),'caldate')
                b.set_size_request(34,30 if monitor_height<760 else 35)
                b.set_halign(A.CENTER)
                b.get_accessible().set_name(f'{d.year}年{d.month}月{d.day}日')
                if d.month!=month:style(b,'dim')
                if d==now:style(b,'today')
                if d==self.chosen_date and d!=now:style(b,'selectedday')
                grid.attach(b,i%7,1+i//7,1,1)
            surface.show_all()
        draw(0)
        self.pop('date',body,'end')
        self.start_notifications()

    def show_settings(self,mode):
        if self.settings:
            self.goto(mode);self.settings.present()
            wins=self.groups.get('settings',[])
            if len(wins)==1:self.focus(wins[0])
            return
        win=self.settings=Gtk.ApplicationWindow(application=self,title='设置')
        win.set_icon(pix('settings',48))
        width,height=self.monitor_size()
        win.set_default_size(min(984,width-46),min(698,height-111))
        win.set_size_request(min(716,width-36),min(443,height-108))
        win.connect('destroy',self.settings_closed)
        win.connect('key-press-event',self.settings_key)
        layout=box('control',gap=0)
        win.add(layout)
        self.pref_history=[]
        self.pref_mode=None
        self.find_controls=[]
        self.resetting_find=False
        self.settings_narrow=width<860
        side=pack(layout,box('sidebar',v=True,gap=4))
        side.set_size_request(192 if self.settings_narrow else 221,-1)
        account=box('account',gap=11)
        pack(account,icon('user',43))
        who=pack(account,box(v=True,gap=2))
        pack(who,label(PRODUCT,'strong'))
        pack(who,label('本地账户','muted'))
        pack(side,btn(account,lambda:self.goto('about'),'accountbtn','关于此设备'))
        self.pref_search=find=pack(side,style(Gtk.SearchEntry(),'findsetting'))
        find.set_placeholder_text('查找设置')
        find.set_width_chars(10)
        find.get_accessible().set_name('查找设置')
        self.setting_preedit=False
        find.connect('preedit-changed',lambda _,txt:setattr(self,'setting_preedit',bool(txt)))
        find.connect('changed',self.setting_find)
        find.connect('activate',lambda *_:self.choose_setting())
        find.connect('stop-search',lambda *_:find.set_text(''))
        nav_scroll=pack(side,Gtk.ScrolledWindow(),True)
        nav_scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        pages=box(v=True,gap=3)
        nav_scroll.add(pages)
        self.nav={}
        self.nav_items=[('settings','screen','系统'),('network','lan','网络和 Internet'),
            ('personal','brush','个性化'),('defaults','appmenu','默认应用'),
            ('graphics','graphics','图形与性能'),('startsettings','start','开始菜单'),
            ('taskbar','desktop','任务栏'),('keys','keyboard','快捷键'),('about','info','关于')]
        for key,im,title in self.nav_items:
            self.nav[key]=pack(pages,btn(row(im,title,size=20),lambda a=key:self.goto(a),'nav'))
        end(side,btn(row('taskmgr','任务管理器',size=18),lambda:self.launch('taskmgr'),'nav'))
        main=pack(layout,box(v=True),True)
        top=pack(main,box('titleband',gap=9))
        self.back_button=pack(top,btn(icon('back',18),self.pref_back,'backbutton','返回  Alt + ←'))
        self.pref_title=pack(top,label('','page-title'),True)
        scroll=self.content_scroll=pack(main,Gtk.ScrolledWindow(),True)
        scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        self.detail=box('detail',v=True,gap=7)
        self.detail.set_valign(A.START)
        scroll.add(self.detail)
        self.goto(mode)
        win.show_all();win.present()
        self.nav[mode].grab_focus()
    def settings_key(self,w,e):
        entry=self.pref_search
        if entry.has_focus() and self.setting_preedit:return False
        if e.state & Gdk.ModifierType.CONTROL_MASK and e.keyval in (Gdk.KEY_f,Gdk.KEY_F):
            entry.grab_focus();entry.select_region(0,-1);return True
        if e.state & Gdk.ModifierType.MOD1_MASK and e.keyval==Gdk.KEY_Left:
            self.pref_back();return True
        if e.keyval==Gdk.KEY_Escape:
            if entry.get_text():entry.set_text('')
            else:w.destroy()
            return True
        if entry.has_focus() and entry.get_text() and self.find_controls:
            if e.keyval in (Gdk.KEY_Return,Gdk.KEY_KP_Enter):
                self.choose_setting();return True
            if e.keyval in (Gdk.KEY_Down,Gdk.KEY_Up):
                self.find_index=(self.find_index+(1 if e.keyval==Gdk.KEY_Down else -1))%len(self.find_controls)
                self.select_setting()
                return True
        return False
    def pref_back(self):
        if self.pref_search.get_text():self.pref_search.set_text('')
        elif self.pref_history:self.goto(self.pref_history.pop(),back=True)
        elif self.pref_mode!='settings':self.goto('settings',back=True)
    def select_setting(self):
        for i,(b,fn) in enumerate(self.find_controls):
            mark(b,'chosen',self.find_index==i)
        if self.find_controls:
            b=self.find_controls[self.find_index][0]
            adj=self.content_scroll.get_vadjustment()
            y=b.get_allocation().y
            adj.clamp_page(y,y+b.get_allocated_height())
    def choose_setting(self):
        if self.setting_preedit:return
        if self.pref_search.get_text() and self.find_controls:
            self.find_controls[self.find_index][1]()
    def setting_find(self,entry):
        if self.resetting_find:return
        query=fold_text(entry.get_text())
        if not query:
            if self.pref_mode:self.goto(self.pref_mode,back=True)
            return
        self.back_button.set_sensitive(True)
        self.pref_title.set_text('搜索结果')
        clear(self.detail)
        for b in self.nav.values():mark(b,'selected',False)
        self.find_controls=[]
        self.find_index=0
        selected=[]
        for k,im,title in self.nav_items:
            _,_,_,keys=self.apps[k]
            selected.append((k,im,title,keys,lambda target=k:self.goto(target)))
        for k in ('display','sound','sogou','router','taskmgr','files'):
            title,im,_,keys=self.apps[k]
            selected.append((k,im,title,keys,lambda target=k:self.launch(target)))
        for k,im,title,words,fn in sorted(selected,key=lambda s:not fold_text(s[2]).startswith(query)):
            if all(x in fold_text(title+' '+words) for x in query.split()):
                b=self.option(im,title,None,fn)
                self.find_controls.append((b,fn))
        if not self.find_controls:
            pack(self.detail,label('没有找到设置，请试试“声音”“网络”或“壁纸”。','muted'))
        self.detail.show_all()
        self.content_scroll.get_vadjustment().set_value(0)
        self.select_setting()
    def settings_closed(self,*_):
        self.settings=None
        self.schedule_tasks()
    def option(self,sym,name,note,run_action=None,ctrl=None):
        b=box('option',gap=14)
        if sym:pack(b,icon(sym,22))
        t=pack(b,box(v=True,gap=3),True)
        t.set_valign(A.CENTER)
        pack(t,label(name,'optionname'))
        if note:pack(t,label(note,'muted',0,31))
        if ctrl is not None:
            ctrl.set_valign(A.CENTER)
            end(b,ctrl)
        elif run_action:
            end(b,icon('right',15))
        if run_action:return pack(self.detail,btn(b,run_action,'optionbtn'))
        return pack(self.detail,style(b,'optionbg'))
    def set_cfg(self,k,v):
        if k=='pinned':self._task_order=[]
        self.cfg[k]=v;self.save(True)
    def toggle(self,key):
        w=Gtk.Switch(active=self.cfg[key])
        w.connect('notify::active',lambda s,_:self.set_cfg(key,s.get_active()))
        return w
    def combo(self,items,value,callback):
        c=Gtk.ComboBoxText()
        for v,title in items:c.append(str(v),title)
        c.set_active_id(str(value))
        c.connect('changed',lambda w:callback(w.get_active_id()))
        return c
    def write_desktop(self,key,typ,value):
        args=['xfconf-query','-c','xfce4-desktop','-p',key,'-n','-t',typ,'-s',str(value)]
        try:sp.run(args,check=True,timeout=2,stdout=DEVNULL,stderr=DEVNULL);return True
        except (sp.SubprocessError,OSError):notice('未能保存桌面设置');return False
    def apply_wall(self,path):
        path=Path(path)
        if not path.is_file():return
        if not GdkPixbuf.Pixbuf.get_file_info(str(path)):
            notice('不支持这张图片，请换一张。');return
        mon='HEADLESS-1' if TEST else 'HDMI-A-1'
        keys=['/backdrop/screen0/monitor'+mon+'/workspace0/']
        if not TEST:keys.append('/backdrop/screen0/monitorHEADLESS-1/workspace0/')
        for k in keys:
            self.write_desktop(k+'image-style','int',5)
            if not self.write_desktop(k+'last-image','string',path):return
        self.cfg['wallpaper']=str(path);self.save()
        if self.settings:self.goto('personal')
    def browse(self):
        dialog=Gtk.FileChooserDialog(title='选择桌面背景',transient_for=self.settings,action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons('取消',Gtk.ResponseType.CANCEL,'选择图片',Gtk.ResponseType.ACCEPT)
        dialog.set_current_folder(str(HOME/'图片'))
        filt=Gtk.FileFilter();filt.set_name('图片文件');filt.add_pixbuf_formats();dialog.add_filter(filt)
        choice=dialog.run()
        path=dialog.get_filename()
        dialog.destroy()
        if choice==Gtk.ResponseType.ACCEPT and path:self.apply_wall(path)
    def output_mode(self):
        op=Gdk.Display.get_default().get_monitor(0)
        width,height=self.monitor_size()
        try:
            display=next(d for d in json.loads(output('wlr-randr','--json',limit=.8)) if d['enabled'])
            m=next(m for m in display['modes'] if m.get('current'))
            hz=round(float(m['refresh']),2)
            if abs(hz-round(hz))<.01:hz=round(hz)
            return int(m['width']),int(m['height']),hz,float(display['scale'])
        except (StopIteration,TypeError,KeyError,ValueError):
            scale=op.get_scale_factor() if op else 1
            return width*scale,height*scale,op.get_refresh_rate()/1000 if op else 0,scale
    def graphics_page(self):
        body=self.detail
        accel=Path('/opt/m6-accel')
        gpu=Path('/sys/class/devfreq/fb000000.gpu')
        live=False
        try:
            pid=int(os.getenv('LABWC_PID','0'))
            if pid>0:
                proc=Path('/proc')/str(pid)
                if proc.stat().st_uid==os.getuid() and (proc/'comm').read_text().strip()=='labwc':
                    for fd in (proc/'fd').iterdir():
                        try:
                            if os.readlink(fd)=='/dev/mali0':live=True;break
                        except OSError:pass
        except (ValueError,OSError):pass
        info=pack(body,box('machine','gpumachine',gap=15))
        pack(info,icon('graphics',56))
        txt=pack(info,box(v=True,gap=2),True)
        pack(txt,label('ARM Mali-G610','strong'))
        width,height,hz,scale=self.output_mode()
        size=f'{width} × {height}'
        if hz>0:size+=f'   ·   {hz:g} Hz'
        size+=f'   ·   缩放 {scale:.0%}'
        pack(txt,label(size,'muted'))
        badge=label('桌面硬件加速已开启' if live else '桌面使用软件合成','hwyes' if live else 'hwno',.5)
        badge.set_valign(A.CENTER)
        end(info,btn(icon('right',15),lambda:self.launch('display'),'sidebtn','调整分辨率、缩放和刷新率'))
        end(info,badge)
        stats=pack(body,box(gap=9,homogeneous=True))
        stats.set_tooltip_text('最近 30 秒的系统负载，每秒更新一次')
        cards=[]
        for text,color in [('GPU','#1672dc'),('CPU','#00826e'),('内存','#7958c9')]:
            card=pack(stats,box('metric',v=True,gap=1),True)
            title=pack(card,box(gap=1))
            pack(title,label(text,'metricname'))
            v=end(title,label('—','metricval',1))
            outer=pack(card,Gtk.Overlay())
            outer.set_size_request(75,38)
            outer.add(Gtk.Box())
            graph=Gtk.Image();outer.add_overlay(graph)
            outer.set_overlay_pass_through(graph,True)
            caption=pack(card,label('正在读取','metriccap',0,17))
            cards.append((v,graph,caption,color,[]))
        def draw(n,val,text):
            value,graph,caption,color,history=cards[n]
            caption.set_text(text)
            value.set_text('—' if val is None else f'{val:.0f}%')
            if val is None:return
            history.append(min(100,max(0,val)))
            if len(history)>31:history.pop(0)
            # Draw a small antialiased line directly in memory. No SVG helpers or child processes on each sample.
            w,h=max(75,min(450,graph.get_parent().get_allocated_width())),36
            white=bytes((255,255,255))
            raw=bytearray(white*(w*h))
            rgb=tuple(bytes.fromhex(color[1:]))
            grid=bytes((233,238,245))*w
            for y in (2,17,34):raw[y*w*3:(y+1)*w*3]=grid
            pal=[bytes(round(255+(c-255)*v/100) for c in rgb) for v in [*range(18),*range(18,101,2)]]
            for x in range(w):
                index=(w-1-x)*30/(w-1)
                if index>len(history)-1 and x<w-3:continue
                k=int(index);frac=index-k
                level=history[-1-k]*(1-frac)+history[max(-len(history),-2-k)]*frac
                y0=33-level*.3
                if x==0 or index+30/(w-1)>len(history)-1:last_y=y0
                top,bottom=min(last_y,y0),max(last_y,y0)
                for y in range(max(0,int(top)-1),h):
                    dist=max(top-y,y-bottom,0)
                    if dist<1.52:alpha=round(min(1,1.52-dist)*100)
                    elif y>y0:alpha=round(17-13*(y-y0)/(h-y0))
                    else:continue
                    i=(y*w+x)*3
                    raw[i:i+3]=pal[alpha if alpha<18 else 18+(alpha-18)//2]
                last_y=y0
            graph.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(raw)),GdkPixbuf.Colorspace.RGB,False,8,w,h,w*3))
        state=pack(body,box('gpuvideo',gap=13))
        pack(state,icon('player',28))
        details=pack(state,box(v=True,gap=2),True)
        pack(details,label('视频解码','optionname'))
        video=pack(details,label('正在读取','muted',0,43))
        video.set_tooltip_text('S800 浏览器和本地播放器支持 8 位 H.264、HEVC、VP9、VP8 和 AV1 硬件解码。\n这里显示整台设备的硬件解码活动。')
        end(state,btn('打开视频',lambda:self.launch('player'),'secondary'))
        pack(body,label('应用硬件加速','prefhead'))
        flagdir=HOME/'.config/m6-graphics'
        def switch_app(key,name,sym,note,parent=None):
            file=flagdir/(key+'-cpu')
            available=(accel/'active').is_file() and not (accel/(key+'-cpu')).exists()
            if key=='web-video':
                available=available and (accel/'web/native/ready').is_file() and all(os.access(i,os.R_OK|os.W_OK) for i in ('/dev/mpp_service','/dev/dma_heap/system'))
            row=pack(body,box('option','optionbg','gpuoption',gap=14))
            pack(row,icon(sym,23))
            column=pack(row,box(v=True,gap=2),True)
            pack(column,label(name,'optionname'))
            caption=pack(column,label(note,'muted',0,36))
            w=end(row,Gtk.Switch())
            w.set_valign(A.CENTER)
            w.get_accessible().set_name(name)
            def sync(*_):
                enabled=available and (parent is None or parent.get_active())
                w.blocked=True
                w.set_sensitive(enabled)
                w.set_active(enabled and not file.exists())
                w.blocked=False
                caption.set_text(('系统当前使用兼容模式' if not available else '请先开启 S800 浏览器图形加速') if not enabled else note)
            def change(s,_):
                if self.settings is None or s.blocked or not s.get_sensitive():return
                try:
                    if s.get_active():file.unlink(missing_ok=True)
                    else:update_file(file,'cpu\n')
                except OSError:
                    sync()
                    notice('未能保存图形设置')
            sync()
            w.connect('notify::active',change)
            if parent is not None:parent.connect('notify::active',sync)
            return w
        browser=switch_app('web','S800 浏览器图形加速','browser','加速网页滚动、图形和动画')
        switch_app('web-video','网页视频硬解','video','S800 浏览器优先使用 VPU，兼容模式使用 CPU',browser)
        switch_app('workbuddy','WorkBuddy','workbuddy','加速应用窗口和界面绘制')
        pack(body,style(label('更改后请完全退出对应应用，再重新打开。','hint'),'gpuhint'))
        last=None
        last_irq=None
        def read_decoder():
            nonlocal last_irq
            if not os.access('/dev/mpp_service',os.R_OK|os.W_OK):return '硬件解码状态不可用'
            live=set()
            can_read=False
            # The kernel service summary only reports rkvdec on this board.
            # AV1 and VP8 use different blocks. Count cumulative interrupts per decoder.
            try:
                rows=Path('/proc/interrupts').read_text().splitlines()
                n=sum(word.startswith('CPU') for word in rows[0].split())
                totals={}
                for line in rows[1:]:
                    engine=line.strip().rsplit('.',1)[-1]
                    if engine not in ('av1d','vdpu','rkvdec-core'):continue
                    cols=line.split()[1:1+n]
                    if n and len(cols)==n:totals[engine]=totals.get(engine,0)+sum(map(int,cols))
                if totals:
                    now=GLib.get_monotonic_time()
                    if last_irq and now-last_irq[0]<2500000:
                        live={k for k,v in totals.items() if v>last_irq[1].get(k,v)}
                    last_irq=(now,totals)
                    can_read=True
            except (OSError,ValueError,IndexError):pass
            try:
                if 'rkvdec' in Path('/proc/mpp_service/sessions-summary').read_text():live.add('rkvdec-core')
                can_read=True
            except OSError:pass
            if not can_read:return '硬件解码状态不可用'
            if live=={'av1d'}:return 'VPU 正在解码 AV1 视频'
            if live:return 'VPU 正在解码视频'
            return 'VPU 空闲  ·  支持 H.264、HEVC、VP9、VP8、AV1' if (accel/'active').is_file() else 'VPU 空闲  ·  桌面兼容模式'
        def poll():
            nonlocal last
            if self.settings is None or not stats.get_parent():return GLib.SOURCE_REMOVE
            if last is not None and (not self.settings.get_mapped() or (self.settings.get_window() and self.settings.get_window().get_state()&Gdk.WindowState.ICONIFIED)):return GLib.SOURCE_CONTINUE
            try:
                value=(gpu/'load').read_text().strip()
                m=re.fullmatch(r'(\d+)@(\d+)Hz',value)
                if m is None:raise ValueError()
                draw(0,int(m[1]),f'{int(m[2])/1e6:.0f} MHz')
            except (OSError,ValueError):draw(0,None,'无法读取负载')
            try:
                rows=Path('/proc/stat').read_text().splitlines()
                cores=sum(line.startswith('cpu') and line[3:4].isdigit() for line in rows)
                v=[int(x) for x in rows[0].split()[1:9]]
                idle,total=v[3]+v[4],sum(v)
                value=None if last is None or total==last[1] else 100*(1-(idle-last[0])/(total-last[1]))
                last=(idle,total)
                try:temperature=f"   ·   {int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000:.0f} °C"
                except (OSError,ValueError):temperature=''
                draw(1,value,str(cores)+' 核心'+temperature)
            except (OSError,ValueError,IndexError):draw(1,None,'无法读取负载')
            try:
                mem={k:int(v.split()[0]) for k,v in (line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())}
                total,used=mem['MemTotal'],mem['MemTotal']-mem['MemAvailable']
                draw(2,100*used/total,f'{used/1048576:.1f} / {total/1048576:.1f} GiB')
            except (OSError,ValueError,KeyError):draw(2,None,'无法读取内存')
            video.set_text(read_decoder())
            return GLib.SOURCE_CONTINUE
        poll()
        timer=GLib.timeout_add(1000,poll)
        stats.connect('destroy',lambda *_:GLib.source_remove(timer) if GLib.MainContext.default().find_source_by_id(timer) else None)

    def subtle(self,text):
        note=label(text,'hint')
        note.set_line_wrap(True);note.set_max_width_chars(51)
        note.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        return pack(self.detail,note)
    def free_text(self):
        try:
            total,_,free=shutil.disk_usage('/home' if TEST else HOME)
            return f'可用 {free/2**30:.1f} GB，共 {total/2**30:.1f} GB'
        except OSError:return '打开此电脑查看容量'
    def machine_ram(self):
        try:return str(round(int(Path('/proc/meminfo').read_text().splitlines()[0].split()[1])/1048576))+' GB'
        except (OSError,ValueError,IndexError):return '未知'
    def facts(self,items):
        card=pack(self.detail,box('facts',v=True,gap=0))
        for i,(key,value) in enumerate(items):
            if i:pack(card,Gtk.Separator())
            line=pack(card,box('fact',gap=10))
            name=pack(line,label(key,'muted'))
            name.set_width_chars(11)
            text=pack(line,label(value,limit=38),True)
            text.set_selectable(True);text.set_tooltip_text(value)
        return card
    def about_page(self):
        device=pack(self.detail,box('machine',gap=13))
        pack(device,icon('monitor',59))
        ident=pack(device,box(v=True,gap=4),True)
        pack(ident,label(PRODUCT,'device-name'))
        pack(ident,label('NanoPi M6 V2','muted'))
        specs=[('产品型号',PRODUCT),('处理器',f'Rockchip RK3588S  ·  {os.cpu_count()} 核'),
               ('内存',self.machine_ram()),('图形处理器','ARM Mali-G610'),
               ('存储空间',self.free_text()),('系统类型','64 位 ARM 系统')]
        try:
            seconds=int(float(Path('/proc/uptime').read_text().split()[0]))
            uptime=f'{seconds//86400} 天 {(seconds//3600)%24} 小时 {(seconds//60)%60} 分钟'
        except (OSError,ValueError,IndexError):uptime='暂不可用'
        osinfo=[('系统','OpenWrt · FriendlyWrt'),('内核',os.uname().release),
                ('桌面','S800 中文桌面  ·  Wayland'),('运行时间',uptime)]
        copy=btn('复制规格',None,'secondary')
        copy.connect('clicked',lambda b:self.copy_value('\n'.join(k+'  '+v for k,v in specs+osinfo),b))
        copy.set_valign(A.CENTER)
        end(device,copy)
        pack(self.detail,label('设备规格','prefhead'))
        self.facts(specs)
        pack(self.detail,label('系统信息','prefhead'))
        self.facts(osinfo)
        self.option('graphics','图形与性能','图形加速、视频解码与资源使用情况',lambda:self.goto('graphics'))
    def network_page(self):
        self.check_link()
        def read_net():
            import ipaddress
            lines=output('ip','-o','-4','addr','show','dev','eth0',limit=.5)
            default=output('ip','-4','route','show','default',limit=.5)
            ipv4=mask=gw=speed=''
            addresses=re.findall(r'\binet (\d[\d.]+/\d+)',lines)
            gateway=re.search(r'default via ([\d.]+) dev eth0\b',default)
            try:
                if addresses:
                    network=ipaddress.IPv4Interface(addresses[0])
                    ipv4=str(network.ip);mask=str(network.netmask)
                if gateway:gw=str(ipaddress.IPv4Address(gateway[1]))
                n=int(Path('/sys/class/net/eth0/speed').read_text())
                if n>0:speed=f'{n:,} Mbps'
            except (OSError,ValueError):pass
            return ipv4,mask,gw,speed
        header=pack(self.detail,box('machine',gap=14))
        pack(header,icon('lan' if self.linked else 'offline',45))
        headtxt=pack(header,box(v=True,gap=4),True)
        pack(headtxt,label('以太网','device-name'))
        state=pack(headtxt,label('正在读取连接信息…','muted'))
        end(header,btn('刷新',lambda:self.goto('network'),'secondary')).set_valign(A.CENTER)
        def render(info):
            if not self.settings or header.get_parent()!=self.detail:return
            ip,mask,gw,speed=info
            linked=self.linked
            status='已连接' if linked and ip else '已连接，等待分配地址' if linked else '网线未连接'
            state.set_text(status+('  ·  '+speed if speed and linked else ''))
            self.option('router','路由管理','在浏览器中打开本机管理页面',lambda:self.launch('router'))
            if ip and linked:
                address='http://'+ip+'/'
                copy=btn('复制地址',None,'secondary')
                copy.connect('clicked',lambda b:self.copy_value(address,b))
                self.option('internet','局域网管理地址',address,ctrl=copy)
            pack(self.detail,label('属性','prefhead'))
            self.facts([('IPv4 地址',ip or '未获取'),('子网掩码',mask or '—'),
                        ('默认网关',gw or '—'),('链接速度',speed if linked and speed else '—')])
            self.subtle('修改网络参数请打开路由管理。连接信息可通过右上角的刷新按钮重新读取。')
            self.detail.show_all()
        self.async_io(read_net,render)
    @staticmethod
    def web_handlers():
        return {s:Gio.AppInfo.get_default_for_uri_scheme(s) for s in ('http','https')}
    def set_web(self,desktop_id):
        if desktop_id not in ('m6-browser.desktop','firefox.desktop'):return
        target=GioUnix.DesktopAppInfo.new(desktop_id)
        if not target:
            notice('没有找到该浏览器');return
        saved=self.web_handlers()
        try:
            for scheme,old in saved.items():
                if old is not None and old.get_id()==desktop_id:continue
                if not target.set_as_default_for_type('x-scheme-handler/'+scheme):
                    raise ValueError(scheme)
            if any(not app or app.get_id()!=desktop_id for app in self.web_handlers().values()):
                raise ValueError('未能写入默认应用')
        except (GLib.Error,ValueError,OSError):
            for scheme,old in saved.items():
                try:
                    if old:old.set_as_default_for_type('x-scheme-handler/'+scheme)
                    else:Gio.AppInfo.reset_type_associations('x-scheme-handler/'+scheme)
                except GLib.Error:pass
            notice('设置未完成','请检查当前的默认浏览器。')
        self.goto('defaults')
    def defaults_page(self):
        handlers=self.web_handlers()
        names={'m6-browser.desktop':WEB_NAME,'firefox.desktop':'Firefox'}
        def title(app):
            return names.get(app.get_id(),app.get_display_name()) if app else '尚未选择'
        pack(self.detail,label('默认浏览器','prefhead'))
        self.subtle('点击网页链接或在“运行”中输入网址时，将使用这里选择的浏览器。')
        for key,ident,desc in [('browser','m6-browser.desktop','支持图形加速和网页视频硬解'),
                              ('firefox','firefox.desktop','原版浏览器，保留原有书签和登录状态')]:
            chosen=all(a and a.get_id()==ident for a in handlers.values())
            if chosen:button=style(label('当前默认','statusok'),'chosenapp')
            else:button=btn('设为默认',lambda i=ident:self.set_web(i),'secondary')
            self.option(self.apps[key][1],names[ident],desc,ctrl=button)
        pack(self.detail,label('链接类型','prefhead'))
        self.facts([(name.upper(),title(app)) for name,app in handlers.items()])
        self.subtle('两套浏览器单独保存书签、历史记录和登录状态。切换默认浏览器不会转移这些资料。')
        self.option('graphics','图形与性能','调整浏览器的图形加速和视频解码',lambda:self.goto('graphics'))
    def start_settings(self):
        self.option('files','常用位置','显示下载、文档、图片等文件夹',ctrl=self.toggle('showPlaces'))
        self.option('clock','显示最近打开的文件','在“开始”中显示本地文件记录',ctrl=self.toggle('showRecent'))
        self.option('search','搜索本地文件','输入关键词时查找常用文件夹里的文件名',ctrl=self.toggle('localFiles'))
        self.option('start','恢复默认固定项','只重置“开始”中固定的应用',ctrl=btn('恢复默认',lambda:self.set_cfg('startPins',list(START_DEFAULT)),'secondary'))
        self.subtle('右键单击应用可固定或取消固定，拖动图标可调整顺序。在“所有应用”或搜索结果中也能直接固定。')
        self.subtle('文件搜索只匹配桌面、文档、下载、图片、音乐和视频内的名称，不读取文档内容。')

    def goto(self,mode,back=False):
        if not self.settings or mode not in self.nav:return
        if self.pref_mode and self.pref_mode!=mode and not back:
            self.pref_history=(self.pref_history+[self.pref_mode])[-16:]
        self.pref_mode=mode
        self.resetting_find=True
        self.pref_search.set_text('')
        self.resetting_find=False
        self.find_controls=[]
        self.back_button.set_sensitive(bool(self.pref_history) or mode!='settings')
        for k,n in self.nav.items():mark(n,'selected',k==mode)
        body=self.detail
        clear(body)
        self.content_scroll.get_vadjustment().set_value(0)
        self.pref_title.set_text(next(t for k,i,t in self.nav_items if k==mode))
        if mode=='settings':
            info=pack(body,box('machine',gap=14))
            pack(info,icon('monitor',61))
            txt=pack(info,box(v=True,gap=4),True)
            pack(txt,label(PRODUCT,'device-name'))
            pack(txt,label('RK3588S   ·   '+self.machine_ram()+' 内存','muted'))
            end(info,btn('设备信息',lambda:self.goto('about'),'secondary')).set_valign(A.CENTER)
            W,H,hz,scale=self.output_mode()
            res=f'{W} × {H}   ·   缩放 {scale:.0%}'
            if hz>0:res+=f'   ·   {hz:g} Hz'
            self.option('screen','显示',res,lambda:self.launch('display'))
            self.option('volume','声音','音量、输出设备、麦克风',lambda:self.launch('sound'))
            self.option('internet','网络和 Internet','以太网、IP 地址和路由管理',lambda:self.goto('network'))
            self.option('ibus','语言和输入','搜狗拼音、系统拼音、英文键盘',lambda:self.launch('sogou'))
            self.option('disk','存储',self.free_text(),lambda:self.launch('computer'))
            self.option('brush','个性化','桌面背景、主题色和图标',lambda:self.goto('personal'))
            self.option('info','关于','设备规格、系统版本和运行时间',lambda:self.goto('about'))
        elif mode=='about':self.about_page()
        elif mode=='network':self.network_page()
        elif mode=='defaults':self.defaults_page()
        elif mode=='startsettings':self.start_settings()
        elif mode=='graphics':self.graphics_page()
        elif mode=='personal':
            pack(body,label('桌面背景','prefhead'))
            choices=pack(body,box(gap=11,homogeneous=True))
            current=output('xfconf-query','-c','xfce4-desktop','-p','/backdrop/screen0/monitor'+('HEADLESS-1' if TEST else 'HDMI-A-1')+'/workspace0/last-image')
            for f,title in [(UI/'backgrounds/bloom.jpg','浅蓝花绽'),(UI/'backgrounds/bloom-night.jpg','深蓝花绽'),(Path('/usr/share/r5s-mountain.jpg'),'山间湖畔')]:
                t=f.with_name(f.stem+'-thumb.jpg')
                holder=box(v=True,gap=5)
                preview=GdkPixbuf.Pixbuf.new_from_file_at_scale(str(t if t.is_file() else f),136,76,True)
                pack(holder,Gtk.Image.new_from_pixbuf(preview))
                pack(holder,label(title,'caption',.5))
                b=pack(choices,btn(holder,lambda path=f:self.apply_wall(path),'bgpick'),True)
                mark(b,'selected',str(f)==current)
            self.option('image','自定义图片','选择一张本地图片作为壁纸',ctrl=btn('浏览照片',self.browse,'secondary'))
            pack(body,label('主题色','prefhead'))
            colors=pack(body,box(gap=11))
            for i,(c,title) in enumerate([('#096aca','天蓝'),('#2462a5','钢蓝'),('#6954ca','紫罗兰'),('#ad3375','玫红'),('#be4e25','赤橙'),('#027974','青翠'),('#3b6b45','苔绿'),('#414d64','岩灰')]):
                def choose(color=c):
                    self.cfg['accent']=color;self.save(True);self.goto('personal')
                choice=btn('✓' if self.cfg['accent']==c else '',choose,'swatch',title)
                provider=Gtk.CssProvider()
                provider.load_from_data(('.swatch {background:'+c+';}.swatch label {color:white;font-weight:700;}').encode())
                choice.get_style_context().add_provider(provider,T+5)
                pack(colors,choice)
            pack(body,label('桌面图标','prefhead'))
            size=output('xfconf-query','-c','xfce4-desktop','-p','/desktop-icons/icon-size') or '48'
            self.option('view','图标大小',None,ctrl=self.combo([(32,'小图标'),(48,'中等图标'),(68,'大图标')],size,lambda s:self.write_desktop('/desktop-icons/icon-size','uint',s)))
            self.option('start','开始菜单','常用位置、推荐的项目和本地搜索',lambda:self.goto('startsettings'))
            self.option('desktop','任务栏','位置、大小和搜索框',lambda:self.goto('taskbar'))
        elif mode=='taskbar':
            self.option('desktop','任务栏对齐方式',None,ctrl=self.combo([('center','居中'),('left','靠左')],self.cfg['position'],lambda v:self.set_cfg('position',v)))
            self.option('tiles','任务栏高度',None,ctrl=self.combo([(48,'紧凑'),(52,'标准')],self.cfg['bar'],lambda v:self.set_cfg('bar',int(v))))
            state='hidden' if not self.cfg['search'] else 'icon' if self.cfg['searchIcon'] else 'box'
            def search_mode(v):
                self.cfg['search']=v!='hidden'
                self.set_cfg('searchIcon',v=='icon')
            self.option('search','搜索',None,ctrl=self.combo([('hidden','隐藏'),('icon','仅搜索图标'),('box','搜索框')],state,search_mode))
            self.option('desktop','任务视图','在任务栏上显示任务视图按钮',ctrl=self.toggle('taskView'))
            self.option('monitor','显示桌面','单击任务栏最右端显示桌面',ctrl=self.toggle('showDesktop'))
            self.option('clock','显示日期','在时间下方显示年月日',ctrl=self.toggle('showDate'))
            self.option('play','界面动效','任务栏按钮和菜单的悬停效果',ctrl=self.toggle('motion'))
            self.option('pin','恢复默认固定项','重置任务栏上的应用顺序',ctrl=btn('恢复默认',lambda:self.set_cfg('pinned',list(PREFS['pinned'])),'secondary'))
            self.subtle('拖动图标可调整顺序，右键单击可固定或取消固定。')
        else:
            for command,hotkey in [('开始菜单','Win'),('打开搜索','Win + S'),('快捷设置','Win + A'),('文件资源管理器','Win + E'),('运行','Win + R'),('切换任务栏应用','Win + 数字键'),('新开应用窗口','Win + Shift + 数字键'),
                ('显示或还原桌面','Win + D'),('窗口预览','Alt + Tab'),('任务视图','Win + Tab'),('向左或向右分屏','Win + ←  /  →'),
                ('分屏布局','Win + Z 或右键最大化按钮'),('三栏分屏','Win + Z，再按 7，再按 1、2 或 3'),('还原分屏窗口','Win + Shift + ↓'),
                ('最大化或还原','Win + ↑'),('最小化','Win + ↓'),('设置','Win + I'),('常用工具','Win + X'),('通知中心和日历','Win + N'),('任务管理器','Ctrl + Shift + Esc'),
                ('终端','Win + T'),('中英文切换','Ctrl + 空格'),('保存截图到图片文件夹','Print Screen')]:
                line=pack(body,box('keyline',gap=10))
                pack(line,label(command),True);end(line,label(hotkey,'muted'))
        body.show_all()

if __name__ == '__main__':
    os.umask(0o077)
    GLib.set_prgname('m6-settings')
    GLib.set_application_name('S800 桌面')
    app=Desktop()
    sys.exit(app.run(sys.argv))
