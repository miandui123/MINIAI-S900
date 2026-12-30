#!/usr/bin/python3
"""S800 desktop shell for Labwc / Wayland. Run as the unprivileged desktop user."""
import os, sys, time, subprocess as sp, re, calendar, datetime, signal, json, tempfile, shutil, logging
from pathlib import Path
if __name__=='__main__' and sys.argv[1:]==['--player-home']:
    from functools import lru_cache
    A=Path('/opt/m6-accel')
    M=A/'media'
    PLAYER='视频播放器'
    IC='/opt/m6-shell/icons/raster/96/player.png'
    EXT='mp4 m4v mkv webm mov avi mpg mpeg ts mts m2ts 3gp ogv flv wmv vob asf rmvb'.split()
    @lru_cache(maxsize=1)
    def GTK():
        import gi
        gi.require_version('Gtk','3.0')
        from gi.repository import GLib,Gtk,GdkPixbuf
        GLib.set_prgname('m6-player')
        GLib.set_application_name(PLAYER)
        if Path(IC).is_file():Gtk.Window.set_default_icon_from_file(IC)
        return Gtk,GLib
    def pick(current=None,player=None,parent=None):
        Gtk,GLib=GTK()
        d=Gtk.FileChooserDialog(title='打开视频',action=Gtk.FileChooserAction.OPEN)
        if parent is not None:
            d.set_transient_for(parent)
            d.set_modal(True)
            d.set_destroy_with_parent(True)
        d.add_buttons('取消',Gtk.ResponseType.CANCEL,'打开',Gtk.ResponseType.OK)
        d.set_default_response(Gtk.ResponseType.OK)
        d.set_select_multiple(True)
        d.set_local_only(True)
        d.set_default_size(855,545)
        folder=GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or str(Path.home()/'视频')
        if current and current.parent.is_dir():folder=str(current.parent)
        if Path(folder).is_dir():d.set_current_folder(folder)
        f=Gtk.FileFilter(); f.set_name('视频文件'); f.add_mime_type('video/*')
        for ext in EXT:
            f.add_pattern('*.'+ext)
            f.add_pattern('*.'+ext.upper())
        d.add_filter(f)
        f=Gtk.FileFilter(); f.set_name('所有文件'); f.add_pattern('*');d.add_filter(f)
        def live():
            if player.poll() is None:return GLib.SOURCE_CONTINUE
            d.response(Gtk.ResponseType.CANCEL)
            return GLib.SOURCE_REMOVE
        timer=GLib.timeout_add(250,live) if player else None
        files=d.get_filenames() if d.run()==Gtk.ResponseType.OK else []
        if timer and GLib.MainContext.default().find_source_by_id(timer):GLib.source_remove(timer)
        d.destroy()
        while Gtk.events_pending():Gtk.main_iteration_do(False)
        return files
    def home():
        """No file was supplied. Show the player first and open the chooser on request."""
        Gtk,GLib=GTK()
        from gi.repository import Gdk,Gio
        # Keep the same m6-player window id as the playback surface. Only
        # activations without a file share this window and its modal chooser.
        app=Gio.Application(application_id='local.s800.PlayerHome',flags=Gio.ApplicationFlags.FLAGS_NONE)
        win=None
        selected=[]
        choosing=False

        def focus():
            for dialog in Gtk.Window.list_toplevels():
                if dialog.get_transient_for() is win and dialog.get_visible():
                    dialog.present()
                    return
            win.present()

        def show_files(files):
            if files and not selected:
                selected.extend(files)
                # Flush the Wayland unmap before the blocking mpv IPC loop.
                win.hide()
                win.destroy()
                Gdk.Display.get_default().sync()

        def choose(*_):
            nonlocal choosing
            if choosing:
                focus()
                return
            choosing=True
            try:show_files(pick(parent=win))
            finally:choosing=False

        def key(w,event):
            if event.state & Gdk.ModifierType.CONTROL_MASK and event.keyval in (Gdk.KEY_o,Gdk.KEY_O):
                choose()
                return True
            return False

        def dropped(w,context,x,y,data,info,t):
            paths=[]
            if not choosing:
                for uri in data.get_uris() or []:
                    path=Gio.File.new_for_uri(uri).get_path()
                    if path and Path(path).is_file() and Path(path).suffix.lower()[1:] in EXT:
                        paths.append(path)
            Gtk.drag_finish(context,bool(paths),False,t)
            show_files(paths)

        def activate(application):
            nonlocal win
            if win is not None:
                focus()
                return
            win=Gtk.Window(title=PLAYER)
            # GTK on Xwayland otherwise advertises the Python script name.
            win.set_wmclass('m6-player','m6-player')
            win.set_name('s800-video')
            win.set_default_size(864,486)
            win.set_size_request(360,238)
            win.set_position(Gtk.WindowPosition.CENTER)
            win.connect('destroy',lambda *_:app.quit())
            win.connect('key-press-event',key)
            win.drag_dest_set(Gtk.DestDefaults.MOTION|Gtk.DestDefaults.HIGHLIGHT,[],Gdk.DragAction.COPY)
            win.drag_dest_add_uri_targets()
            win.connect('drag-drop',lambda w,c,x,y,t:request_drop(w,c,t))
            win.connect('drag-data-received',dropped)
            css=Gtk.CssProvider()
            css.load_from_data(b"""
            #s800-video { background-color: #101115;
                background-image: linear-gradient(160deg,#191c25,#101117 62%,#131521); }
            #s800-video button { background-image:none; background-color:#30343f;
                border:1px solid #494e5b; border-radius:21px; padding:8px 26px;
                color:#fafbff; box-shadow:0 3px 8px rgba(0,0,0,.2); text-shadow:none; }
            #s800-video button label { color:#fafbff; font-weight:500; font-size:15px; }
            #s800-video button:hover { background-color:#404655; border-color:#676d7f; }
            #s800-video button:active { background-color:#272c37; }
            #s800-video button:focus { outline-color:#90b4ff; outline-offset:3px; }
            """)
            Gtk.StyleContext.add_provider_for_screen(win.get_screen(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            center=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=23)
            center.set_halign(Gtk.Align.CENTER)
            center.set_valign(Gtk.Align.CENTER)
            win.add(center)
            icon=Gtk.Image.new_from_file(IC) if Path(IC).is_file() else Gtk.Image.new_from_icon_name('media-playback-start-symbolic',Gtk.IconSize.DIALOG)
            cover=Gtk.EventBox()
            cover.set_visible_window(False)
            cover.add(icon)
            cover.connect('button-release-event',lambda w,e:choose() if e.button==1 else None)
            center.pack_start(cover,False,False,0)
            button=Gtk.Button(label='打开视频')
            button.set_size_request(132,42)
            button.connect('clicked',choose)
            button.set_can_default(True)
            center.pack_start(button,False,False,0)
            button.grab_default()
            win.show_all()
            win.present()

        def request_drop(w,c,t):
            target=w.drag_dest_find_target(c,None)
            if target is None or choosing:return False
            w.drag_get_data(c,target,t)
            return True

        app.connect('activate',activate)
        app.hold()
        try:app.run([sys.argv[0]])
        finally:app.release()
        return selected


    if os.getuid()!=1000:raise SystemExit(2)
    selection=home()
    if selection:
        engine='/usr/local/libexec/m6-video'
        os.execv(engine,[engine,*selection])
    raise SystemExit(0)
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
if os.environ.get('GDK_BACKEND')=='wayland' and os.environ.get('DISPLAY'):
    os.environ['GDK_BACKEND']='wayland,x11'
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
gi.require_version("Libxfce4windowing", "0.0")
gi.require_version("GioUnix", "2.0")
from gi.repository import (Gtk, Gdk, Gio, GioUnix, GLib, GLibUnix, GdkPixbuf, Pango,
                           GtkLayerShell as LS, Libxfce4windowing as Xfw)
UI = Path('/opt/m6-shell')
ICONS = Path('/opt/tsingwin-icons-1.1/icons')
if not (ICONS/'panel.zip').is_file():ICONS=UI/'icons'
S8_FINDER='finder' if (ICONS/'finder.svg').is_file() else 'files'
S8_DEVICES='devices' if (ICONS/'devices.svg').is_file() else 'camera'
S8_UPDATES='updates' if (ICONS/'updates.svg').is_file() else 'download'
S8_CONNECTED='connected' if (ICONS/'connected.svg').is_file() else 'lan'
S8_HOME='folder-home' if (ICONS/'folder-home.svg').is_file() else None
HOME = Path.home()
RUN = Path(os.environ['XDG_RUNTIME_DIR'])
CONF = HOME/'.config/m6-shell.json'
TEST = HOME.name == 'm6-ui-preview' and RUN.parent == HOME
PRIVATE_IM_TEST = TEST and RUN.parent.parent.parent==Path('/tmp') and RUN.parent.parent.name.startswith('s800-qa.') and os.environ.get('IBUS_ADDRESS')=='unix:path='+str(RUN/'ibus-r5s') and (RUN/'ibus-r5s').is_socket()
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

PRODUCT = 'MINIAI'
START_DEFAULT = ('files','firefox','workbuddy','notes','settings','router',
                 'photos','player','calc','terminal','sogou','taskmgr')
TASK_DEFAULT = ('files','firefox','workbuddy','notes','router')
PLACES = ('downloads','documents','pictures','desktop','home','trash')
START_SETTINGS = {'settings','graphics','personal','taskbar','startsettings','network',
                  'defaults','display','sound','keys','about','pointer','devices','runtime','updates'}
FOLDER_KEYS = set(PLACES) | {'computer','music','videos','recent'}
PREFS = dict(accent='#096aca',position='center',bar=52,search=True,motion=True,
             pinned=list(TASK_DEFAULT),startPins=list(START_DEFAULT),showDate=True,
             taskView=True,taskPreview=True,quickSwitch=True,quietMode=False,autoArrange=False,searchIcon=False,showPlaces=True,showRecent=False,
             showDesktop=True,localFiles=True,buddyFocus=True,idleMinutes=5)

def next_input_engine(current,home,run):
    """None requests the existing helper, which can start an unavailable IM."""
    if current in ('m6-sogou','libpinyin'):return 'xkb:us::eng'
    if not current.startswith('xkb:'):return None
    try:
        if (home/'.config/m6-input-method').read_text().strip()=='libpinyin':return 'libpinyin'
    except FileNotFoundError:pass
    except (OSError,UnicodeError):return None
    state=run/'m6-sogou'
    try:
        pid=int((state/'ready').read_text())
        if pid<=1 or not (state/'fcitx/service-ready').is_file() or not (state/'fcitx/bus').is_socket():return None
        os.kill(pid,0)
    except (OSError,ValueError,OverflowError):return None
    return 'm6-sogou'


def linux_cpu_ids(value):
    """Parse the CPU list format used in /sys/devices/system/cpu/{present,online}."""
    ids=set()
    for token in value.strip().split(','):
        if not re.fullmatch(r'[0-9]+(?:-[0-9]+)?',token):
            raise ValueError('invalid CPU list')
        left,sep,right=token.partition('-')
        first=int(left)
        last=int(right) if sep else first
        if last<first or last>65535:
            raise ValueError('invalid CPU range')
        ids.update(range(first,last+1))
    return sorted(ids)


def installed_cpus(root=Path('/sys/devices/system/cpu'),proc=Path('/proc/stat')):
    # On this musl image sysconf and os.cpu_count() reflect the calling
    # thread's affinity. The settings window shares the panel's two-core mask.
    for entry in ('present','online'):
        try:return linux_cpu_ids((root/entry).read_text('ascii'))
        except (OSError,ValueError):pass
    try:return sorted({int(x) for x in re.findall(r'^cpu([0-9]+)\s',proc.read_text('ascii'),re.M)})
    except (OSError,ValueError):return []


def processor_specs(root=Path('/sys/devices/system/cpu'),proc=Path('/proc/stat')):
    ids=installed_cpus(root,proc)
    summary='RK3588S'+(f'  ·  {len(ids)} 核' if ids else '')
    types={}
    for n in ids:
        try:
            data=(root/f'cpu{n}'/'of_node/compatible').read_bytes()
            match=re.search(rb'(?:^|\x00)arm,cortex-a([0-9]+)(?:\x00|$)',data)
            if not match:return summary,''
            model=int(match[1])
            types[model]=types.get(model,0)+1
        except (OSError,ValueError):return summary,''
    return summary,' + '.join(f'{types[k]} × Cortex-A{k}' for k in sorted(types,reverse=True))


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
    prefs.pop('m6browser',None)
    legacy={'browser','app:m6-browser.desktop','m6-browser.desktop','app:firefox.desktop'}
    for name in ('pinned','startPins'):
        if isinstance(prefs[name],list):
            prefs[name]=['firefox' if isinstance(k,str) and k in legacy else k for k in prefs[name]]
    if prefs.get('appearance') not in ('light','dark','auto'):prefs['appearance']='light'
    for name,default in PREFS.items():
        if type(default) is bool and type(prefs[name]) is not bool:
            prefs[name]=default
    if type(prefs.get('idleMinutes')) is not int or prefs['idleMinutes'] not in (0,1,2,3,5,10,15,30,60,120):
        prefs['idleMinutes']=0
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

# Prefer the local editable formats for generic Office queries. Explicit WPS
# and Microsoft queries still use their own launchers.
OFFICE_SEARCH={
    'libreoffice-writer':'word winword doc docx writer 文字 文档 wenzi',
    'libreoffice-calc':'excel xls xlsx csv 表格 电子表格 biaoge',
    'libreoffice-impress':'powerpoint powerpnt ppt pptx 演示 幻灯片 yanshi',
    'libreoffice-startcenter':'office libreoffice 办公 bangong',
    'org.gnome.Papers':'pdf 阅读器',
    'org.gnome.FileRoller':'7z 7zip 7-zip zip rar 解压 压缩',
    's800-microsoft365':'365 office365 microsoft 微软',
    'wps-office':'wps 金山',
}
OFFICE_TOP={word:'app:'+desk+'.desktop' for desk,terms in OFFICE_SEARCH.items() for word in terms.split()}
OFFICE_DOCS={'.doc','.docx','.xls','.xlsx','.ppt','.pptx','.odt','.ods','.odp',
             '.wps','.et','.dps','.rtf','.csv','.pdf','.zip','.7z','.rar'}
def app_rank(q,parts,key,name,words):
    if not q:return 0
    if OFFICE_TOP.get(q)==key:return -2
    if not all(t in words for t in parts):return 3
    if key=='pointer' and q in {'鼠标','鼠标指针','光标','指针','shubiao','zhizhen','mouse','cursor','pointer'}:return -2
    if key=='graphics' and q in {'gpu','cpu','硬件加速','性能','显卡','性能监控','vpu'}:return -2
    if key=='firefox' and q in {'浏览器','上网','网页','liulanqi','火狐','huohu','browser','firefox'}:return -2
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
    'writer':'doc docx docm odt rtf wps', 'table':'xls xlsx ods csv tsv et',
    'slides':'ppt pptx odp dps', 'pdf':'pdf', 'doc':'txt log md ini',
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

"""Native S800 desktop controls. Shipped preview images are separate from wallpapers."""
LOOK=(HOME.parent if TEST else Path('/opt/s800-desktop-v11'))/'look'
S800_PICTURES=(
    ('TsingWin-Violet-Lake.png','紫境'),
    ('TsingWin-Amethyst.png','紫晶'),
    ('TsingWin-Porcelain.png','云瓷'),
    ('TsingWin-Tide.png','潮汐'),
    ('TsingWin-Obsidian.png','曜金'),
    ('TsingWin-Signature.png','行胜'))
WALL_PREFIX='/backdrop/screen0/monitor'
WALL_KEY=WALL_PREFIX+('HEADLESS-1' if TEST else 'HDMI-A-1')+'/workspace0/'
WALL_ALT=WALL_PREFIX+'HEADLESS-1/workspace0/'

@lru_cache(1)
def desktop_channel():
    try:
        gi.require_version('Xfconf','0')
        from gi.repository import Xfconf
        if Xfconf.init():return Xfconf.Channel.get('xfce4-desktop')
    except (ImportError,ValueError,GLib.Error):
        pass
    return None

@lru_cache(9)
def wall_provider(preview):
    # Immutable native chooser resources only. Never inject a custom filename into CSS.
    p=Gtk.CssProvider()
    p.load_from_data(('.wallthumb {background-image:url("'+preview.as_uri()+'");}').encode())
    return p

class WallThumb(Gtk.Box):
    # Advertise the natural height during measurement so the first click cannot
    # move the buttons when the window becomes visible or changes width.
    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH
    def do_get_preferred_height(self):
        return (58,100)
    def do_get_preferred_height_for_width(self,width):
        h=max(58,min(200,round(width*9/16)))
        return (h,h)

class WallpaperPage:
    def read_desktop(self,key,typ,default):
        channel=desktop_channel()
        if channel is not None:
            try:return getattr(channel,'get_'+typ)(key,default)
            except (TypeError,GLib.Error):pass
        text=output('xfconf-query','-c','xfce4-desktop','-p',key)
        if not text:return default
        if typ=='bool':return text=='true'
        if typ in ('int','uint'):return int(text) if text.isdecimal() else default
        return text
    def write_desktop(self,key,typ,value):
        channel=desktop_channel()
        if typ=='uint':value=int(value)
        if typ=='string':value=str(value)
        if channel is not None:
            try:
                if getattr(channel,'set_'+typ)(key,value):return True
            except (GLib.Error,TypeError):pass
        text=str(value).lower() if typ=='bool' else str(value)
        args=['xfconf-query','-c','xfce4-desktop','-p',key,'-n','-t',typ,'-s',text]
        try:sp.run(args,check=True,timeout=2,stdout=DEVNULL,stderr=DEVNULL);return True
        except (sp.SubprocessError,OSError):notice('未能保存桌面设置');return False
    def wall_grid(self,body):
        heading=pack(body,box('wallhead',gap=10))
        pack(heading,label('桌面背景','prefhead'))
        self.wall_caption=pack(heading,label('','muted',0,19),True)
        end(heading,btn('浏览图片',self.browse,'secondary'))
        grid=pack(body,Gtk.Grid(column_spacing=10,row_spacing=9,column_homogeneous=True))
        pictures=[(LOOK/'wallpapers'/name,title) for name,title in S800_PICTURES]
        pictures+=[(UI/'backgrounds/bloom.jpg','浅蓝花绽'),(UI/'backgrounds/bloom-night.jpg','深蓝花绽'),
                   (Path('/usr/share/r5s-mountain.jpg'),'山间湖畔')]
        self.wall_choices={}
        def clear_choices(*_):
            self.wall_choices={}
        grid.connect('destroy',clear_choices)
        for path,title in pictures:
            if not path.is_file():continue
            thumb=LOOK/'thumbs'/(path.stem+'-thumb.png')
            holder=box('wallholder',v=True,gap=5)
            preview=pack(holder,style(WallThumb(),'wallthumb'))
            if thumb.is_file():
                preview.get_style_context().add_provider(wall_provider(thumb),T+4)
            else:pack(preview,icon(str(path),128),True)
            caption=pack(holder,box('wallrow',gap=4))
            pack(caption,label(title,'walltitle'),True)
            tick=end(caption,label('✓','walltick',.5))
            b=btn(holder,lambda f=path:self.apply_wall(f),'bgpick')
            b.set_hexpand(True)
            i=len(self.wall_choices)
            grid.attach(b,i%3,i//3,1,1)
            self.wall_choices[str(path)]=(b,title,tick)
        self.show_wall(self.read_desktop(WALL_KEY+'last-image','string',''))
    def show_wall(self,current):
        choices=getattr(self,'wall_choices',{})
        if not choices:return
        caption='自定义图片' if current else ''
        for path,(button,name,tick) in choices.items():
            selected=path==current
            mark(button,'selected',selected)
            tick.set_opacity(1.0 if selected else 0.0)
            button.get_accessible().set_name(name+('，当前桌面背景' if selected else ''))
            if selected:caption=('行胜数字  /  ' if path.startswith(str(LOOK)+'/') else '')+name
        self.wall_caption.set_text(caption)
    def apply_wall(self,path):
        path=Path(path)
        preset=str(path) in getattr(self,'wall_choices',{})
        valid=path.is_file()
        if valid and not preset:
            try:
                info=GdkPixbuf.Pixbuf.get_file_info(str(path))
                valid=bool(info and info[0])
            except GLib.Error:valid=False
        if not valid:
            notice('无法使用这张图片，请换一张。');return
        # Keep the scroll position, keyboard focus and thumbnail widgets intact.
        # Coalesce rapid choices before asking the desktop to decode a full background.
        self.show_wall(str(path))
        previous=getattr(self,'wall_job',0)
        if previous:GLib.source_remove(previous)
        self.wall_pending=path
        self.wall_job=later(75,self.commit_wall)
    def commit_wall(self):
        self.wall_job=0
        path=self.wall_pending
        for k in ([WALL_KEY] if TEST else [WALL_ALT,WALL_KEY]):
            if self.read_desktop(k+'image-style','int',-1)!=5:
                if not self.write_desktop(k+'image-style','int',5):break
            if self.read_desktop(k+'last-image','string','')!=str(path):
                if not self.write_desktop(k+'last-image','string',path):break
        else:
            self.cfg['wallpaper']=str(path)
            self.save()
        self.show_wall(self.read_desktop(WALL_KEY+'last-image','string',''))
    def desktop_hover(self):
        key='/desktop-icons/show-tooltips'
        w=Gtk.Switch(active=self.read_desktop(key,'bool',False))
        def change(s,value):
            return not self.write_desktop(key,'bool',value)
        w.connect('state-set',change)
        self.option('desktop','悬停显示图标详情',None,ctrl=w)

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
@lru_cache(10)
def place_glyph(key,default):
    if key=='home' and S8_HOME:return S8_HOME
    badge={'desktop':'screen','downloads':'download','documents':'paper',
           'pictures':'photo','music':'music','videos':'movie','folder':'empty'}.get(key)
    if not badge:return default
    asset=LOOK/'folders'/(badge+'.png')
    return str(asset) if asset.is_file() else default

@lru_cache(12)
def s8_drive_glyph(symbol,size):
    # A compact, pixel-aligned enclosure. The external drive has a USB branch;
    # the system drive has an inset controller and one steady status LED.
    accent='#7460c8' if symbol=='usb' else '#478ad6'
    top=('<path d="M32 31V12m0 0-2 4h4Zm0 15-7-5v-4m7 5 7-5v-2" fill="none" stroke="#455c74" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
         '<circle cx="25" cy="17" r="2.4" fill="#455c74"/><rect x="36.5" y="13" width="5" height="5" rx="1" fill="#455c74"/>'
         '<circle cx="32" cy="30" r="3" fill="#455c74"/>') if symbol=='usb' else (
         '<path d="M21 27l2-11q.3-2 3-2h12q2.7 0 3 2l2 11q.4 3-2.5 3h-17q-3 0-2.5-3" fill="#7a95b7"/>'
         '<path d="M22.7 26l1.6-9q.2-1.4 2-1.4h11.4q1.8 0 2 1.4l1.6 9q.4 2-1.5 2H24q-1.7 0-1.3-2" fill="url(#die)"/>'
         '<path d="M28 19h8m-8 3h5m-5 3h8" stroke="#f5fcff" stroke-linecap="round" stroke-width="1.4" opacity=".65"/>')
    svg=f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
    <defs><linearGradient id="top" x2="0.26" y2="1"><stop stop-color="#f9fcff"/><stop offset=".43" stop-color="#d7e4f1"/><stop offset="1" stop-color="#b8cbdc"/></linearGradient>
    <linearGradient id="die" x2=".3" y2="1"><stop stop-color="#89ceff"/><stop offset="1" stop-color="{accent}"/></linearGradient>
    <linearGradient id="edge" x2="0" y2="1"><stop stop-color="#62788b"/><stop offset="1" stop-color="#233345"/></linearGradient></defs>
    <rect x="6" y="45" width="52" height="13" rx="5" fill="#334268" opacity=".18"/>
    <path d="M5 36h54v12q0 7-7 7H12q-7 0-7-7Z" fill="url(#edge)" stroke="#253c52"/>
    <path d="M5 36l6-23q1-5 7-5h28q6 0 7 5l6 23c.8 3-1.6 5-5.5 5h-43C6.6 41 4.2 39 5 36Z" fill="url(#top)" stroke="#7f98af" stroke-width="1"/>
    <path d="M6.5 36l6-23q1-3.4 5.5-3.4h28q4.5 0 5.5 3.4l6 23" fill="none" stroke="white" stroke-opacity=".85" stroke-width="1.6"/>
    {top}
    <path d="M13 47.5h18" stroke="#122135" stroke-width="3.4" stroke-linecap="round"/>
    <path d="M14 49.6h17" stroke="#95adc4" stroke-width=".8" stroke-linecap="round"/>
    <circle cx="50" cy="47.7" r="2.2" fill="#83f9ce"/><circle cx="50" cy="47" r=".9" fill="#f0ffff"/>
    </svg>"""
    try:
        stream=Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(svg.encode()))
        return GdkPixbuf.Pixbuf.new_from_stream_at_scale(stream,size,size,True,None)
    except GLib.Error:return pix(symbol,size)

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
        w.set_wmclass('m6-computer','m6-computer')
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
        scroll=pack(body,EasedScroll(),True)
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
            pack(line,icon(place_glyph(key,symbol),48))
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
            pack(line,icon(s8_drive_glyph(symbol,53),53))
            txt=pack(line,box(v=True,gap=6),True)
            head=pack(txt,box(gap=12))
            pack(head,label(title,'strong',limit=27),True)
            share=end(head,label('','muted'))
            bar=pack(txt,Gtk.ProgressBar())
            desc=pack(txt,label('正在读取可用空间…','muted',limit=38))
            end(line,icon('right',16))
            def open_drive(loc=dest):
                cmd=['thunar','--window',loc]
                if not self.open_folder(cmd):run(*cmd)
            pack(target,btn(line,open_drive,'pcentry'))
            def usage(p=path):
                try:return shutil.disk_usage(p)
                except OSError:return None
            def render(data,b=bar,d=desc,caption=share):
                if self.drive_token is not token:return
                if not data or data.total<=0:
                    b.hide();d.set_text('打开文件夹');return
                remain=min(1,max(0,data.free/data.total))
                b.set_fraction(max(0,min(1,data.used/data.total)))
                caption.set_text(f'已用 {data.used/data.total:.0%}')
                mark(b,'lowspace',remain<.1)
                unit='GiB' if data.total>=2**30 else 'MiB'
                n=2**30 if unit=='GiB' else 2**20
                d.set_text(f'{data.free/n:.1f} {unit} 可用，共 {data.total/n:.1f} {unit}')
            self.async_io(usage,render)
        target.show_all()

"""S800 keyboard and panel actions, bundled into the existing GTK application."""
class DesktopActions:
    # Small, fixed interface for the session keymap. No user-supplied command
    # lines, arbitrary files or power operations pass through this endpoint.
    def connect_keys(self):
        xml='''<node><interface name="local.m6.Shortcuts">
          <method name="Press"><arg type="s" name="action" direction="in"/></method>
        </interface></node>'''
        interface=Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]
        allowed={'start','search','quick','date','menu','windows','settings','run',
                 'language','files','recent','standby'}|{f'{verb}{i}' for verb in ('slot','new') for i in range(1,10)}
        def invoke(conn,sender,obj,iface,method,params,call):
            action,=params.unpack()
            if action not in allowed:
                call.return_dbus_error('local.m6.Shortcuts.Invalid','Unknown shortcut')
                return
            call.return_value(None)
            if self.opened=='welcome' or getattr(self,'dispatching',False):return
            if self.opened=='standby':self.hide();return
            if action=='language':self.switch_language()
            elif action in ('files','recent'):self.launch(action,True)
            else:self.command(action)
        self.key_registration=self.get_dbus_connection().register_object(
            '/local/m6/Shortcuts',interface,invoke,None,None)
    def switch_early(self,button,e,key):
        # Allow GTK a frame to claim a drag. Only preview a reversible
        # switch between two ordinary open windows. A short tap, a new
        # launch, restore, minimize, keyboard activation or a group still
        # uses the normal clicked signal.
        if (not self.cfg.get('quickSwitch',True) or self.overlay or e.button!=1 or
                e.type!=Gdk.EventType.BUTTON_PRESS or e.state&Gtk.accelerator_get_default_mod_mask()):
            return
        src=e.get_source_device()
        if not src or src.get_source()!=Gdk.InputSource.MOUSE:return
        d=self.drag_pin
        if not d or d['widget']!=button or d['area']!='task':return
        wins=self.groups.get(key,[])
        if len(wins)!=1:return
        target=wins[0];origin=self.screen.get_active_window()
        if (not origin or origin==target or origin.is_skip_tasklist() or
                target.is_active() or target.is_minimized()):return
        at=e.time
        def early():
            if (self.drag_pin is not d or d['active'] or d.get('motion') or self.overlay
                    or not button.get_mapped() or not button.get_state_flags()&Gtk.StateFlags.ACTIVE
                    or self.groups.get(key)!=[target] or self.screen.get_active_window()!=origin
                    or target not in self.screen.get_windows() or target.is_minimized()):return
            try:
                seats=self.screen.get_seats()
                target.activate(seats[0] if seats else None,at)
                self.bar.get_display().flush()
                d['switch']=(origin,target)
                self._press_switch=d
            except GLib.Error:pass
        later(7,early)
    def switch_clicked(self,key):
        d=getattr(self,'_press_switch',None)
        if d and d['key']==key:
            self._press_switch=None
            return
        self.task_click(key)
    def finish_switch(self,d):
        # GtkGestureDrag finishes before GtkButton.clicked. If the gesture
        # was cancelled, return to the previous window only when focus
        # still belongs to this gesture. Never activate an unrelated window.
        if getattr(self,'_press_switch',None) is not d:return
        self._press_switch=None
        before,after=d['switch']
        if (before in self.screen.get_windows() and not before.is_minimized() and
                self.screen.get_active_window()==after and not self.overlay):
            try:
                seats=self.screen.get_seats()
                before.activate(seats[0] if seats else None,event_time())
                self.bar.get_display().flush()
            except GLib.Error:pass
    def editor_opened(self,screen,win):
        # The compositor publishes the new surface before Writer's toolbars
        # and input context have finished loading. Never take keyboard focus.
        def show():
            if self.overlay or screen.get_active_window()!=win or win.is_minimized():return
            editors={'libreoffice-writer','libreoffice-calc','libreoffice-impress'}
            native=(win.get_name() or '').startswith('（正在准备）')
            kinds=win.get_class_ids() or ()
            if not editors.intersection(kinds) and not (native and 'libreoffice-startcenter' in kinds):return
            # A new document can share the first one's application process.
            # Keep the legacy heuristic only for compositors without a signal.
            if not native and any(w!=win and editors.intersection(w.get_class_ids() or ()) for w in self.links):return
            if native and getattr(self,'_editor_wait',None) and self._editor_wait[0]==win:return
            self.editor_done()
            tip=layer('editor-progress',LS.Layer.TOP,(EDGE.BOTTOM,))
            LS.set_margin(tip,EDGE.BOTTOM,12)
            tip.set_accept_focus(False)
            def transparent(w):
                import cairo
                w.get_window().set_pass_through(True)
                w.input_shape_combine_region(cairo.Region())
            tip.connect('realize',transparent)
            line=box('editor-wait',gap=8)
            tip.add(line)
            ring=pack(line,Gtk.Spinner())
            ring.set_size_request(16,16)
            pack(line,label('正在准备编辑器，请稍候','editor-label'))
            self._editor_wait=(win,tip,native)
            tip.show_all()
            ring.start()
            # Follow the compositor's layout and client readiness signal
            # through the existing title listener. No process polling here.
            if native:
                later(6800,self.editor_done,tip)
            else:
                # Compatible with the old compositor until the next login.
                later(3100,self.editor_done,tip)
                self.async_io(self.editor_quiet,lambda _:self.editor_done(tip))
        later(22 if (win.get_name() or '').startswith('（正在准备）') else 55,show)
    def editor_done(self,tip=None):
        pair=getattr(self,'_editor_wait',None)
        if pair and (tip is None or tip==pair[1]):
            self._editor_wait=None
            pair[1].destroy()
    @staticmethod
    def editor_quiet():
        # Read CPU ticks only for a verified same-session LibreOffice.
        # No document path, key, clipboard, title or text is inspected.
        start=time.monotonic()
        exe=Path('/usr/lib/libreoffice/program/soffice.bin')
        def ticks(p):
            fields=(p/'stat').read_bytes().rsplit(b') ',1)[1].split()
            return int(fields[19]),int(fields[11])+int(fields[12])
        try:
            for f in Path('/proc').glob('[0-9]*/comm'):
                try:
                    if f.stat().st_uid!=os.getuid() or f.read_bytes()!=b'soffice.bin\n':continue
                    p=f.parent
                    if not (p/'exe').samefile(exe):continue
                    if b'XDG_RUNTIME_DIR='+bytes(RUN) in (p/'environ').read_bytes().split(b'\0'):break
                except OSError:continue
            else:
                time.sleep(.94)
                return
            hz=os.sysconf('SC_CLK_TCK')
            birth,total=ticks(p)
            calm=0
            while time.monotonic()-start<2.8:
                time.sleep(.115)
                current,after=ticks(p)
                if current!=birth:return
                calm=calm+1 if 0<=after-total<.039*hz else 0
                if calm>=2 and time.monotonic()-start>=.72:return
                total=after
        except (OSError,IndexError,ValueError):return
    def starting_cursor(self,key):
        self.finish_cursor()
        window=self.bar.get_window()
        if not window:return
        display=window.get_display()
        cursor=None
        for name in ('left_ptr_watch','progress'):
            try:cursor=Gdk.Cursor.new_from_name(display,name)
            except (GLib.Error,TypeError):continue
            if cursor:break
        if not cursor:return
        previous=window.get_cursor()
        window.set_cursor(cursor)
        display.flush()
        self._starting_cursor=(key,window,previous,cursor)
        # The Start menu closes as the app starts. The desktop owns
        # the pointer after this, so notify it on the same session bus.
        hint={'files':'thunar','notes':'mousepad',
              'firefox':'firefox','workbuddy':'workbuddy','computer':'m6-computer',
              'app:wechat.desktop':'wechat','app:qq.desktop':'qq'}.get(key)
        if key.startswith('app:libreoffice-'):hint='libreoffice'
        if key.startswith('app:wps-office'):hint='wps'
        if hint:self.desktop_progress(hint)
    def desktop_progress(self,hint):
        try:
            self.get_dbus_connection().call('org.xfce.xfdesktop','/org/xfce/xfdesktop','org.gtk.Actions',
                'Activate',GLib.Variant('(sava{sv})',('s800-progress',[GLib.Variant('s',hint)],{})),None,
                Gio.DBusCallFlags.NO_AUTO_START,1000,None,None)
        except GLib.Error:pass
    def finish_cursor(self,key=None,failed=False):
        state=getattr(self,'_starting_cursor',None)
        if not state or (key and state[0]!=key):return
        _,window,previous,cursor=state
        self._starting_cursor=None
        if not window.is_destroyed() and window.get_cursor()==cursor:
            window.set_cursor(previous)
        if failed:self.desktop_progress('')
    def launch_feedback(self,key,explicit=False):
        # A slow browser should not receive two launches from a single
        # double click. Middle-click and keyboard "new window" stay explicit.
        if key not in WINS.values() or self.groups.get(key):return True
        moment=time.monotonic()
        older=self.opening.get(key)
        pending=2.4 if (key=='workbuddy' or key.startswith(('app:wechat.','app:qq.','app:wps-office','app:libreoffice-'))) else .96
        if older and not explicit and moment-older<pending:return False
        self.opening[key]=moment
        self.starting_cursor(key)
        b=self.tasks.get(key)
        if b:
            mark(b[0],'opening',True)
            mark(b[1],'starting',True)
        else:self.schedule_tasks()
        def complete():
            if self.opening.get(key)!=moment:return
            self.opening.pop(key,None)
            self.finish_cursor(key)
            self.schedule_tasks()
        heavy=key in ('firefox','workbuddy') or key.startswith(('app:libreoffice-','app:wps-office','app:wechat.','app:qq.'))
        later(10500 if heavy else 3500,complete)
        return True
    def launch_failed(self,key):
        self.finish_cursor(key,failed=True)
        if self.opening.pop(key,None) is not None:self.schedule_tasks()
    def connect_files(self):
        # Never change the user's default file manager. The fast request is
        # only valid while the two D-Bus names belong to the same Thunar.
        self.file_owners={}
        self.connect('shutdown',self.restore_files39)
        def appeared(conn,name,owner):self.files_owner40(conn,name,owner)
        def vanished(conn,name):self.file_owners.pop(name,None)
        self.file_watches=[
            Gio.bus_watch_name_on_connection(self.get_dbus_connection(),name,Gio.BusNameWatcherFlags.NONE,appeared,vanished)
            for name in ('org.xfce.Thunar','org.freedesktop.FileManager1')]
        def prime():
            if not self.file_watches or self.file_owners:return
            prior=getattr(self,'file_daemon',None)
            if prior is not None and prior.poll() is None:return
            if TEST:
                if not PRIVATE_IM_TEST or not (HOME.parent/'preload-files').is_file():return
                helper=HOME.parent/'files.py'
            else:helper=Path('/opt/s800-desktop-v11/files.py')
            if helper.is_file():
                child=self.file_daemon=run('/usr/bin/env','DISPLAY='+os.environ.get('DISPLAY',':0'),'GDK_BACKEND=x11','GTK_IM_MODULE=ibus','/usr/bin/python3','-IB',helper,'prime')
                if child is not None and hasattr(child,'poll'):
                    def reap_prime46():
                        child.poll()
                        return False
                    later(2400,reap_prime46)
        # The desktop may have started a temporary GApplication service first.
        # Recheck after its inactivity timeout, keeping any live file manager.
        for delay in (690,4200,15500,32000):later(delay,prime)
    def launch_hint38(self):
        # A one-byte hint to the existing physical desktop broker. No URL,
        # path, application ID, duration or system setting goes on the wire.
        if TEST:return
        import socket
        try:
            if (HOME/'.config/m6-graphics/no-pulse').exists():return
            with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as msg:
                msg.setblocking(False)
                msg.sendto(b'F','/opt/s800-desktop-v11/motion.sock')
        except OSError:pass

    def files_owner40(self,conn,name,owner):
        self.file_owners[name]=owner
        if TEST or name!='org.xfce.Thunar' or not hasattr(os,'pidfd_open'):return
        self._owner40=None
        def found(bus,result,*_):
            try:
                pid,=bus.call_finish(result).unpack()
                if self.file_owners.get(name)==owner:self._owner40=(owner,pid)
            except GLib.Error:pass
        conn.call('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus',
                  'GetConnectionUnixProcessID',GLib.Variant('(s)',(owner,)),None,
                  Gio.DBusCallFlags.NONE,1500,None,found)

    def restore_files39(self,*_):
        import select
        pending=getattr(self,'_files39',None)
        if not pending:return
        self._files39=None
        fd,pid,original,fast=pending
        try:
            if not select.select([fd],[],[],0)[0] and os.sched_getaffinity(pid)==fast:
                os.sched_setaffinity(pid,original)
        except OSError:pass
        finally:os.close(fd)

    def start_files39(self):
        # A boot-time activation can precede the shell's prime request.
        # Match both bus names, uid, exact executable and daemon mode.
        import select
        match=getattr(self,'_owner40',None)
        if TEST or not match or getattr(self,'_files39',None):return
        owner,pid=match
        if owner!=self.file_owners.get('org.xfce.Thunar') or owner!=self.file_owners.get('org.freedesktop.FileManager1'):return
        fd=None
        try:
            if (HOME/'.config/m6-graphics/no-pulse').exists():return
            fd=os.pidfd_open(pid)
            p=Path('/proc')/str(pid)
            if p.stat().st_uid!=os.getuid() or not (p/'exe').samefile('/opt/s800-desktop-v11/look/bin/thunar'):return
            if (p/'cmdline').read_bytes() not in (b'thunar\0--daemon\0',b'thunar\0--gapplication-service\0'):return
            original=os.sched_getaffinity(pid)
            if original!=set(range(8)) or select.select([fd],[],[],0)[0]:return
            fast={4,5,6,7}
            os.sched_setaffinity(pid,fast)
            self._files39=pending=(fd,pid,original,fast)
            fd=None
            def release():
                if getattr(self,'_files39',None) is pending:self.restore_files39()
            later(155,release)
        except (OSError,AttributeError,ValueError):self.restore_files39()
        finally:
            if fd is not None:os.close(fd)

    def open_folder(self,cmd):
        if cmd[:2]==['thunar','--window']:self.launch_hint38()
        if cmd[:2]!=['thunar','--window'] or len(cmd)>3 or self.groups.get('files'):return False
        owner=self.file_owners.get('org.xfce.Thunar')
        if not owner or owner!=self.file_owners.get('org.freedesktop.FileManager1'):return False
        folder=Path(cmd[2]) if len(cmd)==3 else HOME
        if not folder.is_absolute():return False
        def reply(conn,result,*_):
            try:conn.call_finish(result)
            except GLib.Error as err:
                if err.matches(Gio.io_error_quark(),Gio.IOErrorEnum.TIMED_OUT):
                    notice('文件资源管理器','打开文件夹超时。')
                else:run(*cmd)
        self.start_files39()
        self.get_dbus_connection().call(owner,'/org/freedesktop/FileManager1',
            'org.freedesktop.FileManager1','ShowFolders',GLib.Variant('(ass)',([folder.as_uri()],'')),
            None,Gio.DBusCallFlags.NO_AUTO_START,4000,None,reply)
        return True
    def input_toggle(self):
        self.hide()
        self.switch_language()
    def switch_language(self):
        setup=getattr(self,'wizard63',None)
        if setup:
            field=getattr(setup,'name64',None)
            if field and not field.dead and field.entry.is_focus():field.toggle()
            return
        # Separate the keyboard shortcut from the tray button. A Shift tap
        # must not dismiss the start menu while the user is typing a query.
        if TEST and not PRIVATE_IM_TEST:
            self.set_input('xkb:us::eng' if self.input_mode!='英' else ('m6-sogou' if Path('/opt/sogou/daemon.py').is_file() else 'libpinyin'))
            return
        if getattr(self,'_im_busy',False):
            self._im_again=not self._im_again
            return
        self._im_busy=True
        self._im_again=False
        def finished():
            self._im_busy=False
            if self._im_again:self.switch_language()
        def fallback():
            p=run('r5s-input','toggle')
            if p is None:finished();return
            # Serialize the legacy fallback too, without blocking the panel.
            def check():
                if p.poll() is None:return True
                self.input_check()
                finished()
                return False
            GLib.timeout_add(20,check)
        def select(current):
            if not current or not self._wp or self._wp.is_closed():
                fallback();return
            if current=='m6-sogou':
                def toggled(mode):
                    if mode=='missing':
                        fallback()
                        return
                    if mode not in ('zh','en'):self.input_check()
                    finished()
                self.sogou_mode95('Toggle',toggled)
                return
            target=next_input_engine(current,HOME,RUN)
            if target is None:
                fallback();return
            def reply(c,task,*_):
                try:c.call_finish(task)
                except GLib.Error:
                    # A timeout may mean the selection already happened.
                    # Never retry with a second blind toggle.
                    self.input_check()
                    notice('输入法','切换未确认，请检查右下角输入法状态。')
                finished()
            self._wp.call('org.freedesktop.IBus','/org/freedesktop/IBus',
                          'org.freedesktop.IBus','SetGlobalEngine',GLib.Variant('(s)',(target,)),
                          None,Gio.DBusCallFlags.NONE,1800,None,reply)
        self.query_input(select)
    def sogou_mode95(self,method,finished):
        # Query the adapter on focus/engine changes only. A toggle timeout
        # is ambiguous: refresh the indicator, never send a second toggle.
        token=object()
        self._mode_request95=token
        def answer(conn,task,*unused):
            try:
                mode,=conn.call_finish(task).unpack()
            except GLib.Error as e:
                mode='missing' if Gio.DBusError.get_remote_error(e) in (
                    'org.freedesktop.DBus.Error.ServiceUnknown',
                    'org.freedesktop.DBus.Error.NameHasNoOwner',
                    'org.freedesktop.DBus.Error.UnknownObject',
                    'org.freedesktop.DBus.Error.UnknownMethod') else 'unknown'
            if self._mode_request95 is token and mode in ('zh','en'):
                self.input_mode='中' if mode=='zh' else '英'
                self.language.get_child().set_text(self.input_mode)
            finished(mode)
        self.get_dbus_connection().call(
            'local.miniai.SogouMode','/local/miniai/SogouMode','local.miniai.SogouMode',
            method,None,GLib.VariantType.new('(s)'),Gio.DBusCallFlags.NO_AUTO_START,850,None,answer)
    def set_input(self,key):
        self._mode_request95=None
        self.input_mode='搜' if key=='m6-sogou' else '中' if key=='libpinyin' else '英' if key.startswith('xkb:') else '键'
        self.language.get_child().set_text(self.input_mode)
        if key=='m6-sogou' and not (TEST and not PRIVATE_IM_TEST):
            self.sogou_mode95('Mode',lambda mode:None)
    def query_input(self,done):
        conn=self._wp
        if conn is None or conn.is_closed():
            done(None);return
        def received(c,task,*_):
            try:
                desc=c.call_finish(task).unpack()[0]
                name=desc[2] if c==self._wp and desc[0]=='IBusEngineDesc' else None
            except (GLib.Error,IndexError,TypeError):name=None
            done(name if isinstance(name,str) else None)
        conn.call('org.freedesktop.IBus','/org/freedesktop/IBus','org.freedesktop.IBus',
                  'GetGlobalEngine',None,None,Gio.DBusCallFlags.NONE,650,None,received)
    def input_check(self):
        if TEST and not PRIVATE_IM_TEST:return
        def show(key):
            if key:self.set_input(key)
            elif self._wp is None:
                self.async_io(lambda:output('ibus','engine',limit=.6),
                              lambda name:self.set_input(name) if name and self._wp is None else None)
        self.query_input(show)
    def connect_input(self):
        if TEST and not PRIVATE_IM_TEST:return
        bus=os.environ.get('IBUS_ADDRESS','')
        if not bus:return
        try:
            c=Gio.DBusConnection.new_for_address_sync(bus,Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT|Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,None,None)
            c.set_exit_on_close(False)
            def closed(conn,*_):
                if self._wp==conn:self._wp=None
            c.connect('closed',closed)
            def changed(_conn,_src,_path,_iface,_sig,data):
                self.set_input(data.unpack()[0])
            c.signal_subscribe('org.freedesktop.IBus','org.freedesktop.IBus','GlobalEngineChanged','/org/freedesktop/IBus',None,Gio.DBusSignalFlags.NONE,changed)
            self._wp=c
            self.input_check()
        except GLib.Error:pass

"""Use only the S800 performance cores for WorkBuddy's foreground UI threads."""
# This module is bundled into the panel. Access to other desktops and other
# executables is deliberately excluded. No privileged helper or polling.
import os,time
from pathlib import Path

WB_EXE=Path('/opt/workbuddy/runtime/opt/WorkBuddy/workbuddy')
BIG=frozenset(range(4,8))
MACHINE=frozenset(range(8))


def big_cores_available(cpus,root=Path('/sys/devices/system/cpu')):
    if cpus!=MACHINE:return False
    try:
        values=[int((root/f'cpu{n}/cpu_capacity').read_text()) for n in range(8)]
    except (OSError,ValueError):return False
    return min(values[4:])>=900 and max(values[:4])<min(values[4:])


def choose_ui_threads(processes,renderers=None):
    """Select main, renderer, compositor and Viz threads, leaving task workers alone."""
    roots={p for p,(parent,flags,names) in processes.items()
           if b'--ozone-platform=wayland' in flags and b'--disable-gpu' in flags
           and not any(s.startswith(b'--type=') for s in flags)}
    if len(roots)!=1:return set()
    root=next(iter(roots))
    ui={root}
    for p,(parent,flags,names) in processes.items():
        # Chromium forks renderers from a zygote. Their command line may
        # still say zygote, so inspect the named compositor thread too.
        if p==root:continue
        for _ in range(5):
            if parent==root:break
            if parent not in processes:parent=None;break
            parent=processes[parent][0]
        if parent!=root:continue
        ui.update(n for n,v in names.items() if v=='VizCompositorTh')
        if 'Compositor' in names.values() and 'Chrome_ChildIOT' in names.values():
            ui.add(p)
            if renderers is not None:renderers[p]=frozenset(names)
            # Submit display updates next to the renderer. Keep Viz process
            # main, media, IO, utility, and background workers on their own masks.
            ui.update(n for n,v in names.items() if v=='Compositor')
    return ui


class WorkBuddyFocus:
    def __init__(self):
        self.owned={}
        self.renderers={}
        self.generation=0
        self.enabled=False
        self.timer=None
    @staticmethod
    def identity(tid):
        task=Path('/proc')/str(tid)
        try:
            if task.stat().st_uid!=os.getuid() or not (task/'exe').samefile(WB_EXE):return None
            return int((task/'stat').read_text().rsplit(') ',1)[1].split()[19])
        except (OSError,ValueError,IndexError):return None
    @classmethod
    def discover(cls):
        processes={}
        if not big_cores_available(CPUS):return {},{}
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit():continue
            try:
                if (entry/'comm').read_text().strip()!='workbuddy':continue
                pid=int(entry.name)
                if cls.identity(pid) is None:continue
                ppid=int((entry/'stat').read_text().rsplit(') ',1)[1].split()[1])
                flags={a for a in (entry/'cmdline').read_bytes().split(b'\0')
                       if a.startswith((b'--type=',b'--disable-gpu',b'--ozone-platform='))}
                names={}
                for t in (entry/'task').iterdir():
                    try:names[int(t.name)]=(t/'comm').read_text().strip()
                    except (OSError,UnicodeError):continue
                processes[pid]=(ppid,flags,names)
            except (OSError,ValueError,IndexError):continue
        renderers={}
        ui=choose_ui_threads(processes,renderers)
        return ({tid:stamp for tid in ui if (stamp:=cls.identity(tid)) is not None},renderers)
    @staticmethod
    def ticks():
        # Same clock and units as /proc/PID/stat starttime, including suspend.
        return time.clock_gettime_ns(time.CLOCK_BOOTTIME)*os.sysconf('SC_CLK_TCK')//1000000000
    @classmethod
    def release_media(cls,plans,proc=Path('/proc')):
        """Undo a renderer's big-core inheritance only for new Media threads.

        Linux copies the creator's affinity at clone(). WorkBuddy starts its
        background animation decoders after its window takes focus. Do not
        change existing media, custom CPU sets or other applications/tasks.
        Run off the activation path, once on blur, with no polling.
        """
        restored=0
        for pid,(stamp,begin,end,existing) in plans.items():
            try:
                if cls.identity(pid)!=stamp or os.sched_getaffinity(pid)!=MACHINE:continue
                for t in (proc/str(pid)/'task').iterdir():
                    try:
                        tid=int(t.name)
                        if tid in existing or (t/'comm').read_bytes().strip()!=b'Media':continue
                        made=cls.identity(tid)
                        if made is None or not begin<=made<=end:continue
                        if (os.sched_getaffinity(tid)!=BIG or cls.identity(pid)!=stamp
                            or cls.identity(tid)!=made or (t/'comm').read_bytes().strip()!=b'Media'):continue
                        os.sched_setaffinity(tid,MACHINE)
                        restored+=1
                    except (OSError,ValueError):continue
            except OSError:continue
        return restored
    def reset(self):
        plans={}
        for tid,stamp in self.owned.items():
            try:
                if self.identity(tid)==stamp and os.sched_getaffinity(tid)==BIG:
                    os.sched_setaffinity(tid,MACHINE)
                    if tid in self.renderers:
                        begin,existing=self.renderers[tid]
                        plans[tid]=(stamp,begin,self.ticks(),existing)
            except OSError:pass
        self.owned.clear()
        self.renderers.clear()
        return plans
    def apply(self,threads,renderers=None):
        for tid,stamp in threads.items():
            try:
                if self.identity(tid)==stamp and os.sched_getaffinity(tid)==MACHINE:
                    observe=renderers and tid in renderers
                    if observe:begin=self.ticks()
                    os.sched_setaffinity(tid,BIG)
                    self.owned[tid]=stamp
                    if observe:self.renderers[tid]=(begin,renderers[tid])
            except OSError:pass
    def change(self,desktop,enabled):
        if TEST or enabled==self.enabled:return
        self.enabled=enabled
        self.generation+=1
        generation=self.generation
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer=None
        if not enabled:
            plans=self.reset()
            if plans:desktop.async_io(lambda:self.release_media(plans),lambda count:None)
            return
        def ready(found):
            if generation==self.generation:self.apply(*found)
        def scan():
            self.timer=None
            desktop.async_io(self.discover,ready)
        # Keep disk/proc reads off the window activation path. The foreground
        # surface already exists when Labwc reports the active toplevel.
        # Adopt newly created renderers too, without a periodic process scan.
        self.timer=later(32,scan)
        def follow47():
            if self.enabled and generation==self.generation:desktop.async_io(self.discover,ready)
        later(1350,follow47)
        later(4200,follow47)

"""Mouse pointer settings. The preview uses the same masks as the native cursors."""
@lru_cache(1)
def pointerkit():
    import importlib.util
    root=HOME.parent if TEST else Path('/opt/s800-desktop-v11')
    spec=importlib.util.spec_from_file_location('s800_pointers',root/'pointers.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def pointer_pixels(side,pixels,size=None):
    img=GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(pixels),GdkPixbuf.Colorspace.RGB,True,8,side,side,side*4)
    if size and side!=size:return img.scale_simple(size,size,GdkPixbuf.InterpType.BILINEAR)
    return img

class PointerPage:
    _ptr_render=None
    _ptr_next=0
    _ptr_busy=False
    _ptr_error=False
    _ptr_target=None
    _ptr_held=False
    _ptr_cancel=None

    def pointer_drag(self,held):
        if self._ptr_held==held:return False
        self._ptr_held=held
        if held and self._ptr_cancel:self._ptr_cancel.set()
        if not held and (self._ptr_next or self._ptr_target!=self._ptr_saved):
            if self._ptr_next:GLib.source_remove(self._ptr_next)
            self._ptr_next=later(65,self.apply_pointer)
        self.refresh_pointer()
        return False

    def request_pointer(self,**change):
        wanted=pointerkit().choice(**{**self._ptr_target,**change})
        if wanted==self._ptr_target and not self._ptr_error:return
        self._ptr_target=wanted
        self._ptr_error=False
        if self._ptr_next:GLib.source_remove(self._ptr_next)
        if self._ptr_cancel:self._ptr_cancel.set()
        self._ptr_next=0 if self._ptr_held else later(145,self.apply_pointer)
        self.refresh_pointer()

    def refresh_pointer(self):
        if self._ptr_render:self._ptr_render()

    def apply_pointer(self):
        self._ptr_next=0
        if self._ptr_busy or self._ptr_held:return
        wanted=self._ptr_target.copy()
        if wanted==self._ptr_saved:
            self.refresh_pointer()
            return
        self._ptr_busy=True
        import threading
        cancel=self._ptr_cancel=threading.Event()
        kit=pointerkit()
        def work():
            try:
                data=kit.execute(['set',wanted['style'],str(wanted['size']),wanted['color']],cancel.is_set)
                if data['spec']==wanted:return data['theme']
            except Exception:
                logging.exception('Pointer update failed')
            return None
        def finish(theme):
            self._ptr_busy=False
            self._ptr_cancel=None
            if theme:
                self._ptr_saved=wanted
                os.environ.update(XCURSOR_THEME=theme,XCURSOR_SIZE=str(wanted['size']))
            elif not cancel.is_set() and wanted==self._ptr_target:
                self._ptr_target=self._ptr_saved.copy()
                self._ptr_error=True
            if not self._ptr_next and not self._ptr_held and self._ptr_target!=self._ptr_saved:
                self.apply_pointer()
            self.refresh_pointer()
        self.async_io(work,finish)

    def pointer_page(self):
        try:self.make_pointer_page()
        except Exception:
            logging.exception('Cannot read pointer settings')
            clear(self.detail)
            pack(self.detail,label('暂时无法读取鼠标指针设置。当前指针保持不变。','hint'))

    def make_pointer_page(self):
        kit=pointerkit()
        if not self._ptr_busy and not self._ptr_next and not self._ptr_held:
            self._ptr_saved=kit.current()
            self._ptr_target=self._ptr_saved.copy()
            self._ptr_error=False
        compact=self.settings_short
        body=pack(self.detail,box('pointerpage',v=True,gap=5 if compact else 14))
        head=pack(body,box(gap=9))
        pack(head,label('指针样式','ptrhead'),True)
        state=end(head,label('','ptrstate'))
        names={'white':'白色','black':'黑色','yellow':'亮黄','color':'自定义'}
        hints={'white':'白色指针，黑色描边','black':'黑色指针，白色描边',
               'yellow':'亮黄色指针，黑色描边','color':'自定义指针颜色'}
        cards=pack(body,box(gap=10,homogeneous=True))
        buttons={}
        for key,title in names.items():
            content=box(v=True,gap=1 if compact else 4)
            art=pack(content,Gtk.Image())
            caption=pack(content,label(title,'ptrtitle',.5))
            overlay=Gtk.Overlay()
            overlay.add(content)
            tick=label('✓','ptrtick',.5)
            tick.set_halign(A.END)
            tick.set_valign(A.START)
            overlay.add_overlay(tick)
            overlay.set_overlay_pass_through(tick,True)
            def pick(k=key):self.request_pointer(style=k)
            button=pack(cards,btn(overlay,pick,'ptrcard',hints[key]),True)
            buttons[key]=(button,art,tick)
        palettes=pack(body,box('ptrcolors',gap=9))
        palettes.set_valign(A.CENTER)
        dots={}
        colors=(('#19b9ff','天蓝'),('#305dff','蓝色'),('#a05cff','紫色'),('#ff4bb0','粉色'),
                ('#fe3939','红色'),('#ff971e','橙色'),('#8ee63d','黄绿'),('#18d49c','青绿'))
        for color,title in colors:
            choose=lambda c=color:self.request_pointer(style='color',color=c)
            dot=pack(palettes,btn('',choose,'ptrdot',title))
            r,g,b=bytes.fromhex(color[1:])
            text='#0b1822' if (r*299+g*587+b*114)>143000 else 'white'
            provider=Gtk.CssProvider()
            provider.load_from_data(('.ptrdot,.ptrdot:hover,.ptrdot:active {background:'+color+';color:'+text+';}').encode())
            dot.get_style_context().add_provider(provider,T+6)
            dots[color]=dot
        def custom_color():
            if self.present_modal():return
            dialog=Gtk.ColorChooserDialog(title='选择指针颜色',transient_for=self.settings,modal=True,
                                          destroy_with_parent=True,use_alpha=False)
            rgba=Gdk.RGBA()
            rgba.parse(self._ptr_target['color'])
            dialog.set_rgba(rgba)
            dialog.set_property('show-editor',True)
            style(dialog,'ptrpicker')
            # The GTK editor normally expects a leading '#'. Normalize six
            # typed digits before it rejects them on focus loss.
            def normalize(entry):
                raw=entry.get_text()
                if re.fullmatch(r'[a-fA-F0-9]{6}',raw):
                    entry.set_text('#'+raw)
                    entry.set_position(-1)
            def observe(node):
                if isinstance(node,Gtk.Entry) and re.fullmatch(r'#[a-fA-F0-9]{6}',node.get_text()):
                    node.set_max_length(7)
                    node.connect('changed',normalize)
                if isinstance(node,Gtk.Container):
                    for child in node.get_children():observe(child)
            observe(dialog.get_content_area())
            def answer(dlg,response):
                if response==Gtk.ResponseType.OK:
                    val=dlg.get_rgba()
                    hexval='#'+''.join(f'{round(c*255):02x}' for c in (val.red,val.green,val.blue))
                    self.request_pointer(style='color',color=hexval)
                dlg.destroy()
            dialog.connect('response',answer)
            dialog.present()
        more=end(palettes,btn('更多颜色',custom_color,'secondary','选择其他指针颜色'))
        more.set_valign(A.CENTER)
        palettes.show_all()
        palettes.set_no_show_all(True)
        sizes=pack(body,box('ptrsize',v=True,gap=2 if compact else 5))
        line=pack(sizes,box(gap=12))
        pack(line,label('指针大小','ptrhead'),True)
        value=end(line,label('','ptrvalue'))
        adjust=pack(sizes,box(gap=9))
        def step(d):
            old=kit.SIZES.index(self._ptr_target['size'])
            idx=max(0,min(len(kit.SIZES)-1,old+d))
            self.request_pointer(size=kit.SIZES[idx])
        minus=pack(adjust,btn('−',lambda:step(-1),'ptrstep','缩小指针'))
        slider=pack(adjust,style(Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,len(kit.SIZES)-1,1),'ptrscale'),True)
        slider.set_draw_value(False)
        slider.set_round_digits(0)
        slider.get_adjustment().set_page_increment(1)
        slider.get_accessible().set_name('鼠标指针大小')
        for i in range(len(kit.SIZES)):slider.add_mark(i,Gtk.PositionType.BOTTOM,None)
        def change_size(s):
            if self._ptr_target['style']=='classic':return
            self.request_pointer(size=kit.SIZES[round(s.get_value())])
        handler=slider.connect('value-changed',change_size)
        slider.connect('button-press-event',lambda *_:self.pointer_drag(True))
        slider.connect('button-release-event',lambda *_:self.pointer_drag(False))
        slider.connect('grab-broken-event',lambda *_:self.pointer_drag(False))
        slider.connect('unmap',lambda *_:self.pointer_drag(False))
        plus=pack(adjust,btn('＋',lambda:step(1),'ptrstep','放大指针'))
        line=pack(body,box(gap=5))
        pack(line,label('预览','ptrhead'),True)
        pads=pack(body,box(gap=10,homogeneous=True))
        samples=[]
        for panel in ('ptrlight','ptrdark'):
            pane=pack(pads,box('ptrpad',panel,homogeneous=True),True)
            for glyph,title in (('default','常规'),('pointer','链接'),('text','文字'),('nwse-resize','缩放')):
                cell=pack(pane,Gtk.EventBox(),True)
                cell.set_visible_window(True)
                hold=box(v=True,gap=2)
                cell.add(hold)
                art=pack(hold,Gtk.Image())
                art.set_size_request(56 if self.settings_narrow else 64,64 if compact else 67)
                pack(hold,label(title,'ptrcaption',.5))
                def on_realize(w,k=glyph):
                    cursor=Gdk.Cursor.new_from_name(w.get_display(),k)
                    if cursor:w.get_window().set_cursor(cursor)
                cell.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK)
                cell.connect('realize',on_realize)
                cell.connect('enter-notify-event',lambda w,e,install=on_realize:install(w))
                samples.append((art,glyph))
        actions=pack(body,box(gap=10))
        classic=pack(actions,btn('使用系统原版',lambda:self.request_pointer(style='classic',size=24),
                                 'secondary','使用原版黑色指针，固定为 24 像素'))
        reset=end(actions,btn('恢复默认',lambda:self.request_pointer(**kit.DEFAULT),'secondary','恢复白色指针和中等大小'))
        def render():
            wanted=self._ptr_target
            stylekey,size,color=wanted['style'],wanted['size'],wanted['color']
            pending=self._ptr_busy or bool(self._ptr_next) or self._ptr_held
            stock=stylekey=='classic'
            message=('应用失败，已保留原设置' if self._ptr_error else
                     '松开即可应用' if self._ptr_held else '正在应用…' if pending else '使用系统原版' if stock else '已应用')
            state.set_text(message)
            mark(state,'ptrfail',self._ptr_error)
            mark(state,'ptrpending',pending)
            for key,(button,art,tick) in buttons.items():
                selected=key==stylekey
                mark(button,'ptrselected',selected)
                tick.set_opacity(1 if selected else 0)
                art.set_from_pixbuf(pointer_pixels(*kit.preview(key,32 if compact else 40,color,'default')))
                button.get_accessible().set_description('已选择' if selected else '')
            palettes.set_visible(stylekey=='color')
            for code,dot in dots.items():
                dot.get_child().set_text('✓' if code==color else '')
            index=kit.SIZES.index(size)
            slider.handler_block(handler)
            if not self._ptr_held:slider.set_value(index)
            slider.handler_unblock(handler)
            slider.set_sensitive(not stock)
            plus.set_sensitive(not stock and index<len(kit.SIZES)-1)
            minus.set_sensitive(not stock and index>0)
            level='系统原版' if stock else ('小' if size<32 else '中等' if size==32 else '大' if size<64 else '特大')
            value.set_text(f'{level}  ·  {size} 像素')
            slider.get_accessible().set_description(value.get_text())
            classic.set_sensitive(not stock)
            classic.get_child().set_text('正在使用系统原版' if stock else '使用系统原版')
            reset.set_sensitive(wanted!=kit.DEFAULT)
            for art,glyph in samples:
                art.set_from_pixbuf(pointer_pixels(*kit.preview(stylekey,size,color,glyph)))
        def forget(*_):
            if self._ptr_render==render:self._ptr_render=None
        body.connect('destroy',forget)
        render()
        self._ptr_render=render

"""Idle notification and the S800 brand surfaces. No credentials or session lock."""
import struct
import socket
import html

class IdleScreen:
    """Use a separate Wayland connection only when a timeout is requested.

    Binding the v1 notifier respects client idle inhibitors. No input events
    are requested. Disconnecting cancels the notification and the seat.
    """
    def __init__(self, minutes, present):
        self.io=None
        self.socket=None
        self.buf=bytearray()
        self.present=present
        self.ready=set()
        self.timeout=int(minutes*60000)
        self.running=False
        assert minutes in (1/60,1,2,3,5,10,15,30,60,120)
        try:
            self.socket=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            self.socket.settimeout(.12)
            display=os.environ['WAYLAND_DISPLAY']
            if '/' in display:raise OSError('not a local display')
            self.socket.connect(str(RUN/display))
            self.send(1,1,struct.pack('=I',2))
            self.socket.setblocking(False)
            self.io=GLib.io_add_watch(self.socket.fileno(),GLib.PRIORITY_DEFAULT,
                GLib.IO_IN|GLib.IO_ERR|GLib.IO_HUP,self.read)
        except (KeyError,OSError,ValueError):
            self.close()
            raise

    def close(self):
        tag,self.io=self.io,None
        if tag:GLib.source_remove(tag)
        if self.socket:
            self.socket.close()
            self.socket=None

    def send(self,obj,op,args):
        self.socket.sendall(struct.pack('=II',obj,((8+len(args))<<16)|op)+args)

    def read(self,fd,condition):
        try:
            if condition&(GLib.IO_HUP|GLib.IO_ERR):raise OSError('display closed')
            block=self.socket.recv(8192)
            if not block:raise OSError('display unavailable')
            self.buf.extend(block)
            while len(self.buf)>=8:
                obj,header=struct.unpack_from('=II',self.buf)
                size,opcode=header>>16,header&65535
                if size<8 or size%4:raise ValueError('bad packet size')
                if len(self.buf)<size:break
                data=bytes(self.buf[8:size])
                del self.buf[:size]
                if obj==2 and opcode==0:
                    name,n=struct.unpack_from('=II',data)
                    if n<1 or n>len(data)-12:raise ValueError('interface name')
                    interface=data[8:8+n-1]
                    ident={b'wl_seat':3,b'ext_idle_notifier_v1':4}.get(interface)
                    if ident and ident not in self.ready:
                        self.send(2,0,data[:8+((n+3)&~3)]+struct.pack('=II',1,ident))
                        self.ready.add(ident)
                        if self.ready=={3,4}:
                            self.send(4,1,struct.pack('=III',5,self.timeout,3))
                            self.running=True
                elif obj==5 and opcode==0 and self.running:
                    self.present()
                elif obj==5 and opcode==1 and hasattr(self,'resume'):
                    self.resume()
                elif obj==1 and opcode==0:
                    raise OSError('notifier unavailable')
            return GLib.SOURCE_CONTINUE
        except (ValueError,OSError,struct.error):
            self.io=None
            self.close()
            logging.warning('Idle display unavailable. Manual standby remains available.')
            return GLib.SOURCE_REMOVE

class WindowExperience:
    _idle_monitor=None
    def watch_idle(self):
        if self._idle_monitor:
            self._idle_monitor.close()
            self._idle_monitor=None
        minutes=self.cfg.get('idleMinutes')
        if not minutes:return
        def present():
            if self.opened in ('welcome','standby','powerconfirm') or self._power_pending:return
            top=self.screen.get_active_window()
            if self.wizard63:return
            self.standby()
        try:self._idle_monitor=IdleScreen(minutes,present)
        except (OSError,KeyError,ValueError):
            logging.warning('Unable to monitor idle time')
    def idle_control(self):
        def change(v):
            self.cfg['idleMinutes']=int(v)
            self.save()
            self.watch_idle()
        choices=[('0','从不')]+[(str(n),str(n)+' 分钟') for n in (1,2,3,5,10,15,30,60,120)]
        widget=self.combo(choices,self.cfg.get('idleMinutes',0),change)
        self.option('clock','闲置后自动锁屏',None,ctrl=widget)
        self.option('monitor','立即锁屏' if profile63()['password'] else '立即锁屏','Win + L',self.standby)
        return widget
    def effect_control(self,filename,im,title,note):
        assert filename in ('instant-windows','no-pulse')
        path=HOME/'.config/m6-graphics'/filename
        switch=Gtk.Switch(active=not path.exists())
        switch.get_accessible().set_name(title)
        def change(s,_):
            requested=s.get_active()
            try:
                if requested:path.unlink(missing_ok=True)
                else:update_file(path,'off\n')
            except OSError:
                s.handler_block(ident)
                s.set_active(not requested)
                s.handler_unblock(ident)
                notice('无法保存设置')
        ident=switch.connect('notify::active',change)
        self.option(im,title,note,ctrl=switch)
        return switch
    def brand_surface(self,mode):
        width,height=self.monitor_size()
        # Same horizontal alignment as the native boot scene. The label stack
        # stays legible on small screens without forcing a larger layer size.
        scale=max(.72,min(width/1672.,height/880.,2.15))
        wrap=style(Gtk.EventBox(),'brandstage')
        wrap.set_hexpand(True)
        wrap.set_vexpand(True)
        bg=Gtk.CssProvider()
        picture=LOOK/'wallpapers/TsingWin-Signature.png'
        if picture.is_file():
            bg.load_from_data(('.brandstage {background-image:url("'+picture.as_uri()+'");'
                'background-size:100% auto;background-repeat:no-repeat;background-position:center;}').encode())
            wrap.get_style_context().add_provider(bg,T+6)
        layout=Gtk.Overlay()
        wrap.add(layout)
        pad=Gtk.Box()
        pad.set_hexpand(True);pad.set_vexpand(True)
        layout.add(pad)
        col=box('brandcolumn',v=True,gap=0)
        col.set_halign(A.START);col.set_valign(A.CENTER)
        col.set_margin_start(round(width*.133));col.set_margin_bottom(round(height*.04))
        layout.add_overlay(col)
        def headline(text,pts,weight='Noto Sans CJK SC',cls='brandtext'):
            w=pack(col,label('',cls))
            w.set_halign(A.START)
            def replace(value):
                w.set_markup('<span font_desc="'+weight+' '+str(round(pts*scale))+'px">'+html.escape(value)+'</span>')
            replace(text)
            return w,replace
        if mode=='standby':
            col.set_halign(A.CENTER);col.set_valign(A.FILL)
            col.set_margin_start(0);col.set_margin_top(round(height*.10));col.set_margin_bottom(round(height*.09))
            if (LOOK/'wallpapers/TsingWin-Tide.png').is_file():
                bg.load_from_data(('.brandstage {background-image:linear-gradient(rgba(7,18,40,.24),rgba(7,18,40,.54)),url("'+(LOOK/'wallpapers/TsingWin-Tide.png').as_uri()+'");background-size:cover;background-position:center;}').encode())
            h,clock=headline('',112,'Adwaita Sans Light')
            date,day=headline('',23,'Noto Sans CJK SC','branddate')
            col.reorder_child(date,0)
            h.set_halign(A.CENTER);date.set_halign(A.CENTER)
            pack(col,Gtk.Box(),True)
            user,write_name=headline(profile63()['name'],24)
            user.set_halign(A.CENTER)
            def update():
                now=datetime.datetime.now()
                clock(now.strftime('%H:%M'))
                day(f'{now.month}月{now.day}日   星期'+'一二三四五六日'[now.weekday()])
                wrap.clock_job=GLib.timeout_add(max(220,round((60-now.second-now.microsecond/1e6)*1000)+80),update)
                return GLib.SOURCE_REMOVE
            def stop(*_):
                if wrap.clock_job:GLib.source_remove(wrap.clock_job)
                wrap.clock_job=None
            update()
            wrap.connect('destroy',stop)
            help_text=label('按任意键或点击返回桌面','brandhelp',.5)
            help_text.set_markup('<span font_desc="Noto Sans CJK SC '+str(round(max(14,18*scale)))+'px">按任意键或点击返回桌面</span>')
            help_text.set_halign(A.CENTER);help_text.set_valign(A.END)
            help_text.set_margin_bottom(max(27,round(height*.067)))
            layout.add_overlay(help_text)
        elif mode=='welcome':
            headline('TsingWin · MINIAI',23,'Adwaita Sans Medium','branddate')
            welcome,_=headline('欢迎回来',56,'Noto Sans CJK SC Medium')
            welcome.set_margin_top(round(scale*5))
            enter=pack(col,btn('进入桌面',self.hide,'brandenter'))
            enter.set_size_request(round(max(155,155*scale)),round(max(44,46*scale)))
            enter.get_child().set_markup('<span font_desc="Noto Sans CJK SC Medium '+str(round(max(15,18*scale)))+'px">进入桌面</span>')
            enter.set_margin_top(round(scale*29))
            enter.set_halign(A.START)
            wrap.enter=enter
        else:
            headline('TsingWin · MINIAI',42,'Adwaita Sans Light')
            msg={'poweroff':'正在关机','reboot':'正在重新启动','logout':'正在注销'}[mode]
            subtitle,_=headline(msg,22,'Noto Sans CJK SC','branddate')
            subtitle.set_margin_top(round(8*scale))
            progress=pack(col,style(Gtk.ProgressBar(),'brandprogress'))
            progress.set_halign(A.START)
            progress.set_size_request(round(184*scale),-1)
            progress.set_margin_top(round(24*scale))
            progress.set_pulse_step(.048)
            if self.cfg['motion']:
                progress.pulse()
                def step():
                    progress.pulse()
                    return GLib.SOURCE_CONTINUE
                source=GLib.timeout_add(38,step)
                progress.connect('destroy',lambda *_:GLib.source_remove(source))
            else:progress.set_fraction(1)
        return wrap

    def standby(self,welcome=False):
        if not TEST and profile63()['password']:
            self.hide()
            if not self.locked80() and not getattr(self,'_locking63',False):
                self._locking63=True
                def finish(ret):
                    self._locking63=False
                    if ret:notice('锁屏失败','请保存工作后重启设备')
                self.s25_job('锁屏',lambda:sp.call(['/opt/s800-life/gate','lock'],stdout=DEVNULL,stderr=DEVNULL),finish)
            return
        if self.opened=='powerconfirm' and not welcome:return
        self.hide()
        self.opened=role='welcome' if welcome else 'standby'
        w=self.overlay=layer(role,LS.Layer.OVERLAY,(EDGE.TOP,EDGE.BOTTOM,EDGE.LEFT,EDGE.RIGHT),-1,True)
        face=self.brand_surface(role)
        w.add(face)
        keys=set()
        def pressed(_,e):
            if not welcome or e.keyval in (Gdk.KEY_Return,Gdk.KEY_KP_Enter,Gdk.KEY_space):
                keys.add(e.hardware_keycode)
                return True
            return False
        def released(_,e):
            if e.hardware_keycode in keys and self.overlay is w:self.hide()
            return True
        def release(*_):
            if self.overlay is w:self.hide()
            return True
        if not welcome:
            face.add_events(Gdk.EventMask.BUTTON_PRESS_MASK|Gdk.EventMask.BUTTON_RELEASE_MASK|Gdk.EventMask.TOUCH_MASK)
            face.connect('button-press-event',lambda *_:True)
            face.connect('button-release-event',release)
            def touch(_,event):
                if event.type==Gdk.EventType.TOUCH_END:release()
                return True
            face.connect('touch-event',touch)
        w.connect('key-press-event',pressed)
        w.connect('key-release-event',released)
        w.connect('delete-event',lambda *_:True if welcome else release())
        w.show_all()
        if welcome:face.enter.grab_focus()

"""Notched wheels ease to a stop. Preserve native touchpad and keyboard scroll."""
class EasedScroll(Gtk.ScrolledWindow):
    _tick=0
    def cancel_step(self):
        if self._tick:
            self.remove_tick_callback(self._tick);self._tick=0
    def advance(self,widget,clock):
        a=self.get_vadjustment()
        if abs(a.get_value()-self._last)>.51:
            self._tick=0
            return False
        elapsed=(clock.get_frame_time()-self._when)/88000
        f=1-(1-max(0,min(1,elapsed)))**3
        a.set_value(self._start+(self._dest-self._start)*f)
        self._last=a.get_value()
        if f>=1 or abs(self._last-self._dest)<.25:
            self._tick=0
            return False
        return True
    def do_scroll_event(self,event):
        device=event.get_source_device()
        enabled=Gtk.Settings.get_default().get_property('gtk-enable-animations')
        if (not enabled or (device and device.get_source()!=Gdk.InputSource.MOUSE)
                or event.state&(Gdk.ModifierType.CONTROL_MASK|Gdk.ModifierType.SHIFT_MASK|Gdk.ModifierType.BUTTON1_MASK|Gdk.ModifierType.MOD1_MASK)):
            self.cancel_step()
            return Gtk.ScrolledWindow.do_scroll_event(self,event)
        step=0.
        if event.direction==Gdk.ScrollDirection.SMOOTH:
            valid,dx,dy=event.get_scroll_deltas()
            if not valid or abs(dx)>.001 or abs(dy)<.001:return False
            step=max(-4.,min(4.,dy/1.5))
        elif event.direction==Gdk.ScrollDirection.UP:step=-1.
        elif event.direction==Gdk.ScrollDirection.DOWN:step=1.
        a=self.get_vadjustment()
        lo=a.get_lower();hi=a.get_upper()-a.get_page_size()
        if hi<=lo or not step:return Gtk.ScrolledWindow.do_scroll_event(self,event)
        here=a.get_value()
        distance=min(100.,max(51.,a.get_page_size()*.148))
        amount=step*distance
        if self._tick and abs(self._last-here)<.51 and (self._dest-here)*step>0:
            amount+=self._dest-here
        self.cancel_step()
        self._dest=max(lo,min(hi,here+max(-4*distance,min(4*distance,amount))))
        if abs(self._dest-here)<.3:return True
        # Move a visible distance on the first paint even when GTK delivers
        # an early frame clock. Keep rapid repeated notches under control.
        first=min(abs(self._dest-here)*.52,distance*.78)
        a.set_value(here+(first if step>0 else -first))
        self._start=self._last=a.get_value()
        self._when=GLib.get_monotonic_time()
        self._tick=self.add_tick_callback(self.advance)
        return True

"""Fast actions and user-scoped desktop arrangement. No global hotkey daemon."""
S8_QUIET='s800-quiet'
S8_QUIET_RULE='\n# S800 quiet mode\n[mode=s800-quiet]\ninvisible=1\n'

def quiet_state(change=None):
    """Keep unrelated modes and all existing notification rules."""
    try:
        cfg=HOME/'.config/mako/config'
        if change is True:
            if cfg.is_symlink() or cfg.resolve()!=cfg:return None
            if cfg.exists():
                if cfg.stat().st_uid!=os.getuid() or cfg.stat().st_size>262144:return None
                old=cfg.read_text()
            else:old=''
            if not re.search(r'(?m)^\[mode=s800-quiet\]\s*\ninvisible=1\s*$',old):
                if '[mode='+S8_QUIET+']' in old:return None
                text=old+S8_QUIET_RULE
                update_file(cfg,text)
                try:sp.run(['makoctl','reload'],timeout=1.6,check=True,stdout=DEVNULL,stderr=DEVNULL)
                except Exception:
                    if cfg.read_text()==text:update_file(cfg,old)
                    raise
        if change is not None:
            sp.run(['makoctl','mode','-a' if change else '-r',S8_QUIET],timeout=1.5,check=True,stdout=DEVNULL,stderr=DEVNULL)
        modes=sp.check_output(['makoctl','mode'],timeout=1.2,stderr=DEVNULL).decode().splitlines()
        return S8_QUIET in modes
    except (OSError,ValueError,sp.SubprocessError,UnicodeError):return None

def default_mic(toggle=False):
    if not SOUND_ENABLED:return None
    try:
        name=output('pactl','get-default-source',limit=.75)
        if not name or name.endswith('.monitor') or not re.fullmatch(r'[A-Za-z0-9._:-]+',name):return None
        env=dict(os.environ,LC_ALL='C')
        if toggle:sp.run(['pactl','set-source-mute',name,'toggle'],env=env,check=True,timeout=.8,stdout=DEVNULL,stderr=DEVNULL)
        val=sp.check_output(['pactl','get-source-mute',name],env=env,timeout=.8,stderr=DEVNULL).strip()
        return {b'Mute: yes':True,b'Mute: no':False}.get(val)
    except (OSError,ValueError,sp.SubprocessError):return None

class DesktopPlus:
    def desktop_extras_init(self):
        # D-Bus activation runs off the UI thread and never starts discovery.
        if not TEST:self.async_io(s8_bt_activate,lambda _:None)
        self._arrange_later=0
        self._arrange_watch=None
        self._quiet_mode=False
        self._quick_serial=0
        self._quiet_busy=False
        self._mic_busy=False
        self._quiet_value=self.cfg['quietMode']
        self._quiet_mode=self._quiet_value
        if self._quiet_value:
            self.async_io(lambda:quiet_state(True),self.show_quiet)
        self.watch_arrangement()
        if self.cfg['autoArrange']:self.arrange_soon()
    def watch_arrangement(self):
        if self._arrange_watch:
            self._arrange_watch.cancel();self._arrange_watch=None
        enabled=self.cfg['autoArrange']
        if self.read_desktop('/desktop-icons/s800-auto-arrange','bool',False)!=enabled:
            if not self.write_desktop('/desktop-icons/s800-auto-arrange','bool',enabled):
                if enabled:notice('无法保存自动排列选项')
                return
        if not enabled:return
        try:
            self._arrange_watch=Gio.File.new_for_path(str(DESKTOP)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES,None)
            self._arrange_watch.set_rate_limit(200)
            self._arrange_watch.connect('changed',self.desktop_file_event)
        except GLib.Error:pass
    def desktop_file_event(self,m,f,other,kind):
        if kind in (Gio.FileMonitorEvent.CREATED,Gio.FileMonitorEvent.DELETED,Gio.FileMonitorEvent.RENAMED,
                    Gio.FileMonitorEvent.MOVED_IN,Gio.FileMonitorEvent.MOVED_OUT):
            self.arrange_soon()
    def arrange_soon(self):
        if self._arrange_later:GLib.source_remove(self._arrange_later)
        def delayed():
            self._arrange_later=0
            if self.cfg['autoArrange']:self.arrange_now(False)
        self._arrange_later=later(650,delayed)
    def arrange_now(self,show=True):
        if show:
            if self.present_tool(('xfdesktop-m6','xfdesktop'),('排列图标','Arrange Icons','排列圖示')):return
            if getattr(self,'_arrange_pending',False):return
            self._arrange_pending=True
        def result(conn,r,*_):
            if show:self._arrange_pending=False
            try:conn.call_finish(r)
            except GLib.Error:
                if show:notice('无法整理桌面','暂时无法连接到桌面组件')

        self.get_dbus_connection().call('org.xfce.xfdesktop','/org/xfce/xfdesktop','org.gtk.Actions',
            'Activate',GLib.Variant('(sava{sv})',('arrange' if show else 's800-arrange',[],{})),None,Gio.DBusCallFlags.NO_AUTO_START,2200 if show else 2000,None,result)
    def arrange_options(self):
        switch=Gtk.Switch(active=self.cfg['autoArrange'])
        def change(_w,value):
            self.cfg['autoArrange']=bool(value)
            self.save()
            self.watch_arrangement()
            if value:self.arrange_soon()
            return False
        switch.connect('state-set',change)
        self.option('view','自动排列图标',None,ctrl=switch)
        self.option('desktop','立即整理',None,ctrl=btn('整理图标',self.arrange_now,'secondary'))
    def show_quiet(self,value):
        if value is not None:self._quiet_mode=value
        quiet=self._quiet_mode
        if 'quick' in self.popup_cache and getattr(self,'quiet_btn',None):
            mark(self.quiet_btn,'connected',quiet)
            self.quiet_cap.set_text('免打扰已开' if quiet else '免打扰')
            self.quiet_btn.set_sensitive(not self._quiet_busy and value is not None)
            self.quiet_btn.get_accessible().set_name('关闭免打扰' if quiet else '开启免打扰')
        if 'date' in self.popup_cache and getattr(self,'notice_quiet',None):
            self.notice_quiet.get_child().set_text('已免打扰' if quiet else '免打扰')
            self.notice_quiet.set_sensitive(not self._quiet_busy and value is not None)
            mark(self.notice_quiet,'on',quiet)
    def toggle_quiet(self):
        if self._quiet_busy:return
        requested=not self._quiet_mode
        self._quiet_busy=True
        self.show_quiet(self._quiet_mode)
        def done(value):
            self._quiet_busy=False
            if value==requested:
                self.cfg['quietMode']=value
                self.save()
            else:notice('暂时无法更改免打扰')
            self.show_quiet(value)
        self.async_io(lambda:quiet_state(requested),done)
    def show_mic(self,value):
        if 'quick' not in self.popup_cache or not getattr(self,'mic_btn',None):return
        self.mic_btn.set_sensitive(value is not None and not self._mic_busy)
        mark(self.mic_btn,'connected',value is False)
        self.mic_cap.set_text('无麦克风' if value is None else '麦克风静音' if value else '麦克风开启')
        self.mic_btn.get_accessible().set_name('无麦克风' if value is None else '取消麦克风静音' if value else '静音麦克风')
        self.mic_btn.get_child().set_from_icon_name('microphone-sensitivity-'+('muted' if value is not False else 'high')+'-symbolic',Gtk.IconSize.LARGE_TOOLBAR)
    def toggle_mic(self):
        if self._mic_busy:return
        self._mic_busy=True
        self._quick_serial+=1
        self.mic_btn.set_sensitive(False)
        def done(value):
            self._mic_busy=False
            if value is None:notice('未能切换麦克风','请检查声音输入设备')
            self.show_mic(value)
        self.async_io(lambda:default_mic(True),done)
    def sync_extra(self):
        self._quick_serial+=1
        seq=self._quick_serial
        def updated(res):
            if seq!=self._quick_serial:return
            if not self._quiet_busy:self.show_quiet(res[0])
            if not self._mic_busy:self.show_mic(res[1])
        self.async_io(lambda:(quiet_state(),default_mic() if self.opened=='quick' else None),updated)
    def extra_keys(self,grid):
        for index,sym,name,fn in (
            (0,'night-light-symbolic','免打扰',self.toggle_quiet),
            (1,'microphone-sensitivity-muted-symbolic','麦克风',self.toggle_mic),
            (2,'audio-headset-symbolic','设备管理',lambda:self.command('devices'))):
            im=Gtk.Image.new_from_icon_name(sym,Gtk.IconSize.LARGE_TOOLBAR);im.set_pixel_size(21)
            unit=box(v=True,gap=5)
            b=pack(unit,btn(im,fn,'quickkey'))
            b.set_size_request(-1,46)
            b.get_accessible().set_name(name)
            caption=pack(unit,label(name,'small',.5))
            grid.attach(unit,index,2,1,1)
            if index==0:self.quiet_btn,self.quiet_cap=b,caption
            if index==1:
                self.mic_btn,self.mic_cap=b,caption
                b.set_sensitive(False)

"""Read-only enumeration, plus explicit user-initiated local input actions."""
from pathlib import Path
import os,re,json,stat,subprocess as sp
SRC_ALLOWED=re.compile(r'^[A-Za-z0-9_.:-]{1,200}$')
def video_inputs():
    """One row per real V4L2 capture node. Metadata streams are never offered."""
    props=Path('/run/udev/data')
    result=[]
    for node in sorted(Path('/sys/class/video4linux').glob('video[0-9]*')):
        try:
            if not re.fullmatch(r'video[0-9]+',node.name):continue
            if (node/'device/driver').resolve()!=Path('/sys/bus/usb/drivers/uvcvideo'):continue
            dev=Path('/dev')/node.name
            st=dev.lstat()
            if not stat.S_ISCHR(st.st_mode) or st.st_uid or os.major(st.st_rdev)!=81:continue
            key=f'81:{os.minor(st.st_rdev)}'
            if (node/'dev').read_text().strip()!=key:continue
            meta=props/('c'+key)
            if meta.is_symlink() or not meta.is_file() or meta.stat().st_uid:continue
            records=meta.read_bytes().splitlines()
            if not {b'E:ID_BUS=usb',b'E:ID_USB_DRIVER=uvcvideo'}.issubset(records):continue
            if not any(i.startswith(b'E:ID_V4L_CAPABILITIES=') and b':capture:' in i for i in records):continue
            name=(node/'name').read_text().strip().split(':')[0] or 'USB 摄像头'
            result.append((str(dev),name[:64],os.access(dev,os.R_OK|os.W_OK)))
        except (OSError,ValueError,RuntimeError):continue
    return result
def s8_audio_title(identifier,desc,kind):
    title=desc.strip() if isinstance(desc,str) else ''
    if not title or title.lower() in ('(null)','null','n/a','unknown','none'):
        title='麦克风' if kind=='sources' else '扬声器'
    title=' '.join(title.split())[:42]
    if 'hdmi' in identifier.lower():return 'HDMI 显示器'
    if 'platform-es8389' in identifier:return '本机音频输入' if kind=='sources' else '耳机和音箱'
    if 'platform-' in identifier:return '本机音频输入' if kind=='sources' else '本机音频输出'
    if 'usb' in identifier.lower():return 'USB  ·  '+title.removesuffix(' Mono')
    return title

def pulse_items(kind,available):
    if not available:return []
    one={'sources':'source','sinks':'sink'}[kind]
    def get(*args):
        return sp.check_output(['pactl',*args],stderr=sp.DEVNULL,timeout=1.3).decode().strip()
    items=[]
    try:
        current=get('get-default-'+one)
        for row in json.loads(get('-f','json','list',kind)):
            identifier=row.get('name','')
            if not SRC_ALLOWED.fullmatch(identifier) or identifier.endswith('.monitor') or identifier=='auto_null':continue
            title=s8_audio_title(identifier,row.get('description'),kind)
            items.append((identifier,title[:40],current==identifier,bool(row.get('mute'))))
    except (KeyError,TypeError,ValueError,OSError,sp.SubprocessError):pass
    return sorted(items,key=lambda x:not x[2])
def pulse_action(kind,identifier,mute=None):
    if not SRC_ALLOWED.fullmatch(identifier):return False
    try:
        op={'sources':'source','sinks':'sink'}[kind]
        args=['set-default-'+op,identifier] if mute is None else ['set-'+op+'-mute',identifier,str(int(mute))]
        sp.run(['pactl',*args],stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True,timeout=1.3)
        return True
    except (KeyError,OSError,sp.SubprocessError):return False

BLUE='org.bluez'
# BlueZ associates discovery with the caller's D-Bus connection. Keep it
# alive until StopDiscovery, and reconnect if the system bus restarts.
_s8_bluez_bus=None
def s8_bt_connection():
    from gi.repository import Gio
    global _s8_bluez_bus
    if _s8_bluez_bus is None or _s8_bluez_bus.is_closed():
        _s8_bluez_bus=Gio.bus_get_sync(Gio.BusType.SYSTEM,None)
    return _s8_bluez_bus
def bt_call(bus,path,iface,method,value=None,timeout=1700):
    from gi.repository import Gio
    return bus.call_sync(BLUE,path,iface,method,value,None,Gio.DBusCallFlags.NO_AUTO_START,timeout,None).unpack()
BT_PATH=re.compile(r'/org/bluez/hci[0-9]+/dev_(?:[A-Fa-f0-9]{2}_){5}[A-Fa-f0-9]{2}')
BT_MAC=re.compile(r'(?:[A-Fa-f0-9]{2}[-:_]){5}[A-Fa-f0-9]{2}')
BT_ICONS={'audio-headset':'audio-headset','audio-headphones':'audio-headphones','audio-card':'audio-speakers',
          'input-keyboard':'input-keyboard','input-mouse':'input-mouse','input-gaming':'input-gaming',
          'phone':'phone','computer':'computer','video-display':'video-display','camera-photo':'camera-photo'}

def s8_bt_title(value):
    import unicodedata
    if not isinstance(value,str):return ''
    text=''.join(c for c in value[:256] if unicodedata.category(c) not in ('Cc','Cf','Cs'))
    return ' '.join(text.split())[:50]

def s8_bt_allowed():
    # Keep an isolated desktop from using the HDMI user's controller.
    if not globals().get('TEST',False):return True
    prefix='unix:path='+str(Path.home().parent)+'/mockbt-'
    return (Path.home().parent.parent==Path('/tmp') and Path.home().parent.name.startswith('s800-qa.')
            and os.environ.get('DBUS_SYSTEM_BUS_ADDRESS','').startswith(prefix)
            and ';' not in os.environ['DBUS_SYSTEM_BUS_ADDRESS'])

def s8_bt_activate():
    from gi.repository import Gio,GLib
    if globals().get('TEST',False) or not Path('/etc/bluetooth/s800.conf').is_file():return False
    try:
        dbus='org.freedesktop.DBus'
        rv=s8_bt_connection().call_sync(dbus,'/org/freedesktop/DBus',dbus,'StartServiceByName',
              GLib.Variant('(su)',(BLUE,0)),None,Gio.DBusCallFlags.NO_AUTO_START,4500,None)
        return rv.unpack()[0] in (1,2)
    except (OSError,GLib.Error):return False

def s8_bt_rows(objects,path):
    items=[]
    icons={}
    anonymous=set()
    for p,props in objects.items():
        d=props.get(BLUE+'.Device1',{})
        if not d or d.get('Adapter')!=path or not BT_PATH.fullmatch(p) or not p.startswith(path+'/dev_'):continue
        # Raw BLE addresses would otherwise crowd out keyboards, speakers and phones.
        title=s8_bt_title(d.get('Alias')) or s8_bt_title(d.get('Name'))
        if BT_MAC.fullmatch(title):title=s8_bt_title(d.get('Name'))
        if not title or BT_MAC.fullmatch(title):
            anonymous.add(p)
            title='未命名设备  ·  '+p[-5:].replace('_','').upper()
        icons[p]=BT_ICONS.get(d.get('Icon'),'bluetooth')
        items.append((p,title,bool(d.get('Connected')),bool(d.get('Paired'))))
    items.sort(key=lambda x:(not x[2],not x[3],x[0] in anonymous,x[1].casefold(),x[0]))
    rows=items[:64]
    return dict(devices=rows,icons={r[0]:icons[r[0]] for r in rows},
                anonymous={r[0] for r in rows if r[0] in anonymous},truncated=len(items)>len(rows))

def bluetooth_state():
    from gi.repository import Gio,GLib
    try:
        if not s8_bt_allowed():return {'service':False,'hardware':False}
        b=s8_bt_connection()
        try:objects,=bt_call(b,'/','org.freedesktop.DBus.ObjectManager','GetManagedObjects')
        except GLib.Error:
            if not s8_bt_activate():raise
            objects,=bt_call(b,'/','org.freedesktop.DBus.ObjectManager','GetManagedObjects')
    except GLib.Error:
        try:hardware=any(Path('/sys/class/bluetooth').glob('hci[0-9]*'))
        except OSError:hardware=False
        return {'service':False,'hardware':hardware}
    for path,kinds in objects.items():
        a=kinds.get(BLUE+'.Adapter1')
        if a is None or not re.fullmatch('/org/bluez/hci[0-9]+',path):continue
        return dict(service=True,hardware=True,adapter=path,power=bool(a.get('Powered')),
                    **s8_bt_rows(objects,path))
    return {'service':True,'hardware':False}
def bluetooth_action(path,action):
    if not s8_bt_allowed():return False
    from gi.repository import Gio,GLib
    try:
        b=s8_bt_connection()
        if re.fullmatch('/org/bluez/hci[0-9]+',path):
            if action in ('off','on'):
                opts=GLib.Variant('(ssv)',(BLUE+'.Adapter1','Powered',GLib.Variant('b',action=='on')))
                bt_call(b,path,'org.freedesktop.DBus.Properties','Set',opts,5000)
            elif action in ('StartDiscovery','StopDiscovery'):
                bt_call(b,path,BLUE+'.Adapter1',action,timeout=5000)
            else:return False
        elif BT_PATH.fullmatch(path) and action in ('Pair','Connect','Disconnect'):
            bt_call(b,path,BLUE+'.Device1',action,timeout=25000)
        else:return False
        return True
    except (GLib.Error,ValueError,OSError):return False


class S8Pairing:
    """One explicit local action, one peer and one disposable bus connection.

    run() belongs on a worker. Gio dispatches incoming calls on GTK's default
    main context, which also owns the prompt and any outstanding reply.
    """
    path='/com/tsingwin/S800/Pairing'
    manager=BLUE+'.AgentManager1'
    methods=(('Release','',''),('Cancel','',''),('RequestConfirmation','ou',''),
             ('RequestAuthorization','o',''),('AuthorizeService','os',''),
             ('RequestPasskey','o','u'),('RequestPinCode','o','s'),
             ('DisplayPinCode','os',''),('DisplayPasskey','ouq',''))
    def __init__(self,device,prompt):
        from gi.repository import Gio
        if not BT_PATH.fullmatch(device) or not s8_bt_allowed():raise ValueError('Invalid Bluetooth device')
        self.device,self.prompt=device,prompt
        self.bus=self.owner=self.pending=None
        self.cancellable=Gio.Cancellable()
        self.active=False
        self.phase='register'
    @staticmethod
    def reject(inv):
        inv.return_dbus_error('org.bluez.Error.Rejected','Request not approved')
    def discard(self):
        if self.pending is not None:
            inv,_=self.pending
            self.pending=None
            self.reject(inv)
    def cancel(self):
        self.cancellable.cancel()
        self.discard()
    def confirm(self,text=''):
        from gi.repository import GLib
        if not self.active or self.cancellable.is_cancelled() or not self.pending:return False
        inv,method=self.pending
        args=GLib.Variant('()',())
        if method=='RequestPasskey':
            if not re.fullmatch('[0-9]{1,6}',text):return False
            args=GLib.Variant('(u)',(int(text),))
        if method=='RequestPinCode':
            if not re.fullmatch('[0-9A-Za-z]{1,16}',text):return False
            args=GLib.Variant('(s)',(text,))
        self.pending=None
        inv.return_value(args)
        return True
    def handle(self,bus,sender,path,iface,method,value,inv):
        from gi.repository import GLib
        args=value.unpack()
        if (sender!=self.owner or not self.active or self.cancellable.is_cancelled()
                or (args and args[0]!=self.device)):
            self.reject(inv)
            return
        empty=GLib.Variant('()',())
        if method in ('Release','Cancel'):
            self.discard()
            inv.return_value(empty)
            if method=='Release':self.cancellable.cancel()
            else:self.prompt('Waiting','',0)
            return
        if not args or self.pending is not None:
            self.reject(inv)
            return
        code=''
        if method in ('RequestConfirmation','DisplayPasskey'):
            if args[1]>999999:
                self.reject(inv)
                return
            code=f'{args[1]:06d}'
        elif method=='DisplayPinCode':
            if not re.fullmatch('[a-zA-Z0-9]{1,16}',args[1]):
                self.reject(inv)
                return
            code=args[1].zfill(6) if args[1].isdigit() else args[1]
        if method.startswith('Display'):inv.return_value(empty)
        else:self.pending=inv,method
        self.prompt(method,code,min(args[2],6) if method=='DisplayPasskey' else 0)
    def run(self):
        from gi.repository import Gio,GLib
        flags=Gio.DBusConnectionFlags
        node='<node><interface name="org.bluez.Agent1">'
        for name,inputs,outputs in self.methods:
            node+='<method name="'+name+'">'
            for direction,fields in (('in',inputs),('out',outputs)):
                node+=''.join('<arg type="'+t+'" direction="'+direction+'"/>' for t in fields)
            node+='</method>'
        info=Gio.DBusNodeInfo.new_for_xml(node+'</interface></node>')
        obj=0
        registered=False
        def send(path,iface,name,params=None,ms=2400,cleanup=False):
            return self.bus.call_sync(self.owner,path,iface,name,params,None,Gio.DBusCallFlags.NO_AUTO_START,ms,
                                      None if cleanup else self.cancellable)
        try:
            addr=Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM,self.cancellable)
            self.bus=Gio.DBusConnection.new_for_address_sync(addr,flags.AUTHENTICATION_CLIENT|flags.MESSAGE_BUS_CONNECTION,
                                                             None,self.cancellable)
            self.bus.set_exit_on_close(False)
            dbus='org.freedesktop.DBus'
            self.owner,=self.bus.call_sync(dbus,'/org/freedesktop/DBus',dbus,'GetNameOwner',GLib.Variant('(s)',(BLUE,)),
                None,Gio.DBusCallFlags.NO_AUTO_START,1600,self.cancellable).unpack()
            obj=self.bus.register_object(self.path,info.interfaces[0],self.handle,None,None)
            if not obj:return 'unavailable'
            self.active=True
            send('/org/bluez',self.manager,'RegisterAgent',GLib.Variant('(os)',(self.path,'KeyboardDisplay')))
            registered=True
            self.phase='pair'
            send(self.device,BLUE+'.Device1','Pair',ms=65000)
            self.phase='connect'
            send(self.device,BLUE+'.Device1','Connect',ms=16000)
            return 'connected'
        except GLib.Error as ex:
            name=Gio.DBusError.get_remote_error(ex) or ''
            if self.phase=='pair' and (self.cancellable.is_cancelled() or not name):
                try:send(self.device,BLUE+'.Device1','CancelPairing',ms=1300,cleanup=True)
                except GLib.Error:pass
            if self.phase=='connect':
                return 'connected' if name==BLUE+'.Error.AlreadyConnected' else 'paired'
            if self.cancellable.is_cancelled() or name.endswith('AuthenticationCanceled'):return 'cancelled'
            if name.endswith(('AuthenticationFailed','AuthenticationRejected')):return 'rejected'
            if name.endswith(('UnknownObject','DoesNotExist')):return 'missing'
            return 'failed'
        except Exception:return 'failed'
        finally:
            self.active=False
            if registered:
                try:send('/org/bluez',self.manager,'UnregisterAgent',GLib.Variant('(o)',(self.path,)),1300,True)
                except GLib.Error:pass
            if obj:self.bus.unregister_object(obj)
            if self.bus is not None:
                try:self.bus.close_sync(None)
                except GLib.Error:pass

def system_devices(allow):
    result=[]
    for fn,default in [(video_inputs,[]),(lambda:pulse_items('sources',allow),[]),
                       (lambda:pulse_items('sinks',allow),[]),(bluetooth_state,{'service':False,'hardware':False})]:
        try:result.append(fn())
        except Exception:result.append(default)
    return tuple(result)

"""S800 Settings. Do not probe cameras or read audio to enumerate a device."""
S8_BASE=HOME.parent if TEST else Path('/opt/s800-desktop-v11')
S8_DESKTOP_VERSION='1.1.84'
S8_LAYOUT_KEYS=('pinned','startPins','search','bar','position','accent','motion','searchIcon',
                'showDesktop','showDate','taskView','taskPreview','showPlaces','showRecent','autoArrange')
S8_DESKTOP_BACKUP=HOME/'.local/share/s800-ui-v11/saved-layout.json'
S8_FACTORY_WALL=LOOK/'wallpapers/TsingWin-Tide.png'

def s8_sysinfo():
    def read(path):return Path(path).read_text().strip()
    data={}
    try:
        rows=read('/proc/stat').splitlines()
        values=list(map(int,rows[0].split()[1:9]))
        data['ticks']=(sum(values),sum(values[3:5]))
        data['cores']=sum(bool(re.match(r'^cpu\d+ ',r)) for r in rows)
    except (ValueError,OSError,IndexError):pass
    try:
        ram={row.split(':')[0]:int(row.split(':')[1].split()[0]) for row in read('/proc/meminfo').splitlines()}
        data['memory']=(ram['MemTotal']-ram['MemAvailable'],ram['MemTotal'])
    except (ValueError,OSError,KeyError,IndexError):pass
    try:
        t=Path('/sys/class/thermal/thermal_zone0')
        if read(t/'type')=='soc-thermal':
            temp=int(read(t/'temp'))/1000
            if -15<temp<140:data['temp']=temp
    except (ValueError,OSError):pass
    try:
        raw=read('/sys/class/devfreq/fb000000.gpu/load')
        values=re.fullmatch(r'(\d+)@(\d+)Hz',raw)
        if values:data['gpu']=(min(100,int(values[1])),int(values[2])//1000000)
    except (ValueError,OSError):pass
    try:data['uptime']=int(float(read('/proc/uptime').split()[0]))
    except (ValueError,OSError,IndexError):pass
    return data

def stale_thumbnails(clear=False):
    # A strict allowlist. Never traverse an alias into a document folder.
    base=HOME/'.cache/thumbnails'
    if not base.exists():return (0,0)
    if base.is_symlink() or base.resolve()!=base or base.stat().st_uid!=os.getuid():return None
    count=size=0
    deadline=time.monotonic()+4.
    before=time.time()-30*86400
    for key in ('normal','large','x-large','xx-large'):
        try:
            fd=os.open(base/key,os.O_NOFOLLOW|os.O_DIRECTORY|os.O_RDONLY|os.O_CLOEXEC)
        except OSError:continue
        try:
            if os.fstat(fd).st_uid!=os.getuid():continue
            with os.scandir(fd) as iterator:
                for item in iterator:
                    if time.monotonic()>deadline:return count,size
                    if not re.fullmatch('[0-9a-f]{32}[.]png',item.name):continue
                    try:
                        st=item.stat(follow_symlinks=False)
                        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or max(st.st_atime,st.st_mtime)>before:continue
                        if clear:os.unlink(item.name,dir_fd=fd)
                        count+=1;size+=st.st_size
                    except OSError:continue
        finally:os.close(fd)
    return count,size

def s8_visible(win):
    return win and win.get_mapped() and win.get_window() and not win.get_window().get_state()&Gdk.WindowState.ICONIFIED

class SystemHub:
    def hub_intro(self,symbol,title,info,controls=None):
        panel=pack(self.detail,box('hubhead',gap=13))
        pack(panel,icon(symbol,40))
        body=pack(panel,box(v=True,gap=3),True)
        pack(body,label(title,'hubtitle',limit=25))
        lower=pack(body,label(info,'muted',limit=35)) if info is not None else None
        body.set_valign(A.CENTER)
        if controls is not None:end(panel,controls).set_valign(A.CENTER)
        return lower
    def hub_line(self,body,symbol,name,detail,ctrl=None):
        item=pack(body,box('hubline',gap=12))
        glyph=symbol if isinstance(symbol,Gtk.Widget) else icon(symbol,24)
        pack(item,glyph)
        text=pack(item,box(v=True,gap=3),True)
        main=label(name,'optionname',limit=20)
        main.set_single_line_mode(True)
        pack(text,main)
        caption=pack(text,label(detail,'muted',limit=28)) if detail is not None else None
        text.set_valign(A.CENTER)
        if ctrl:end(item,ctrl).set_valign(A.CENTER)
        return caption
    def hub_title(self,body,title,extra=None):
        row=pack(body,box('hubsection',gap=10))
        pack(row,label(title,'strong'),True)
        if extra:end(row,extra)
        return row
    def hub_confirm(self,title,message,fn,text='确定'):
        if self.present_modal():return
        dialog=Gtk.Dialog(title=title,transient_for=self.settings,modal=True,destroy_with_parent=True)
        dialog.set_decorated(False)
        panel=pack(dialog.get_content_area(),box('hubdialog',v=True,gap=12))
        pack(panel,label(title,'hubtitle'))
        l=pack(panel,label(message,'muted'))
        l.set_max_width_chars(30);l.set_line_wrap(True);l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        actions=pack(panel,box(gap=9))
        end(actions,btn(text,lambda:dialog.response(Gtk.ResponseType.OK),'primary'))
        cancel=end(actions,btn('取消',dialog.destroy,'secondary'))
        def answer(d,result):
            d.destroy()
            if result==Gtk.ResponseType.OK:fn()
        dialog.connect('response',answer);dialog.show_all();cancel.grab_focus()
    def runtime_page(self):
        status=self.hub_intro('monitor','MINIAI-S900  ·  RK3588S','正在读取运行信息…',btn('任务管理器',lambda:self.launch('taskmgr'),'secondary'))
        tiles=pack(self.detail,box('hubtiles',gap=9,homogeneous=True))
        metrics=[]
        for name,theme in [('处理器','ocean'),('内存','forest'),('芯片温度','orchid')]:
            tile=pack(tiles,box('hubtile',theme,v=True,gap=4),True)
            pack(tile,label(name,'muted'))
            number=pack(tile,label('—','hubnumber'))
            gauge=pack(tile,Gtk.ProgressBar())
            note=pack(tile,label('读取中','hubfoot',limit=18))
            metrics.append((number,gauge,note))
        def draw(i,title,fraction,comment):
            n,b,text=metrics[i]
            if n.get_text()!=title:n.set_text(title)
            b.set_fraction(min(1,max(0,fraction)))
            if text.get_text()!=comment:text.set_text(comment)
        gpu=self.hub_line(self.detail,'graphics','图形处理器','Mali-G610',btn('图形与性能',lambda:self.goto('graphics'),'secondary'))
        last=None
        def update():
            nonlocal last
            if not self.settings or not tiles.get_parent():return False
            if last and not s8_visible(self.settings):return True
            state=s8_sysinfo()
            if 'ticks' in state:
                total,idle=state['ticks']
                if last and total>last[0]:
                    frac=max(0.,min(1.,1.-(idle-last[1])/(total-last[0])))
                    draw(0,f'{frac:.0%}',frac,str(state['cores'])+' 核在线')
                last=(total,idle)
            else:draw(0,'—',0,'无法读取')
            if 'memory' in state:
                used,all_=state['memory']
                draw(1,f'{used/all_:.0%}',used/all_,f'{used/1048576:.1f} / {all_/1048576:.1f} GiB')
            else:draw(1,'—',0,'无法读取')
            if 'temp' in state:
                temp=state['temp'];draw(2,f'{temp:.1f} °C',temp/100,'SoC 传感器')
            else:draw(2,'—',0,'未提供温度')
            if 'gpu' in state:gpu.set_text('Mali-G610    ·    %d%%    ·    %d MHz'%state['gpu'])
            seconds=state.get('uptime')
            if seconds is not None:
                status.set_text(f'已运行 {seconds//86400} 天 {seconds//3600%24} 小时 {seconds//60%60} 分钟')
            else:status.set_text('运行时间不可用')
            return True
        update()
        timer=GLib.timeout_add(1000,update)
        tiles.connect('destroy',lambda *_:GLib.source_remove(timer) if GLib.MainContext.default().find_source_by_id(timer) else None)
        self.hub_title(self.detail,'存储空间')
        storage=pack(self.detail,box('hubstorage',v=True,gap=6))
        top=pack(storage,box(gap=8))
        pack(top,icon(s8_drive_glyph('disk',32),32))
        pack(top,label('本地磁盘','strong'),True)
        storage_label=end(top,label('','muted'))
        meter=pack(storage,Gtk.ProgressBar())
        note=pack(storage,label('','muted'))
        def sync_disk():
            try:
                total,used,free=shutil.disk_usage('/home' if TEST else HOME)
                storage_label.set_text(f'{free/2**30:.1f} GiB 可用，共 {total/2**30:.1f} GiB')
                meter.set_fraction(used/max(1,total))
                mark(meter,'lowspace',free<total*.1)
                note.set_text(f'已用 {used/2**30:.1f} GiB    ·    系统保留 {max(0,total-used-free)/2**30:.1f} GiB')
            except OSError:storage_label.set_text('暂时无法读取容量')
        sync_disk()
        actions=pack(storage,box(gap=8))
        for k,title in [('computer','此电脑'),('downloads','下载'),('trash','回收站')]:
            pack(actions,btn(title,lambda what=k:self.storage84(what),'secondary'))
        end(actions,btn(icon('refresh',16),sync_disk,'sidebtn','刷新容量'))
        clear_btn=btn('检查缓存',None,'secondary')
        desc=self.hub_line(self.detail,'trash','缩略图缓存','仅处理 30 天前的旧缩略图',clear_btn)
        def result(data,clean):
            if not desc.get_parent():return
            clear_btn.set_sensitive(True)
            if data is None:desc.set_text('暂时无法读取缓存');return
            n,size=data
            if clean:
                desc.set_text('已清理 '+GLib.format_size(size))
                sync_disk()
            elif n:
                desc.set_text(f'{n} 项    ·    '+GLib.format_size(size))
                self.hub_confirm('清理旧的缩略图？','仅清理 30 天未使用的文件缩略图，保留原文件。需要时会重新生成。',lambda:scan(True),'清理缓存')
            else:desc.set_text('没有需要清理的旧缩略图')
        def scan(clean):
            clear_btn.set_sensitive(False)
            desc.set_text('正在检查…' if not clean else '正在清理…')
            def work():
                try:return stale_thumbnails(clean)
                except OSError:return None
            self.async_io(work,lambda data:result(data,clean))
        clear_btn.connect('clicked',lambda *_:scan(False))
        self.hub_title(self.detail,'桌面恢复')
        self.reset_options()
    def reset_options(self):
        row=box(gap=7)
        restore=pack(row,btn('撤销恢复',lambda:self.apply_user_layout(True),'secondary'))
        restore.set_sensitive(S8_DESKTOP_BACKUP.is_file() and not S8_DESKTOP_BACKUP.is_symlink())
        def ask():
            self.hub_confirm('恢复桌面布局？','恢复开始菜单和任务栏的固定项、默认主题色、图标大小和潮汐壁纸。会保留当前布局备份，文件、应用、登录状态、鼠标和网络设置保持原样。',lambda:self.apply_user_layout(False),'恢复布局')
        pack(row,btn('恢复默认',ask,'secondary'))
        self.hub_line(self.detail,'desktop','恢复桌面布局',None,row)
    def apply_user_layout(self,undo):
        old={k:self.cfg[k] for k in S8_LAYOUT_KEYS}
        old['wallpaper']=self.read_desktop(WALL_KEY+'last-image','string',str(S8_FACTORY_WALL))
        old['tips']=self.read_desktop('/desktop-icons/show-tooltips','bool',False)
        old['size']=int(self.read_desktop('/desktop-icons/icon-size','uint',68))
        before=self.cfg.copy()
        def apply(record):
            path=Path(record.get('wallpaper',''))
            if not path.is_absolute() or not path.is_file():raise ValueError()
            size=record['size']
            if type(size)!=int or not 12<=size<=256 or type(record['tips'])!=bool:raise ValueError()
            value=preferences(record)
            for item,typ,v in [('/desktop-icons/show-tooltips','bool',record['tips']),('/desktop-icons/icon-size','uint',size)]:
                if self.read_desktop(item,typ,False if typ=='bool' else 0)!=v and not self.write_desktop(item,typ,v):raise OSError()
            for prefix in ([WALL_KEY] if TEST else [WALL_ALT,WALL_KEY]):
                if self.read_desktop(prefix+'last-image','string','')!=str(path):
                    if not self.write_desktop(prefix+'last-image','string',str(path)):raise OSError()
            self.cfg.update({k:value[k] for k in S8_LAYOUT_KEYS})
            self.cfg['wallpaper']=str(path)
            self._task_order=[]
            self.watch_arrangement()
            self.save(True)
        try:
            if S8_DESKTOP_BACKUP.resolve()!=S8_DESKTOP_BACKUP or S8_DESKTOP_BACKUP.is_symlink():raise OSError()
            if undo:
                if S8_DESKTOP_BACKUP.stat().st_size>32768:raise ValueError()
                target=json.loads(S8_DESKTOP_BACKUP.read_text())
                if not isinstance(target,dict) or any(k not in target for k in old):raise ValueError()
            else:
                update_file(S8_DESKTOP_BACKUP,json.dumps(old,ensure_ascii=False))
                target=dict(PREFS,wallpaper=str(S8_FACTORY_WALL),tips=False,size=68)
            if getattr(self,'wall_job',0):
                GLib.source_remove(self.wall_job);self.wall_job=0
            apply(target)
        except (KeyError,ValueError,TypeError,OSError,RuntimeError,GLib.Error):
            self.cfg=before
            try:apply(old)
            except Exception:pass
            notice('无法恢复布局','请检查备份和壁纸是否可用')
            return
        if undo:
            try:S8_DESKTOP_BACKUP.unlink()
            except OSError:pass
        notice('已撤销恢复' if undo else '已恢复默认桌面布局')
        if self.pref_mode in ('personal','runtime'):self.goto(self.pref_mode,back=True)
    def bt_pair_dialog(self,device,title,valid,begin,finish):
        dialog=Gtk.Dialog(title='蓝牙配对',transient_for=self.settings,modal=True,destroy_with_parent=True)
        dialog.set_decorated(False)
        dialog.set_resizable(False)
        panel=pack(dialog.get_content_area(),box('hubdialog','btpair',v=True,gap=13))
        heading=pack(panel,box(gap=10))
        pack(heading,Gtk.Image.new_from_icon_name('bluetooth-active-symbolic',Gtk.IconSize.LARGE_TOOLBAR))
        pack(heading,label('蓝牙配对','hubtitle'))
        pack(panel,label(title,'strong',limit=26)).set_single_line_mode(True)
        status=pack(panel,label('确认这是你的设备后，再配对并连接。','muted'))
        status.set_max_width_chars(29);status.set_line_wrap(True)
        status.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        code=pack(panel,label('','btcode',align=.5))
        entry=pack(panel,Gtk.Entry())
        entry.set_visibility(False)
        entry.set_input_hints(Gtk.InputHints.NO_SPELLCHECK|Gtk.InputHints.NO_EMOJI)
        buttons=pack(panel,box(gap=8))
        ok=end(buttons,btn('配对并连接',None,'primary'))
        cancel=end(buttons,btn('取消',dialog.destroy,'secondary'))
        started=False
        closed=False
        def waiting():
            status.set_text('正在配对，请保持设备靠近 MINIAI-S900…')
            code.hide();entry.set_text('');entry.hide();ok.hide()
            cancel.grab_focus()
        def ask(method,number,entered):
            if closed or not valid():job.cancel();return
            waiting()
            if method=='Waiting':return
            prompt={
                'RequestConfirmation':'请核对两台设备上的数字。只有完全一致时才确认。',
                'RequestPinCode':'请输入对方设备的 PIN 码，支持 1 至 16 位数字或英文字母。',
                'RequestPasskey':'请输入对方设备显示的数字配对码。',
                'DisplayPinCode':'请在对方设备输入以下配对码，然后按回车。',
                'DisplayPasskey':'请在对方设备输入以下配对码，然后按回车。',
                'RequestAuthorization':'允许这台设备与 MINIAI-S900 配对吗？',
                'AuthorizeService':'允许这台设备连接到 MINIAI-S900 吗？'}
            status.set_text(prompt[method])
            if number:
                code.set_text(number);code.show()
                if entered:status.set_text('已输入 %d / 6 位，请在对方设备上完成输入。'%entered)
            if method.startswith('Display'):return
            ok.get_child().set_text('数字一致' if method=='RequestConfirmation' else '确认')
            ok.show()
            if method in ('RequestPinCode','RequestPasskey'):
                digits=method=='RequestPasskey'
                entry.set_max_length(6 if digits else 16)
                entry.set_placeholder_text('数字配对码' if digits else 'PIN 码')
                entry.set_input_purpose(Gtk.InputPurpose.DIGITS if digits else Gtk.InputPurpose.PASSWORD)
                entry.show();entry.grab_focus()
        job=S8Pairing(device,ask)
        def done(result):
            job.discard()
            if not closed:dialog.destroy()
            finish(result)
        def submit(*_):
            nonlocal started
            if closed or not valid():return
            if not started:
                if not begin():dialog.destroy();return
                started=True
                waiting()
                self.async_io(job.run,done)
            elif job.confirm(entry.get_text()):
                waiting()
            elif entry.get_visible():
                status.set_text('配对码格式不正确，请重新输入。')
                entry.grab_focus()
        def destroy(*_):
            nonlocal closed
            closed=True
            entry.set_text('')
            if started:job.cancel()
        dialog.connect('destroy',destroy)
        dialog.connect('response',lambda *_:dialog.destroy())
        entry.connect('activate',submit);ok.connect('clicked',submit)
        dialog.show_all()
        entry.hide();code.hide();cancel.grab_focus()
        return dialog

    def devices_page(self):
        self._devices_serial=getattr(self,'_devices_serial',0)+1
        num=self._devices_serial
        reload_btn=btn('刷新',None,'secondary')
        msg=self.hub_intro('camera','已连接的设备','正在查找输入和输出设备…',reload_btn)
        radio=pack(self.detail,box(v=True,gap=7))
        body=pack(self.detail,box(v=True,gap=7))
        footer=self.subtle('摄像头预览 30 秒  ·  录音检测 6 秒')
        previous=None
        busy=False
        poll=0
        def valid():
            return self.settings and num==self._devices_serial and body.get_parent() is not None
        def external(kind,node):
            if TEST:
                notice('独立测试桌面未启用真实采集')
                return
            self.utility84(kind,'/usr/bin/python3','-IB',str(S8_BASE/'device_view.py'),kind,node)
        def perform(fn,action='设备设置'):
            nonlocal busy
            if busy or not valid():return
            reload_btn.set_sensitive(False);body.set_sensitive(False);radio.set_sensitive(False);busy=True
            msg.set_text('正在处理…')
            def finish(ok):
                nonlocal busy,previous
                busy=False
                if not valid():return
                body.set_sensitive(True);radio.set_sensitive(True)
                if not ok:notice(action+'未完成','请检查设备连接、系统服务和授权')
                previous=None
                refresh()
            self.async_io(fn,finish)
        def sound_control(category,identifier,mute=None):
            if SOUND_ENABLED:perform(lambda:pulse_action(category,identifier,mute),'声音设置')
        def audio(rows,cat):
            is_mic=cat=='sources'
            self.hub_title(body,'麦克风' if is_mic else '声音输出')
            if not rows:
                self.hub_line(body,'volume','暂未发现麦克风' if is_mic else '暂无音频输出',None)
            for identifier,name,current,muted in rows:
                actions=box(gap=6)
                if not current:pack(actions,btn('设为默认',lambda k=identifier:sound_control(cat,k),'secondary'))
                if current and is_mic:
                    test=pack(actions,btn('检测音量',lambda k=identifier:external('mic',k),'secondary'))
                    test.set_sensitive(not muted)
                pack(actions,btn('取消静音' if muted else '静音',lambda k=identifier,v=not muted:sound_control(cat,k,v),'secondary'))
                sym='audio-input-microphone' if is_mic else 'audio-speakers'
                glyph=Gtk.Image.new_from_icon_name(sym+'-symbolic',Gtk.IconSize.LARGE_TOOLBAR)
                note=('默认设备   ·   ' if current else '')+('已静音' if muted else '可用')
                self.hub_line(body,glyph,name,note,actions)
        scan=None
        scan_end=None
        scan_id=None
        found=False
        expand=False
        pairing=None
        current_bt=None
        last_bt=None
        def stop_scan(*_):
            nonlocal scan,scan_end,scan_id
            scan_id=None
            if scan_end is not None:
                if GLib.MainContext.default().find_source_by_id(scan_end):GLib.source_remove(scan_end)
                scan_end=None
            path,scan=scan,None
            if path:self.async_io(lambda:bluetooth_action(path,'StopDiscovery'),lambda _:None)
        def discover(adapter):
            nonlocal found,expand
            if scan:
                stop_scan();show_bt(current_bt,True)
                return
            def start():
                if not bluetooth_action(adapter,'StartDiscovery'):return False
                def begin():
                    nonlocal scan,scan_end,scan_id,found,expand
                    if not valid():
                        self.async_io(lambda:bluetooth_action(adapter,'StopDiscovery'),lambda _:None)
                        return False
                    scan=adapter
                    scan_id=token=object()
                    found=True
                    expand=False
                    def expired():
                        nonlocal scan_end
                        scan_end=None
                        if valid() and scan==adapter:
                            stop_scan();show_bt(current_bt,True)
                    scan_end=later(18000,expired)
                    def tick():
                        if not valid() or scan_id is not token:return False
                        if not s8_visible(self.settings):
                            stop_scan();show_bt(current_bt,True)
                            return False
                        if not busy:
                            def result(data):
                                if valid() and scan_id is token and not busy:show_bt(data)
                            self.async_io(bluetooth_state,result)
                        return True
                    GLib.timeout_add(1100,tick)
                    return False
                GLib.idle_add(begin)
                return True
            perform(start,'蓝牙搜索')
        def power(adapter,cmd):
            nonlocal found,expand
            stop_scan()
            found=expand=False
            perform(lambda:bluetooth_action(adapter,cmd),'蓝牙开关')
        def pair(device,title):
            nonlocal pairing
            if busy or not valid():return
            if pairing is not None:pairing.present();return
            stop_scan()
            show_bt(current_bt,True)
            def begin():
                nonlocal busy
                if not valid() or busy:return False
                busy=True;reload_btn.set_sensitive(False);body.set_sensitive(False);radio.set_sensitive(False)
                return True
            def finish(result):
                nonlocal busy
                busy=False
                if not valid():return
                radio.set_sensitive(True);body.set_sensitive(True);reload_btn.set_sensitive(True)
                if result=='connected':notice('蓝牙设备已配对并连接')
                elif result=='paired':notice('已配对','设备尚未连接，准备好后请点击“连接”。')
                elif result!='cancelled':
                    reason={'rejected':'配对码不一致或对方拒绝了请求。','missing':'设备已离开，请重新搜索。'}
                    notice('配对未完成',reason.get(result,'请确认设备处于配对模式，再试一次。'))
                refresh(True)
            def clear_dialog(*_):
                nonlocal pairing
                pairing=None
            pairing=self.bt_pair_dialog(device,title,valid,begin,finish)
            pairing.connect('destroy',clear_dialog)
        def visible_devices(show_unknown=False):
            nonlocal found,expand
            if show_unknown:expand=not expand
            else:found=expand=False
            show_bt(current_bt,True)
        def show_bt(bt,force=False):
            nonlocal current_bt,last_bt,expand,found
            if not valid() or bt is None:return
            if scan and (bt.get('adapter')!=scan or not bt.get('power')):stop_scan()
            if not bt.get('power'):expand=found=False
            current_bt=bt
            state=(bt,scan,found,expand)
            if not force and last_bt==state:return
            last_bt=state
            clear(radio)
            sym=Gtk.Image.new_from_icon_name('bluetooth-active-symbolic' if bt.get('power') else 'bluetooth-disabled-symbolic',Gtk.IconSize.LARGE_TOOLBAR)
            self.hub_title(radio,'蓝牙')
            if not bt.get('adapter'):
                note='已检测到控制器，正在等待蓝牙服务' if bt.get('hardware') else '请检查蓝牙适配器是否已插好'
                self.hub_line(radio,sym,'蓝牙不可用',note)
                radio.show_all()
                return
            adapter=bt['adapter']
            controls=box(gap=6)
            if bt['power']:
                pack(controls,btn('停止搜索' if scan else '搜索设备',lambda:discover(adapter),'secondary'))
            cmd='off' if bt['power'] else 'on'
            pack(controls,btn('关闭' if bt['power'] else '打开',lambda:power(adapter,cmd),'secondary'))
            note=None
            if scan:note='正在查找附近设备…'
            elif found:note='搜索结束'
            self.hub_line(radio,sym,'蓝牙已开启' if bt['power'] else '蓝牙已关闭',note,controls)
            known=[d for d in bt['devices'] if d[2] or d[3]]
            nearby=[d for d in bt['devices'] if not d[2] and not d[3]]
            def row_device(item):
                path,title,connected,paired=item
                if connected or paired:
                    op='Disconnect' if connected else 'Connect'
                    cap='断开连接' if connected else '连接'
                    action=lambda:perform(lambda:bluetooth_action(path,op),'蓝牙操作')
                else:
                    cap='配对'
                    action=lambda:pair(path,title)
                hint='已连接' if connected else '已配对' if paired else '可用设备'
                if path not in bt['anonymous'] and sum(d[1]==title for d in bt['devices'])>1:
                    hint+='  ·  尾号 '+path[-5:].replace('_','').upper()
                glyph=Gtk.Image.new_from_icon_name(bt['icons'][path]+'-symbolic',Gtk.IconSize.LARGE_TOOLBAR)
                self.hub_line(radio,glyph,title,hint,btn(cap,action,'secondary'))
            if bt['power']:
                for item in known:row_device(item)
                if found:
                    unknown=[d for d in nearby if d[0] in bt['anonymous']]
                    named=[d for d in nearby if d[0] not in bt['anonymous']]
                    fold=btn('收起',visible_devices,'secondary') if not scan else None
                    self.hub_title(radio,'附近的设备  ·  '+str(len(nearby))+('+' if bt.get('truncated') else ''),fold)
                    if not nearby:
                        pack(radio,label('正在搜索…' if scan else '未发现新设备','muted'))
                    for item in named:row_device(item)
                    if unknown:
                        text=('收起' if expand else '展开')+'未命名设备（%d）'%len(unknown)
                        pack(radio,btn(text,lambda:visible_devices(True),'secondary'))
                        if expand:
                            for item in unknown:row_device(item)
            radio.show_all()
        def render(data):
            nonlocal previous
            if not valid() or busy:return
            reload_btn.set_sensitive(True)
            cameras,sources,sinks,bt=data
            show_bt(bt)
            if data[:3]==previous:return
            previous=data[:3]
            clear(body)
            msg.set_text('%d 个摄像头  ·  %d 个音频输入  ·  %d 个音频输出'%(len(cameras),len(sources),len(sinks)))
            self.hub_title(body,'摄像头')
            if not cameras:self.hub_line(body,'camera','暂未发现摄像头',None)
            for node,name,usable in cameras:
                action=btn('预览画面',lambda k=node:external('camera',k),'secondary')
                action.set_sensitive(usable)
                self.hub_line(body,'camera',name,'USB 视频设备   ·   '+('可用' if usable else '需要设备权限'),action)
            audio(sources,'sources')
            audio(sinks,'sinks')
            body.show_all()
        def refresh(force=False):
            nonlocal poll,previous
            if not valid():return False
            if busy or not force and not s8_visible(self.settings):return True
            if force:previous=None
            poll+=1
            seq=poll
            self.async_io(lambda:system_devices(SOUND_ENABLED),lambda data:render(data) if seq==poll else None)
            return True
        reload_btn.connect('clicked',lambda *_:refresh(True))
        refresh(True)
        timer=GLib.timeout_add(3500,refresh)
        def end_page(*_):
            if GLib.MainContext.default().find_source_by_id(timer):GLib.source_remove(timer)
            if pairing is not None:pairing.destroy()
            stop_scan()
        body.connect('destroy',end_page)

"""TsingWin S800 desktop release format. No package code runs during verification."""
import hashlib, json, re, ctypes
from pathlib import Path

S8_VERSION='1.1.84'
S8_KEY='3ef6fa9228b67201432a6d3b313b7a68bef49455be342346de2e76e82d09243d'
S8_PRODUCT='TsingWin-S800-Desktop'
S8_TARGET='nanopi-m6-v2-aarch64'
S8_DOMAIN=b'TsingWin S800 desktop release v1\0'
S8_LIMIT=80*1024*1024
S8_INDEX_LIMIT=12*1024

class ReleaseError(ValueError):
    pass

def s8_require(ok,text='更新信息格式不正确'):
    if not ok:raise ReleaseError(text)

def s8_digest(blob):
    return hashlib.sha256(blob).hexdigest()

def s8_canonical(data):
    return json.dumps(data,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode('ascii')

def s8_version(v):
    s8_require(type(v) is str and re.fullmatch(r'(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2}',v),'版本号无效')
    return tuple(map(int,v.split('.')))

def s8_parse(blob):
    def unique(entries):
        result=dict(entries)
        s8_require(len(entries)==len(result))
        return result
    try:return json.loads(blob.decode('utf-8'),object_pairs_hook=unique,parse_constant=lambda _:s8_require(False))
    except (UnicodeError,ValueError,RecursionError,TypeError) as exc:
        raise ReleaseError('更新信息不完整或格式不正确') from exc

def s8_signature(message,sig,key,lib='/usr/lib/libsodium.so.26'):
    sodium=ctypes.CDLL(str(lib))
    check=sodium.crypto_sign_verify_detached
    check.argtypes=(ctypes.c_char_p,ctypes.c_char_p,ctypes.c_ulonglong,ctypes.c_char_p)
    check.restype=ctypes.c_int
    return sodium.sodium_init()>=0 and check(sig,message,len(message),key)==0

def s8_validate(rel):
    s8_require(type(rel) is dict and set(rel)=={'product','target','channel','version','previous','base','size',
        'filename','sha256','manifest','notes'})
    s8_require((rel['product'],rel['target'],rel['channel'])==(S8_PRODUCT,S8_TARGET,'stable'),'这份更新不适用于 MINIAI 桌面')
    s8_require(s8_version(rel['version'])>s8_version(rel['previous']),'更新版本顺序错误')
    s8_require(rel['filename']=='S800-Desktop-v'+rel['version']+'.tar.gz','安装包文件名不正确')
    s8_require(type(rel['size']) is int and 1024<=rel['size']<=S8_LIMIT,'安装包大小超出范围')
    for k in ('base','sha256','manifest'):
        s8_require(type(rel[k]) is str and re.fullmatch('[0-9a-f]{64}',rel[k]))
    notes=rel['notes']
    s8_require(type(notes) is list and 1<=len(notes)<=5 and all(
        type(n) is str and 1<=len(n)<=90 and n.isprintable() for n in notes))
    return rel

def s8_verified(blob,current,installed,*,lib='/usr/lib/libsodium.so.26',install=False):
    s8_require(0<len(blob)<=S8_INDEX_LIMIT,'请先选择签名清单 .json')
    env=s8_parse(blob)
    s8_require(type(env) is dict and set(env)=={'release','signature'},'请选择 MINIAI 桌面签名清单')
    sig=env['signature']
    s8_require(type(sig) is str and re.fullmatch('[0-9a-f]{128}',sig),'缺少有效的发布签名')
    rel=s8_validate(env['release'])
    s8_require(s8_signature(S8_DOMAIN+s8_canonical(rel),bytes.fromhex(sig),bytes.fromhex(S8_KEY),lib),
               '签名校验失败，已阻止安装')
    target=s8_version(rel['version'])
    if not install and target==s8_version(current):
        s8_require(installed==rel['manifest'],'同版本的文件清单不一致，请联系维护人员')
    else:
        s8_require(target>s8_version(current),'已阻止安装旧版本')
        s8_require(rel['previous']==current and rel['base']==installed,'当前版本与更新要求不符')
    return rel

"""Unprivileged, user-initiated release checks and bounded package download."""
import os, stat, time

def s8_endpoint(url,testing=False):
    from urllib.parse import urlsplit
    s8_require(isinstance(url,str) and 8<len(url)<=1000 and re.fullmatch(r'[A-Za-z0-9.:/_-]+',url),
               '请填写签名清单的完整 HTTPS 地址')
    u=urlsplit(url)
    s8_require((u.scheme=='https' or (testing and u.scheme=='http' and u.hostname=='127.0.0.1'))
        and u.hostname and not u.username and not u.password and u.port!=0
        and u.path.endswith('.json') and '..' not in u.path.split('/')
        and not u.query and not u.fragment,'请填写以 .json 结尾的 HTTPS 地址')
    return url

def s8_local_open(path,limit):
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        props=os.fstat(fd)
        s8_require(stat.S_ISREG(props.st_mode) and 0<props.st_size<=limit,'文件类型或大小不正确')
        return os.fdopen(fd,'rb')
    except Exception:
        os.close(fd)
        raise

def update_code72(create=False):
    folder=HOME/'.config/miniai-ota'
    path=folder/'preview'
    if create:
        import secrets
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        s8_require(folder.resolve()==folder and folder.stat().st_uid==os.getuid()
                   and not folder.stat().st_mode&0o022,'无法保存测试码')
        try:
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        except FileExistsError:pass
        else:
            with os.fdopen(fd,'wb') as fp:fp.write(secrets.token_hex(12).upper().encode('ascii'))
    try:
        if folder.resolve()!=folder:return ''
        with s8_local_open(path,32) as fp:
            props=os.fstat(fp.fileno())
            if props.st_uid!=os.getuid() or props.st_mode&0o077:return ''
            key=fp.read(32).strip()
        return key.decode('ascii') if re.fullmatch(b'[0-9A-F]{24}',key) else ''
    except (OSError,ValueError):return ''

"""Desktop and store share the signed public origin. Loaded in the settings process."""

def public_origin84():
    from urllib.parse import urlsplit
    p=Path('/opt/s800-desktop-v11/store-origin')
    try:
        value=p.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        # Bootstrap on 82, or rollback after a partial upgrade from 83.
        value='https://store.tsingwin.cloud:10000'
    origin=urlsplit(value)
    if not (origin.scheme=='https' and origin.hostname and origin.port
            and value==f'https://{origin.hostname}:{origin.port}'
            and re.fullmatch(r'[a-z0-9.-]+',origin.hostname)):
        raise ValueError('更新地址无效')
    return value

def update_url72():
    return public_origin84()+'/ota/s800/stable/'+S8_VERSION+'/channel.json'

def s8_segments84(source,rel,folder,check,progress):
    import concurrent.futures as cf
    import http.client as http
    import urllib.request as request
    import urllib.error as errors
    class Direct(request.HTTPRedirectHandler):
        def redirect_request(self,*_):
            raise ReleaseError('为保护更新来源，已拒绝跳转')
    s8_require(source==update_url72())
    url=source.rsplit('/',1)[0]+'/'+rel['filename']
    needed=rel['size']
    step=384*1024
    deadline=time.monotonic()+600
    prefix='.part84-'+rel['sha256']+'-'
    key=update_code72()
    def part(a):
        end=min(a+step,needed)-1
        headers={'User-Agent':'S800-Desktop/1','Accept-Encoding':'identity','Range':f'bytes={a}-{end}'}
        if key:headers['X-S800-Preview']=s8_digest(('ota5:'+key).encode('ascii'))
        for retry in range(4):
            check()
            s8_require(time.monotonic()<deadline,'下载用时过长，请重试')
            try:
                req=request.Request(url,headers=headers)
                with request.build_opener(request.ProxyHandler({}),Direct()).open(req,timeout=16) as response:
                    s8_require(response.status==206 and response.getheader('Content-Range')==f'bytes {a}-{end}/{needed}'
                        and response.getheader('Content-Encoding','identity')=='identity'
                        and response.getheader('Content-Length')==str(end-a+1),'更新分段响应异常')
                    data=response.read(end-a+2)
                    if len(data)!=end-a+1:raise OSError('下载中断')
                    return data
            except (OSError,http.HTTPException) as exc:
                if isinstance(exc,errors.HTTPError):
                    exc.close()
                    if exc.code<500 and exc.code not in (408,429):raise
                if retry>=3:raise
                time.sleep(.35*2**retry)
    def cached(a):
        try:
            with s8_local_open(folder/(prefix+str(a)),min(step,needed-a)) as f:
                if os.fstat(f.fileno()).st_uid!=os.getuid():return
                data=f.read(step+1)
                if len(data)==min(step,needed-a):return data
        except (OSError,ReleaseError):
            pass
    def clean(current):
        for p in folder.glob('.part84-*'):
            if re.fullmatch(r'\.part84-[0-9a-f]{64}-[0-9]{1,10}',p.name) and p.name.startswith(prefix)==current:
                try:p.unlink()
                except OSError:pass
    clean(False)
    h=hashlib.sha256()
    got=0
    pool=cf.ThreadPoolExecutor(max_workers=4)
    queue={}
    try:
        for a in range(0,needed,step):
            check()
            for k in range(a,min(a+4*step,needed),step):
                if k not in queue:
                    hit=cached(k)
                    queue[k]=hit if hit is not None else pool.submit(part,k)
            item=queue.pop(a)
            if isinstance(item,bytes):data=item
            else:
                data=item.result()
                check()
                s8_store(folder,prefix+str(a),[data])
            h.update(data)
            got+=len(data)
            yield data
            progress(got,needed)
        check()
        clean(True)
        s8_require(got==needed and h.hexdigest()==rel['sha256'],'安装包校验失败，请重新下载')
    finally:
        pool.shutdown(wait=False,cancel_futures=True)

def s8_fetch(source,leaf,limit,testing):
    if isinstance(source,Path):
        return s8_local_open(source.with_name(leaf) if leaf else source,limit)
    import urllib.request as http
    class Direct(http.HTTPRedirectHandler):
        def redirect_request(self,*_):raise ReleaseError('为保护更新来源，已拒绝跳转')
    url=s8_endpoint(source,testing)
    if leaf:url=url.rsplit('/',1)[0]+'/'+leaf
    client=http.build_opener(http.ProxyHandler({}),Direct())
    req=http.Request(url,headers={'User-Agent':'S800-Desktop/1','Accept-Encoding':'identity'})
    if source==update_url72() and not testing:
        key=update_code72()
        if key:req.add_unredirected_header('X-S800-Preview',s8_digest(('ota5:'+key).encode('ascii')))
    response=client.open(req,timeout=8)
    try:
        size=response.headers.get('Content-Length')
        s8_require(response.status==200 and response.headers.get('Content-Encoding','identity')=='identity'
            and (size is None or 0<int(size)<=limit),'更新服务器响应异常')
        return response
    except Exception:
        response.close()
        raise

def s8_get_index(source,installed,testing=False):
    with s8_fetch(source,None,S8_INDEX_LIMIT,testing) as f:idx=f.read(S8_INDEX_LIMIT+1)
    return s8_verified(idx,S8_VERSION,installed),idx

def s8_store(folder,name,parts):
    import tempfile
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    s8_require(folder.resolve()==folder and folder.stat().st_uid==os.getuid() and not folder.stat().st_mode&0o022,
               '更新缓存目录不可用')
    fd,path=tempfile.mkstemp(dir=folder,prefix='.s800-')
    try:
        with os.fdopen(fd,'wb') as file:
            for chunk in parts:file.write(chunk)
            file.flush();os.fsync(file.fileno())
        os.replace(path,folder/name)
    finally:Path(path).unlink(missing_ok=True)

def s8_prepare(source,folder,idx,installed,cancel,progress,testing=False):
    import shutil
    rel=s8_verified(idx,S8_VERSION,installed,install=True)
    needed=rel['size']
    s8_require(shutil.disk_usage(folder.parent if folder.parent.is_dir() else Path.home()).free>2*needed+350*1024*1024,
            '剩余空间不足，请至少预留 450 MB')
    def check():
        if cancel.is_set():raise ReleaseError('已取消下载')
    def parts():
        check()
        hasher=hashlib.sha256()
        got=0
        deadline=time.monotonic()+240
        with s8_fetch(source,rel['filename'],needed,testing) as f:
            while True:
                check()
                s8_require(time.monotonic()<deadline,'下载用时过长，请重试')
                chunk=f.read(min(131072,needed+1-got))
                if not chunk:break
                got+=len(chunk)
                s8_require(got<=needed,'安装包超出签名记录的长度')
                hasher.update(chunk)
                yield chunk
                progress(got,needed)
        check()
        s8_require(got==needed and hasher.hexdigest()==rel['sha256'],'安装包校验失败，请重新下载')
    online=source==update_url72() and not testing
    s8_store(folder,'bundle.tar.gz',s8_segments84(source,rel,folder,check,progress) if online else parts())
    check()
    s8_store(folder,'channel.json',[idx])
    return s8_digest(idx)

"""Manual, verified updates of the desktop on S800. No automatic network activity."""
import threading

class UpdatePage:
    def updates_page(self):
        install_base=HOME.parent if TEST else Path('/opt/s800-desktop-v11')
        staging=HOME/'.local/share/s800-ui-v11/updates'
        url=update_url72()
        cancel=threading.Event()
        lifetime=threading.Event()
        node=pack(self.detail,box(v=True,gap=11))
        def alive():return not lifetime.is_set() and self.settings is not None
        def leave(*_):
            lifetime.set()
            cancel.set()
        node.connect('destroy',leave)
        def stable_id():
            return s8_digest((install_base/'manifest.json').read_bytes())
        def status(text,failed=False):
            if alive():
                note.set_text(text)
                mark(note,'updateerror',failed)
        head=pack(node,box('hubhead','updatehead',gap=15))
        from urllib.error import HTTPError
        pack(head,icon(S8_UPDATES,43))
        names=pack(head,box(v=True,gap=4),True)
        pack(names,label('TsingWin MINIAI  '+S8_VERSION,'hubtitle'))
        note=pack(names,label('尚未检查更新','optionname'))
        note.set_max_width_chars(28);note.set_line_wrap(True)
        check=end(head,btn('检查更新',lambda:start(url),'primary'))
        check.set_valign(A.CENTER)
        stamp=staging/('checked-'+S8_VERSION)
        def check_time(when):
            return '上次检查  '+time.strftime('%Y-%m-%d  %H:%M',time.localtime(when))
        try:
            with s8_local_open(stamp,12) as file:when=int(file.read(12))
            if 0<when<=time.time():note.set_text(check_time(when))
        except (ValueError,OSError,OverflowError):pass
        result=pack(node,box(v=True,gap=9))
        def section(name):
            exp=pack(node,style(Gtk.Expander(label=name),'hubstorage'))
            content=box(v=True,gap=6)
            content.set_margin_top(10)
            exp.add(content)
            return content
        history=section('更新历史记录')
        states={'verifying':'正在复核安装包','installing':'正在安装，请保持供电',
                'rejected':'校验失败，已保留原版本','restored':'已回退至原版本',
                'attention':'需要检查','installed':'安装成功'}
        def record(file):
            try:return s8_parse((install_base.parent/file).read_bytes())
            except (ValueError,OSError,TypeError):return None
        report=record('s800-upgrade-state.json')
        entries=record('s800-desktop-history.json')
        items=entries[-30:] if isinstance(entries,list) else []
        if report is not None and report not in items:items.append(report)
        for item in reversed(items):
            try:
                state=states[item['state']]
                day=time.strftime('%Y-%m-%d  %H:%M',time.localtime(item['time']))
                text=day+'    '+item['version']+'    '+state
            except (ValueError,KeyError,OSError,TypeError,OverflowError):continue
            pack(history,label(text,'muted'))
            if item==report and item['state']!='installed':
                pack(names,label(state,'updateerror'))
        if not history.get_children():pack(history,label('暂无更新记录','muted'))
        extra=section('高级选项')
        local=btn('选择清单',lambda:choose(),'secondary')
        self.hub_line(extra,'folder-download','离线更新',None,local)
        self.updates63()
        def busy(on):

            for ctrl in (local,check):ctrl.set_sensitive(not on)
        def erase():
            clear(result)
        def choose():
            if self.present_modal():return
            dlg=Gtk.FileChooserDialog(title='选择 MINIAI 签名清单',transient_for=self.settings,
                action=Gtk.FileChooserAction.OPEN,modal=True,destroy_with_parent=True)
            dlg.add_button('取消',Gtk.ResponseType.CANCEL);dlg.add_button('选择',Gtk.ResponseType.OK)
            dlg.set_local_only(True);dlg.set_select_multiple(False)
            rule=Gtk.FileFilter();rule.set_name('MINIAI 更新清单  ·  JSON');rule.add_pattern('*.json')
            dlg.add_filter(rule)
            def reply(d,r):
                path=d.get_filename() if r==Gtk.ResponseType.OK else None
                d.destroy()
                if path and alive():start(Path(path))
            dlg.connect('response',reply);dlg.show()
        def background(func,done):
            def attempt():
                try:return True,func()
                except ReleaseError as exc:return False,str(exc)
                except HTTPError as exc:
                    return False,'当前版本暂无匹配的更新清单' if exc.code==404 else '更新服务暂不可用，请稍后重试'
                except FileNotFoundError:return False,'缺少签名清单、安装包或本机版本信息'
                except Exception:return False,'无法读取更新，请检查文件、网络或证书'
            def received(value):
                if not alive():return
                busy(False)
                if cancel.is_set():erase();status('已取消');return
                ok,reply=value
                if ok:done(reply)
                else:erase();status(reply,True)
            self.async_io(attempt,received)
        def start(source):
            erase()
            if not isinstance(source,Path):
                try:s8_endpoint(source,TEST)
                except ValueError:
                    status('更新来源不可用，请稍后再试',True);return
            cancel.clear()
            status('正在检查更新…');busy(True)
            def ready(pair):
                rel,idx=pair
                current=rel['version']==S8_VERSION
                if not isinstance(source,Path):
                    now=int(time.time())
                    try:s8_store(staging,stamp.name,[str(now).encode('ascii')])
                    except (OSError,ReleaseError):pass
                if idx is None:
                    status('暂无可用更新')
                    return
                if current:
                    status('与当前版本一致' if isinstance(source,Path) else '已是最新版本')
                    return
                status('有可用更新')
                panel=pack(result,box('hubstorage',v=True,gap=8))
                pack(panel,label('版本 '+rel['version']+'   ·   %.1f MB'%(rel['size']/1048576),'strong'))
                tools=pack(panel,box(gap=10))
                runbtn=end(tools,btn('校验安装包' if isinstance(source,Path) else '下载并校验',
                    lambda:download(source,idx,tools,rel['version']),'primary'))
                runbtn.set_sensitive(not TEST or not getattr(self,'_disable_test_stage',False))
                panel.show_all()
            def index():return s8_get_index(source,stable_id(),TEST)
            background(index,ready)
        def download(source,idx,tools,version):
            cancel.clear()
            busy(True);clear(tools)
            status('正在校验安装包…' if isinstance(source,Path) else '正在下载…')
            meter=pack(tools,Gtk.ProgressBar(),True);meter.set_valign(A.CENTER)
            num=pack(tools,label('0%','muted'))
            end(tools,btn('取消',cancel.set,'secondary'))
            tools.show_all()
            def increment(read,n):
                def show():
                    if alive() and not cancel.is_set() and meter.get_parent():
                        meter.set_fraction(read/n);num.set_text(str(int(100*read/n))+'%')
                    return False
                GLib.idle_add(show)
            def downloaded(digest):
                clear(tools);status('已就绪')
                end(tools,btn('安装并重新登录',lambda:self.hub_confirm('安装 '+version+'？',
                   '安装将关闭应用并重新登录，请先保存工作。',
                   lambda:self.update_countdown(digest,version,alive,status,busy),'开始安装'),'primary'))
                tools.show_all()
            background(lambda:s8_prepare(source,staging,idx,stable_id(),cancel,increment,TEST),downloaded)
    def update_countdown(self,digest,version,alive,status,busy):
        if not alive():return
        busy(True)
        status('正在准备安装…')
        def prepared(reply):
            if not re.fullmatch('WAIT [0-9a-f]{48}',reply):
                if alive():busy(False);status('更新服务忙，请稍后重试',True)
                return
            token=reply.split(' ')[1]
            if not alive():power_async('CANCEL '+token);return
            start=time.monotonic()
            dlg=Gtk.Dialog(title='安装系统更新',transient_for=self.settings,modal=True,destroy_with_parent=True)
            dlg.set_decorated(False)
            wrap=pack(dlg.get_content_area(),box('hubdialog',v=True,gap=13))
            pack(wrap,label('即将安装桌面 '+version,'hubtitle'))
            msg=pack(wrap,label('5 秒后将关闭应用并重新登录','muted'))
            row=pack(wrap,box(gap=10));meter=pack(row,Gtk.ProgressBar(),True);meter.set_valign(A.CENTER)
            cancel=end(row,btn('取消安装',dlg.destroy,'secondary'))
            active=[True]
            def cancel_it(*_):
                if active[0]:
                    active[0]=False
                    power_async('CANCEL '+token)
                    if alive():status('已取消安装');busy(False)
            dlg.connect('destroy',cancel_it)
            dlg.connect('response',lambda d,*_:d.destroy());dlg.show_all();cancel.grab_focus()
            def result(reply):
                if alive():
                    if reply=='ACCEPTED':
                        status('更新已提交，请保持供电')
                        def watch():
                            if not alive():return False
                            path=(HOME.parent.parent if TEST else Path('/opt'))/'s800-upgrade-state.json'
                            try:state=s8_parse(path.read_bytes())
                            except Exception:state={}
                            if state.get('time',0)>=submitted and state.get('state') in ('rejected','restored','attention'):
                                status('安装未完成，请检查更新或联系维护人员',True);busy(False);return False
                            if time.time()-submitted>100:
                                status('请重新打开系统更新查看结果');busy(False);return False
                            return True
                        GLib.timeout_add(1200,watch)
                    else:status('本次安装未执行，请重试',True);busy(False)
            submitted=int(time.time())
            def tick():
                if not active[0]:return False
                left=5.08-(time.monotonic()-start)
                if left<=0:
                    active[0]=False;dlg.destroy()
                    if alive():power_async('COMMIT '+token,result)
                    else:power_async('CANCEL '+token)
                    return False
                meter.set_fraction(1-left/5.08)
                msg.set_text(str(min(5,int(left)+1))+' 秒后将关闭应用并重新登录')
                return True
            GLib.timeout_add(110,tick)
        power_async('BEGIN update.'+digest,prepared)

"""Native task groups. GTK owns all input and accessible names. Labwc composites
a bounded per-view snapshot; ambiguous or protected views get the app mark."""
def card_token(s):
    h=14695981039346656037
    for x in (s or '').encode('utf-8'):
        h=((h^x)*1099511628211)&0xffffffffffffffff
    return '%016x'%h


class TaskCards:
    def clear_cards(self, *_):
        self.card_timer_stop()
        pane=getattr(self,'_hover_cards',None)
        self._hover_cards=None
        if pane:pane.destroy()
        self._hover_key=None

    def card_timer_stop(self):
        if getattr(self,'_card_timer',0):
            GLib.source_remove(self._card_timer)
            self._card_timer=0

    def card_later(self,delay,fn,*args):
        self.card_timer_stop()
        def send():
            self._card_timer=0
            fn(*args)
            return False
        self._card_timer=GLib.timeout_add(delay,send)

    def hover_card_enter(self,b,event,key):
        if event.detail==Gdk.NotifyType.INFERIOR or self.overlay or self.drag_pin:return False
        if not self.cfg['taskPreview'] or event.state&Gdk.ModifierType.BUTTON1_MASK:return False
        if not self.groups.get(key):
            self.clear_cards()
            return False
        self.card_timer_stop()
        if getattr(self,'_hover_key',None)==key:return False
        delay=75 if getattr(self,'_hover_cards',None) else 285
        self.card_later(delay,self.open_cards,key,True,0)
        return False

    def hover_card_leave(self,b,event):
        if event.detail==Gdk.NotifyType.INFERIOR:return False
        self.card_timer_stop()
        if getattr(self,'_hover_cards',None):
            self.card_later(245,self.clear_cards)
        return False

    def watch_card(self,b,key):
        b.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK|Gdk.EventMask.LEAVE_NOTIFY_MASK)
        b.connect('enter-notify-event',self.hover_card_enter,key)
        b.connect('leave-notify-event',self.hover_card_leave)
        b.connect('destroy',lambda *_:self.clear_cards())

    def card_keys(self,pane,e):
        k=e.keyval
        if k==Gdk.KEY_Escape:
            self.hide()
            return True
        if k in (Gdk.KEY_Page_Down,Gdk.KEY_Page_Up) and pane._pages>1:
            self.open_cards(pane._group,False,pane._page+(1 if k==Gdk.KEY_Page_Down else -1))
            return True
        keys={Gdk.KEY_Right:1,Gdk.KEY_Left:-1,Gdk.KEY_Down:pane._cols,Gdk.KEY_Up:-pane._cols}
        if k not in keys:return False
        ix=next((i for i,a in enumerate(pane._buttons) if a.has_focus()),0)
        pane._buttons[(ix+keys[k])%len(pane._buttons)].grab_focus()
        return True

    def open_cards(self,key,hover=False,page=0):
        if hover and (self.overlay or self.drag_pin or not self.cfg['taskPreview']):
            self.clear_cards()
            return
        if not hover:self.hide()
        else:self.clear_cards()
        wins=self.groups.get(key,[]) if key else [v for v in self.screen.get_windows() if not v.is_skip_tasklist()]
        if not wins:return
        button=self.tasks.get(key,(None,))[0] if key else None
        anchored=bool(button)
        if hover and (not button or not button.get_mapped()):return
        sw,sh=self.monitor_size()
        cw=min(254 if anchored else 304,sw-52)
        ch=min(183 if anchored else 214,sh-self.cfg['bar']-114)
        pad=17
        gap=6
        cols=max(1,min(4,(sw-2*pad-22+gap)//(cw+gap)))
        rows=1 if anchored else max(1,min(3,(sh-self.cfg['bar']-116)//(ch+gap)))
        per=rows*cols
        pages=(len(wins)+per-1)//per
        page%=pages
        vis=wins[per*page:per*(page+1)]
        cols=min(len(vis),cols)
        rows=(len(vis)+cols-1)//cols
        title=not anchored or pages>1
        top=pad+(38 if title else 0)
        ww=cols*(cw+gap)-gap+pad*2
        hh=rows*(ch+gap)-gap+top+pad
        w=layer('view-gallery',LS.Layer.OVERLAY,(EDGE.LEFT,EDGE.BOTTOM) if anchored else (),0,not hover)
        LS.set_monitor(w,Gdk.Display.get_default().get_monitor_at_window(self.bar.get_window()))
        if anchored:
            xy=button.translate_coordinates(self.bar,0,0) or (0,0)
            left=xy[0]+(button.get_allocated_width()-ww)//2
            LS.set_margin(w,EDGE.LEFT,max(0,min(sw-ww,left)))
        w._page,w._pages,w._group,w._cols=page,pages,key,cols
        w._buttons=[]
        plane=Gtk.Fixed()
        plane.set_size_request(ww,hh)
        w.add(plane)
        frame=box('gallery-bg')
        plane.put(frame,8,8)
        frame.set_size_request(ww-16,hh-16)
        if title:
            head=box(gap=7)
            name='任务视图' if not key else self.apps.get(key,('窗口',))[0]
            pack(head,label(name,'gallery-title',limit=8))
            pack(head,label(str(len(wins))+' 个窗口','muted'),True)
            if pages>1:
                for cap,step in [('‹',-1),('›',1)]:
                    if step>0:pack(head,label('%d / %d'%(page+1,pages),'muted'))
                    pack(head,btn(cap,lambda delta=step:self.open_cards(key,False,page+delta),'gallery-navigate'))
            head.set_size_request(ww-2*pad-16,30)
            plane.put(head,pad+8,pad)
        tokens=[]
        for i,v in enumerate(vis):
            x=pad+(i%cols)*(cw+gap)
            y=top+i//cols*(ch+gap)
            a=box(v=True)
            header=pack(a,box(gap=8))
            im=artwork82(v,wfkey(v),self.apps.get(wfkey(v),('',None))[1] or v.get_icon(20,1) or 'grid',20)
            pack(header,icon(im,19))
            l=label(task_title(v),'gallery-label',limit=1)
            l.set_single_line_mode(True)
            l.set_max_width_chars(1)
            l.set_size_request(cw-85,29)
            pack(header,l,True)
            header.set_margin_start(9)
            header.set_margin_top(1)
            header.set_margin_end(34)
            mini=pack(a,box('gallery-mat'),True)
            mini.set_margin_start(9);mini.set_margin_end(9)
            mini.set_margin_top(5);mini.set_margin_bottom(9)
            pack(mini,icon(im,36) if not isinstance(im,GdkPixbuf.Pixbuf) else icon(im,19),True)
            b=btn(a,lambda win=v:self.focus(win),'gallery-select')
            b.get_accessible().set_name(task_title(v))
            mark(b,'current',v.is_active())
            b.set_size_request(cw,ch)
            plane.put(b,x,y)
            w._buttons.append(b)
            close=btn(icon('close',13),lambda win=v:self.close_win(win),'gallery-close')
            close.get_accessible().set_name('关闭 '+task_title(v))
            close.set_size_request(28,25)
            plane.put(close,x+cw-32,y+4)
            app=next(iter(v.get_class_ids() or []),'')
            tokens.append('%s.%s.%d.%d.%d.%d/'%(card_token(v.get_name()),card_token(app),x+11,y+37,cw-22,ch-48))
        LS.set_namespace(w,'m6-s8cards-v1/'+''.join(tokens))
        if hover:
            w.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK|Gdk.EventMask.LEAVE_NOTIFY_MASK)
            w.connect('enter-notify-event',lambda *_:self.card_timer_stop() or False)
            w.connect('leave-notify-event',self.hover_card_leave)
            self._hover_cards=w
            self._hover_key=key
            w.show_all()
        else:
            w.connect('key-press-event',self.card_keys)
            self.overlay=w
            self.opened='windows' if not key else 'group:'+key
            self.reveal(w,self.opened,w._buttons[0])

"""Power actions for the physical panel and a separately rooted QA desktop."""
import math
import socket
import threading

POWER_DETAILS = {
    'logout':   ('注销', 'user', '关闭桌面应用，保留网络连接',
                 '将结束本次会话并返回欢迎页。路由和网络继续运行。'),
    'poweroff': ('关机', 'power', '关闭 MINIAI-S900 和路由服务',
                 '通过 MINIAI-S900 上网的设备将断网，需手动开机恢复。'),
    'reboot':   ('重新启动', 'refresh', '重启 MINIAI-S900，网络会暂时中断',
                 '通过 MINIAI-S900 上网的设备将暂时断网。'),
}
POWER_SOCKET = (RUN/'s800-power-test.sock' if TEST else
                Path('/opt/s800-desktop-v11/power.sock'))
POWER_DELAY = 5


def power_exchange(request):
    """One bounded packet. No fallback to the real broker on the test display."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as conn:
            conn.settimeout(0.8)
            conn.connect(str(POWER_SOCKET))
            if not TEST:
                import struct
                if struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,12))[1] != 0:
                    return 'DENIED'
            conn.sendall(request.encode('ascii'))
            if request.startswith('COMMIT '):
                conn.settimeout(17)
            return conn.recv(160).decode('ascii') or 'OFFLINE'
    except (UnicodeError, OSError):
        return 'OFFLINE'


def power_async(request, callback=None):
    def send():
        result = power_exchange(request)
        if callback:
            GLib.idle_add(deliver, result)
    def deliver(result):
        callback(result)
        return GLib.SOURCE_REMOVE
    threading.Thread(target=send, daemon=True, name='s800-power').start()


class PowerPanel:
    _power_pending = None

    def power_probe(self, startup=False, retries=22):
        def ready(response):
            # Let the new session greet the user while the HDMI guard checks the driver.
            online=response.startswith('READY ')
            if startup and online:
                power_async('HELLO',self.welcome)
            if (not online or not set(POWER_DETAILS).issubset(response.split()[1:])) and retries:
                later(800,self.power_probe,startup and not online,retries-1)
                return
            try:
                update_file(RUN/'m6-power.ready', f'{os.getpid()} {response}'+'\n')
            except OSError:
                pass
        power_async('STATUS',ready)

    def welcome(self, result):
        if result=='WELCOME' and not getattr(self,'dispatching',False):
            self.standby(welcome=True)

    def power(self):
        body = box('powerlist',v=True,gap=2)
        body.set_size_request(284,-1)
        choices = []
        rest = box(gap=14)
        pack(rest,icon('clock',22))
        rest_info = pack(rest,box(v=True,gap=2),True)
        pack(rest_info,label('锁屏','powertitle'))
        pack(rest_info,label('输入密码解锁' if profile63()['password'] else '按任意键返回','powerhint'))
        pack(rest,label('Win + L','powerhint'))
        choices.append(pack(body,btn(rest,self.standby,'poweritem')))
        sleep=box(gap=14)
        pack(sleep,icon('monitor',22))
        info=pack(sleep,box(v=True,gap=2),True)
        pack(info,label('关闭显示器','powertitle'))
        pack(info,label('按任意键唤醒，后台继续运行','powerhint'))
        choices.append(pack(body,btn(sleep,self.sleep80,'poweritem')))
        pack(body,Gtk.Separator())
        for verb,(title,symbol,hint,_) in POWER_DETAILS.items():
            if verb=='poweroff':
                pack(body,Gtk.Separator())
            line = box(gap=14)
            pack(line,icon(symbol,22))
            info = pack(line,box(v=True,gap=2),True)
            pack(info,label(title,'powertitle'))
            pack(info,label(hint,'powerhint'))
            b = pack(body,btn(line,lambda v=verb:self.power_confirm(v),'poweritem'))
            b.get_accessible().set_name(title+'，'+hint)
            choices.append(b)
        body.show_all()
        self.pop('power',body,'anchor' if self.cfg['position']!='center' else 'center',
                 choices[0],self.go)
        def navigate(_,e):
            index = next((i for i,b in enumerate(choices) if b.has_focus()),0)
            if e.keyval in (Gdk.KEY_Return,Gdk.KEY_KP_Enter,Gdk.KEY_space):
                choices[index].clicked()
                return True
            if e.keyval not in (Gdk.KEY_Up, Gdk.KEY_Down):
                return False
            index += 1 if e.keyval==Gdk.KEY_Down else -1
            choices[index%len(choices)].grab_focus()
            return True
        self.overlay.connect('key-press-event',navigate)

    def cancel_power(self):
        nonce,self._power_pending = self._power_pending,None
        if nonce:
            power_async('CANCEL '+nonce)

    def power_confirm(self, verb):
        title,symbol,_,impact = POWER_DETAILS[verb]
        self.hide()
        self.opened = 'powerconfirm'
        stamp = self.popup_stamp
        w = self.overlay = layer('power',LS.Layer.OVERLAY,
                                 (EDGE.TOP,EDGE.BOTTOM,EDGE.LEFT,EDGE.RIGHT),-1,True)
        stage = Gtk.Overlay()
        w.add(stage)
        scrim = style(Gtk.EventBox(),'powerscrim')
        stage.add(scrim)
        card = box('powerdialog',v=True)
        card.set_halign(A.CENTER)
        card.set_valign(A.CENTER)
        wide = min(424, self.monitor_size()[0]-42)
        card.set_size_request(wide,-1)
        stage.add_overlay(card)
        content = pack(card,box('powerbody',v=True,gap=12))
        heading = pack(content,box(gap=12))
        pack(heading,icon(symbol,26))
        question = '要注销当前账户吗？' if verb=='logout' else '要'+title+' MINIAI-S900 吗？'
        action = '注销' if verb=='logout' else title
        lead = pack(heading,label(question,'powerquestion'),True)
        def paragraph(text,css):
            lbl = pack(content,label(text,css))
            lbl.set_line_wrap(True)
            lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            lbl.set_max_width_chars(1)
            lbl.set_size_request(max(120,wide-54),-1)
            return lbl
        message = paragraph(impact,'powerimpact')
        info = paragraph('所有应用都将关闭，请先保存。确认后有 5 秒可取消。','powerwarn')
        progress = pack(content,style(Gtk.ProgressBar(),'powerprogress'))
        progress.set_no_show_all(True)
        footer = pack(card,box('powerfoot',gap=10))
        footer.set_homogeneous(True)
        confirm = pack(footer,btn('确认'+action,None,'poweraccept'),True)
        cancel = pack(footer,btn('取消',self.hide,'powercancel'),True)
        confirm.set_sensitive(False)
        state = ['checking']
        cover = [None]
        def active():
            return self.popup_stamp==stamp and self.overlay is w
        def outside(*_):
            if active() and state[0] != 'dispatch':
                self.hide()
            return True
        scrim.connect('button-press-event',outside)
        def keystroke(_,e):
            if e.keyval==Gdk.KEY_Escape:
                return outside()
            if e.keyval in (Gdk.KEY_Return,Gdk.KEY_KP_Enter,Gdk.KEY_space):
                if state[0]=='ready' and confirm.has_focus():
                    confirm.clicked()
                elif state[0]!='dispatch':
                    self.hide()
                return True
            if e.keyval in (Gdk.KEY_Left,Gdk.KEY_Right) and state[0]=='ready':
                (cancel if confirm.has_focus() else confirm).grab_focus()
                return True
            return False
        w.connect('key-press-event',keystroke)
        def failed(reason):
            if not active():
                return
            self.dispatching=False
            if cover[0] is not None:
                cover[0].destroy()
                cover[0]=None
            card.show()
            self.cancel_power()
            state[0]='failed'
            lead.set_text('无法'+action)
            message.set_text(reason)
            info.set_text('请稍后再试，或联系设备管理员。')
            progress.hide()
            confirm.hide()
            footer.show()
            cancel.get_child().set_text('关闭')
            cancel.set_sensitive(True)
            cancel.grab_focus()
        def response(result):
            if not active():
                self.dispatching=False
                return
            if result=='ACCEPTED':
                info.set_text('请稍候。')
                later(18000,lambda:failed('系统尚未完成操作，请检查设备状态。') if active() else None)
            else:
                failed('未收到系统确认，请检查设备状态。')
        def armed(answer):
            ok = re.fullmatch(r'WAIT ([0-9a-f]{48})',answer)
            if not active():
                if ok:
                    power_async('CANCEL '+ok.group(1))
                return
            if not ok:
                failed('电源服务正忙或暂不可用。')
                return
            state[0]='counting'
            self._power_pending = ok.group(1)
            deadline = time.monotonic()+POWER_DELAY
            confirm.hide()
            progress.show()
            cancel.grab_focus()
            info.set_text('按 Esc 或点击“取消”即可停止。')
            def tick():
                if not active() or self._power_pending!=ok.group(1):
                    return GLib.SOURCE_REMOVE
                left = deadline-time.monotonic()
                if left>0:
                    lead.set_text(f'{math.ceil(left)} 秒后'+action)
                    progress.set_fraction(left/POWER_DELAY)
                    return GLib.SOURCE_CONTINUE
                if left < -1:
                    failed('操作已超时，为避免误触已取消。')
                    return GLib.SOURCE_REMOVE
                state[0]='dispatch'
                nonce,self._power_pending=self._power_pending,None
                cancel.set_sensitive(False)
                progress.hide()
                footer.hide()
                lead.set_text('正在'+action+'…')
                info.set_text('请稍候，不要断开电源。' if verb!='logout' else '正在结束当前会话。')
                # Give the progress surface time for its first frame. The
                # broker still enforces the confirmation deadline itself.
                self.dispatching=True
                try:
                    cover[0]=self.brand_surface(verb)
                    stage.add_overlay(cover[0])
                    cover[0].show_all()
                    card.hide()
                except Exception:
                    logging.exception('Unable to draw power progress surface')
                    if cover[0] is not None:
                        cover[0].destroy()
                        cover[0]=None
                    card.show()
                def dispatch():
                    if active() and state[0]=='dispatch':
                        power_async('COMMIT '+nonce,response)
                    else:
                        self.dispatching=False
                        power_async('CANCEL '+nonce)
                later(105,dispatch)
                return GLib.SOURCE_REMOVE
            tick()
            GLib.timeout_add(60,tick)
        def begin(*_):
            if active() and state[0]=='ready':
                state[0]='arming'
                confirm.set_sensitive(False)
                cancel.grab_focus()
                power_async('BEGIN '+verb,armed)
        confirm.connect('clicked',begin)
        def checked(result, retry=0):
            if not active():
                return
            if result.startswith('READY ') and verb in result.split()[1:]:
                state[0]='ready'
                confirm.set_sensitive(True)
                info.set_text('所有应用都将关闭，请先保存。确认后有 5 秒可取消。')
            elif result=='READY ' and retry<16:
                info.set_text('桌面刚刚启动，电源选项准备好后即可确认。')
                def retry_check():
                    if active() and state[0]=='checking':
                        power_async('STATUS',lambda value:checked(value,retry+1))
                later(750,retry_check)
            else:
                failed('电源服务尚未就绪，当前操作已取消。')
        w.show_all()
        cancel.grab_focus()
        power_async('STATUS',checked)

S800_CSS = '/* A single soft shadow keeps a large menu cheaper to redraw on ARM. */\n.card { box-shadow:0 3px 8px rgba(16,39,64,.21); }\n.bar .viewbtn { min-width:40px; margin:1px 0; }\n/* Press and selection feedback should appear in the first available frame.\n   Retain the user\'s normal hover transition on release. */\n.m6button:active, .bar .m6button.active, .bar .m6button.opening,\n.control .nav.selected, .tile:active, .searchtab.selected { transition:none; }\n.bar .m6button:active {\n    background-color:#c7ddf5;\n    box-shadow: inset 0 1px 2px rgba(20,50,90,.13);\n    transition:none;\n}\n.bar .task.opening {background:alpha(@ACCENT@,.11);box-shadow:inset 0 0 0 1px alpha(@ACCENT@,.15);}\n.bar .task .flag.starting {min-width:14px;background:alpha(@ACCENT@,.8);}\n.bar .task .flag.waiting,.bar .task .flag.waiting.on {\n  min-width:17px;background:#cb750c;box-shadow:0 0 0 1px alpha(#fff,.35);\n}\n.bar .m6button:active image,.tile:active image {opacity:.79;transition:none;}\n.tile:active, .optionbtn:active, .nav:active, .pcentry:active { background-color:#e0ebf8; }\n.bar .moving, .tile.moving { opacity:.55; background-color:alpha(@ACCENT@,.2); }\n.bar .drophere, .tile.drophere { background:alpha(@ACCENT@,.12); box-shadow:inset 3px 0 @ACCENT@; }\n.bar .dropright, .tile.dropright { background:alpha(@ACCENT@,.12); box-shadow:inset -3px 0 @ACCENT@; }\n.taskmenu { padding:5px; }\n.taskmenu .listbtn { padding:5px 10px; min-height:27px; }\n.taskmenu separator { background:#dbe1e8; min-height:1px; margin:4px 2px; }\n.taskmenu .m6label {font-size:10.5pt;}\n.pagebtn {min-height:29px;min-width:25px;}\n.contextcard {background:#f8fafc; border:1px solid #d0d7e0; color:#1b2431; border-radius:9px; padding:5px; box-shadow:0 3px 9px alpha(#172f49,.18);}\n.contextcard .listbtn {border:none;padding:0 13px;min-height:38px;border-radius:5px;color:#1b2431;}\n.contextcard .listbtn:hover {background:alpha(@ACCENT@,.09);}\n.contextcard separator {min-height:1px;background:#dce1ea;margin:4px 0;}\n.searchtab {min-height:31px;padding:0 13px;background:#fff;border:1px solid #dae2ec;border-radius:18px;}\n.searchtab.selected {background:@ACCENT@;border-color:@ACCENT@;}\n.searchtab.selected label {color:white;}\n.results row {padding:9px 13px;}\n.results row .muted {font-size:9.5pt;}\n.sidebar {padding:16px 12px;}\n.account {padding:5px 9px 7px;}\n.account .strong {font-size:12pt;}\n.findsetting {margin:7px 2px 12px;border-radius:6px;box-shadow:none;background:#fff;color:#192532;border:1px solid #d5deea;border-bottom:1px solid #929faf;padding:0 9px;min-height:34px;}\n.findsetting:focus {border-bottom:2px solid @ACCENT@;}\n.findsetting image {color:#42546a;}\n.control scrolledwindow, .control viewport {border:0;box-shadow:none;}\n.control .nav {min-height:40px;}\n.control .nav.selected {background:alpha(@ACCENT@,.085);box-shadow:inset 3px 0 @ACCENT@;}\n.nav:focus {outline:0;}\n.titleband {padding:19px 25px 12px 21px;}\n.backbutton {min-height:34px;min-width:34px;}\n.backbutton:disabled {opacity:.34;}\n.detail {padding:2px 29px 25px 25px;}\n.page-title {margin:0;}\n.device-name {font-size:13pt;font-weight:600;}\n.machine {padding:7px 5px 12px;}\n.optionbtn.chosen {background:#e9f2fc;box-shadow:inset 3px 0 @ACCENT@;}\n.facts {padding:2px 17px;background:white;border-radius:8px;border:1px solid #dfe5ed;}\n.fact {padding:9px 0;min-height:22px;}\n.facts separator {background:#e8edf3;min-height:1px;}\n.statusok {color:#096447;background:#def3e9;border-radius:14px;padding:5px 12px;font-size:9.5pt;}\n.control .hint {font-size:10pt; margin:2px 4px 7px;color:#556578;}\n.control .secondary {min-height:23px;}\n.control .option {min-height:33px; padding:11px 16px;}\n.control combobox button.combo {background:white;box-shadow:0 1px 1px alpha(#233f52,.06);border-radius:6px;border:1px solid #d4dee8;padding:3px 10px;}\n.control combobox button.combo:hover {background:#f8fafc;}\n.sounditems {padding:0 12px;}\n.soundrow {padding:9px 14px;}\n.sounddevice.selected {background:alpha(@ACCENT@,.1);box-shadow:inset 3px 0 @ACCENT@;}\n.soundhead {padding:14px 15px 2px;}\n.quickkey.connected {background:alpha(@ACCENT@,.19);border-color:alpha(@ACCENT@,.53);}\n.notifyhead {padding:13px 16px 5px 11px;}\n.notifyhead .secondary {min-height:21px;padding:3px 9px;}\n.notifyhead .secondary.on {background:#e6edff;color:#18548c;}\n.quickcompact .quickinner {padding:10px 15px;}\n.quickcompact .quickfoot {padding:6px 10px;}\n.quickkey:active {box-shadow:inset 0 0 0 1px @ACCENT@;transition:none;}\n.quickkey.connected {color:#155298;}\n.notificationlist {padding:1px 12px 8px;}\n.notifyrow {padding:8px 15px 11px;background:white;border:1px solid #dde6f1;border-radius:9px;}\n.noticex {min-height:22px;min-width:23px;}\n.newnote {color:@ACCENT@;font-size:9pt;}\n.noevents {padding:10px 4px;}\n.newcal {padding:10px 18px 17px;}\n.newcal .strong {margin-left:9px;}\n.newcal .caldate {border-radius:21px;}\n.newcal .caldate.dim label {color:#8491a3;}\n.newcal .caldate.today {background:@ACCENT@;}\n.newcal .caldate.today label {color:white;}\n.newcal .caldate.selectedday {box-shadow:inset 0 0 0 1.5px @ACCENT@;}\n.bar .trayopen {min-width:28px;margin:1px 0;}\n.traygrid {padding:9px;}\n.trayitem {min-width:40px;min-height:40px;}\n.trayopen.attention,.trayitem.attention {background:alpha(#eb9800,.27);}\n.traytitle {padding:1px 7px;}\n.traymenu {padding:6px;}\n.bar .wbtray { min-width:34px; min-height:30px; margin:3px 0; padding:0; border-radius:6px; }\n.bar .wbtray:hover {background:alpha(white,.74);}\n.bar .wbtray.attention {background:alpha(#eb9800,.3);}\n.pc, .pc viewport { background:#f7f9fc; color:#202c3b; }\n.pchead { background:#f2f6fb; border-bottom:1px solid #e0e6ee; padding:11px 21px; }\n.pcbody { padding:17px 26px 21px; }\n.pcentry { background:white; border-radius:8px; border:1px solid #dfe6ee; padding:13px 17px; }\n.pcentry:hover, .pcentry:focus { background:#eaf3fc; border-color:#c9dcf2; }\n.pcentry:focus, .pcmore:focus { outline:2px solid @ACCENT@; outline-offset:-2px; }\n.pclabel { margin-top:6px; }\n.pcmore { border-radius:6px; padding:5px 10px; }\n.pcmore:hover { background:#e5edf6; }\n.pcentry progressbar trough, .pcentry progressbar progress { min-height:8px; border:0; border-radius:5px; background:#e4ebf3; }\n.pcentry progressbar progress { background:@ACCENT@; }\n.pcentry progressbar.lowspace progress { background:#ce3740; }\n.pcfoot { padding:8px 16px; border-top:1px solid #e0e6ee; background:#f3f7fc; }\n/* Wallpaper grid. Keep local previews in the GTK render cache. */\n.wallhead .prefhead {margin:3px 0;}\n.wallhead .muted {color:#647185; font-size:10pt;}\n.control .bgpick {\n    padding:5px;\n    background:#ffffff;\n    border:1px solid #dce3eb;\n    border-radius:12px;\n    box-shadow:0 1px 2px rgba(28,41,72,.04);\n}\n.control .bgpick:hover {border-color:#bccde2; background:#f8fbff;}\n.control .bgpick:active {background:alpha(@ACCENT@,.12);transition:none;}\n.control .bgpick.selected {border-color:@ACCENT@; background:#ffffff; box-shadow:inset 0 0 0 1px @ACCENT@; transition:none;}\n.control .bgpick:focus {outline:1px solid @ACCENT@;outline-offset:1px;}\n.control .wallthumb {\n    background-color:#e1e9f4;\n    background-size:cover;\n    background-position:center;\n    background-repeat:no-repeat;\n    border-radius:7px;\n    box-shadow:inset 0 0 0 1px rgba(13,25,40,.055);\n}\n.wallrow {padding:0 6px 1px;}\n.walltitle {color:#283549;font-size:10pt;}\n.bgpick.selected .walltitle {color:@ACCENT@;font-weight:600;}\n.control .walltick {min-width:18px;min-height:18px;border-radius:12px;color:white;background:@ACCENT@;font-weight:700;font-size:9pt;}\n.editor-wait { background-color:rgba(250,252,255,.97);color:#1b3656;\n  border:1px solid rgba(58,89,126,.20);border-radius:18px;padding:7px 15px;\n  box-shadow:0 3px 10px rgba(14,38,72,.13);margin:9px 13px 12px; }\n.editor-wait spinner { color:@ACCENT@; }\n.editor-wait .editor-label { color:#24364c;font-size:10pt;font-weight:500; }\n\n.powerlist {padding:7px;}\n.powerlist .poweritem {padding:9px 13px;min-height:40px;border-radius:8px;}\n.powerlist .poweritem:hover,.powerlist .poweritem:focus {background:alpha(@ACCENT@,.08);}\n.powerlist .poweritem:focus {outline:0;}\n.powerlist separator {background:rgba(29,56,93,.11);margin:2px 10px;}\n.powertitle {font-weight:500;font-size:11pt;color:#192633;}\n.powerhint {color:#546376;font-size:9.5pt;}\n.powerscrim {background:rgba(12,23,40,.36);}\n.powerdialog {background:#fbfcfe;border-radius:14px;border:1px solid alpha(#223e63,.2);\n box-shadow:0 15px 48px alpha(#0b1931,.28);}\n.powerbody {padding:25px 25px 21px;}\n.powerquestion {font-size:15pt;font-weight:600;color:#152842;}\n.powerimpact {font-size:11pt;color:#213650;}\n.powerwarn {color:#526277;font-size:10pt;}\n.powerprogress trough {min-height:5px;border-radius:4px;background:#dce6f0;border:none;}\n.powerprogress progress {min-height:5px;background:@ACCENT@;border-radius:4px;border:none;}\n.powerfoot {padding:17px 23px;background:#f1f4f8;border-top:1px solid #e1e6ed;border-radius:0 0 13px 13px;}\n.powerfoot .m6button {min-height:35px;border-radius:6px;}\n.poweraccept {background:@ACCENT@;border:1px solid rgba(0,0,0,.05);}\n.poweraccept .m6label {color:white;}\n.poweraccept:hover {background:shade(@ACCENT@,1.08);}\n.poweraccept:active {background:shade(@ACCENT@,.86);}\n.poweraccept:focus {outline:2px solid #f4f9ff;outline-offset:-4px;}\n.poweraccept:disabled {background:#e5eaf1;}\n.powercancel {background:white;border:1px solid #cfd7e2;}\n.powercancel:hover {background:#f9fbff;border-color:#aebdd2;}\n.powercancel:focus {outline:1px solid @ACCENT@;outline-offset:-1px;}\n\n/* Pointer settings */\n.pointerpage {padding:3px 1px 1px;}\n.ptrhead {font-size:11pt;font-weight:600;color:#182536;}\n.ptrstate {color:#116146;background:#def3e9;border-radius:13px;padding:4px 12px;font-size:9.5pt;}\n.ptrstate.ptrpending {background:#e2effc;color:#275888;}\n.ptrstate.ptrfail {background:#ffeadc;color:#923313;}\n.m6button.ptrcard {background:white;border:2px solid #dfe6ee;border-radius:9px;\n    padding:11px 10px 10px; min-width:0;box-shadow:0 1px 1px alpha(#213b58,.035);}\n.m6button.ptrcard:hover {background:#fafdff;border-color:alpha(@ACCENT@,.5);}\n.m6button.ptrcard.ptrselected {background:alpha(@ACCENT@,.06);border-color:@ACCENT@;transition:none;}\n.ptrtitle {font-size:10.5pt;}\n.ptrcard.ptrselected .ptrtitle {font-weight:600;}\n.ptrtick {font-size:9pt;font-weight:bold;color:white;background:@ACCENT@;\n    min-height:18px;min-width:18px;border-radius:10px;}\n.ptrcolors {padding:1px 3px;}\n.m6button.ptrdot {min-height:30px;min-width:30px;padding:0;border-radius:18px;\n    border:1px solid alpha(#213b58,.13);box-shadow:0 1px 1px alpha(#213b58,.08);}\n.m6button.ptrdot:hover {box-shadow:0 0 0 2px white,0 0 0 3px #748397;}\n.ptrdot label {font-weight:bold;font-size:12pt;color:inherit;}\n.ptrsize {background:#fff;border:1px solid #dfe5ed;border-radius:8px;padding:13px 16px 10px;}\n.ptrvalue {font-size:10pt;color:#44566c;}\n.m6button.ptrstep {min-width:32px;min-height:30px;padding:0;border:1px solid #d7e0ea;\n    border-radius:6px;background:white;box-shadow:0 1px 1px alpha(#254265,.06);}\n.m6button.ptrstep label {font-size:13pt;}\n.m6button.ptrstep:hover {background:#edf4fc;}\n.m6button.ptrstep:disabled {opacity:.54;}\n.ptrscale {padding:6px 8px 0;}\n.ptrscale trough {background:#d6dde7;min-height:4px;border:none;border-radius:3px;}\n.ptrscale highlight {background:@ACCENT@;border:none;border-radius:3px;}\n.ptrscale slider {background:@ACCENT@;min-height:12px;min-width:12px;margin:-8px;\n    border:4px solid white;border-radius:12px;box-shadow:0 0 0 1px #ced8e1,0 1px 3px alpha(#1a3e5d,.25);}\n.ptrscale marks indicator {min-height:4px;color:#8d9db1;}\n.ptrscale:disabled {opacity:.45;}\n.ptrpad {border:1px solid #dfe5ed;border-radius:9px;padding:8px 5px 12px;}\n.ptrlight {background:#fff;}\n.ptrdark {background:#21344d;border-color:#21344d;}\n.ptrcaption {font-size:9.5pt;color:#435367;}\n.ptrdark .ptrcaption {color:#dfebfa;}\n.ptrpicker, .ptrpicker headerbar {background:#f4f7fb;color:#192536;}\n.ptrpicker headerbar {padding:5px 8px;border:0;box-shadow:none;}\n.ptrpicker headerbar button {border:1px solid #d4dde7;box-shadow:none;background:white;color:#1b2738;}\n.ptrpicker headerbar button:hover {background:#e8eff8;}\n.ptrpicker headerbar button.suggested-action {background:@ACCENT@;color:white;border-color:@ACCENT@;}\n.ptrpicker headerbar button.suggested-action:hover {background:shade(@ACCENT@,.92);}\n.ptrpicker entry {border:1px solid #c7d2df;border-radius:5px;box-shadow:none;border-bottom:2px solid @ACCENT@;}\n\n/* Keep the extra settings destination reachable on short displays. */\n.control.shortsidebar .nav {min-height:35px;}\n.control.smallsettings .nav {min-height:31px;}\n.control.smallsettings .sidebar {padding:8px 10px;}\n.control.smallsettings .account {padding:1px 8px;}\n.control.smallsettings .findsetting {margin:3px 2px 4px;min-height:30px;}\n.control.smallsettings .titleband {padding:9px 25px 6px 21px;}\n.control.smallsettings .detail {padding:1px 16px 10px 15px;}\n.control.smallsettings .ptrcard {padding:6px 8px 5px;}\n.control.smallsettings .ptrpad {padding:2px 3px 5px;}\n.control.smallsettings .ptrsize {padding:7px 12px 5px;}\n.control.smallsettings .ptrhead {font-size:10.5pt;}\n.control .systempage .option {padding:6px 16px;}\n.control .systempage .machine {padding:5px 5px 7px;}\n\n/* S800 brand and native surfaces */\n.brandstage {background-color:#070326;}\n.brandstage .brandtext {color:#f6f5ff;}\n.brandstage .branddate {color:rgba(240,238,255,.9);}\n.brandstage .brandhelp {font-family:"Noto Sans CJK SC";font-size:11pt;color:rgba(235,234,255,.78);}\n.brandstage .brandenter {\n  min-height:42px;min-width:136px;padding:1px 13px;\n  border:1px solid rgba(235,229,255,.96);border-radius:40px;\n  background:rgba(243,240,255,.94);box-shadow:0 4px 24px rgba(43,16,102,.18);\n}\n.brandstage .brandenter .m6label {color:#21194b;font-size:11pt;font-weight:500;}\n.brandstage .brandenter:focus {outline:1px solid rgba(236,224,255,.65);outline-offset:4px;}\n.brandstage .brandenter:hover {background:white;}\n.brandstage .brandenter:active {background:#dacdff;}\n.brandstage .brandprogress trough {\n  min-height:3px;background:rgba(209,195,255,.2);border:0;border-radius:2px;\n}\n.brandstage .brandprogress progress {\n  min-height:3px;background:#cab4ff;border:0;border-radius:2px;\n}\n\n/* A shared material for menus, common commands and the shutdown panel. */\n.card, .contextcard, .powerdialog {\n  color:#172333; background-color:#f9fbfe; background-image:none;\n  border:1px solid #d1dbe8; border-radius:13px; box-shadow:0 3px 8px rgba(10,31,60,.19);\n}\n.contextcard, .powerlist, .taskmenu, .traymenu {padding:6px;}\n.contextcard .listbtn, .taskmenu .listbtn, .traymenu .listbtn, .powerlist .poweritem,\n.padded .listbtn, .menucommand {border-radius:7px;transition:background-color 75ms ease-out;}\n.contextcard .listbtn:hover, .taskmenu .listbtn:hover, .traymenu .listbtn:hover,\n.padded .listbtn:hover, .powerlist .poweritem:hover, .powerlist .poweritem:focus {\n  background:alpha(@ACCENT@,.095); color:#102d55;transition:none;\n}\n.contextcard .listbtn:active, .taskmenu .listbtn:active, .padded .listbtn:active, .powerlist .poweritem:active {\n  background:alpha(@ACCENT@,.15); transition:none;\n}\n.contextcard separator, .powerlist separator, .taskmenu separator, .traymenu separator, .padded separator {\n  min-height:1px; margin:5px 9px; background:#dfe6ef; border:0;\n}\n.powerdialog {background:#fbfcff;box-shadow:0 14px 38px rgba(9,28,58,.24);}\n.powerfoot {background:#f2f6fb;border-top:1px solid #dfe6ef;}\n.poweraccept, .powercancel {border-radius:8px;}\n.powerscrim {background:rgba(8,21,42,.34);}\n.control .optionbg, .control .optionbtn {border-radius:10px;border-color:#dfe6ef;}\n.control .nav, .control .secondary, .control button.combo {border-radius:7px;}\n.control .optionname {color:#1a2a40;}\n.control .muted, .powerhint {color:#536479;}\n.control .nav.selected {background:alpha(@ACCENT@,.085);}\n.control .nav:hover, .control .optionbtn:hover {transition:none;}\n.control .optionbtn:active, .control .nav:active {background:alpha(@ACCENT@,.14);transition:none;}\n\n.gallery-bg { background:#f4f7fc; border-radius:17px; border:1px solid #cdd5df; box-shadow:0 2px 7px rgba(27,43,73,.22); }\n.gallery-title { font-size:12pt; font-weight:600; color:#1b2742; }\n.gallery-label { font-size:10pt; color:#202838; }\n.m6button.gallery-select {background:rgba(210,220,235,.25);border:1px solid transparent; border-radius:10px; padding:0;margin:0;min-height:0;min-width:0;}\n.m6button.gallery-select.current {background:rgba(195,210,230,.36);}\n.m6button.gallery-select:hover {background:white;border-color:#c4d7ed;box-shadow:0 1px 3px rgba(24,45,79,.09);}\n.m6button.gallery-select:focus {border-color:@ACCENT@;box-shadow:inset 0 0 0 1px @ACCENT@;outline:0;}\n.m6button.gallery-select:active {background:#d6e6fb;transition:none;}\n.gallery-mat { background:#dce5f0;border-radius:6px; }\n.m6button.gallery-close,.m6button.gallery-navigate { background:transparent;padding:0;min-width:24px;min-height:22px;margin:0;border:0;border-radius:6px;}\n.m6button.gallery-close:hover {background:#ffd7d7;}\n.m6button.gallery-close:active {background:#ffbaba;}\n.m6button.gallery-navigate:hover {background:#dae6f6;}\n.gallery-navigate .m6label {font-size:14pt;}\n\n.hubhead {padding:12px 16px;background:#edf4ff;border:1px solid #d6e3f3;border-radius:13px;}\n.hubhead .hubtitle {font-weight:600;font-size:13pt;color:#1b314e;}\n.hubtile,.hubstorage,.hubline {background:white;border:1px solid #dfe6ef;border-radius:11px;padding:12px 15px;}\n.hubtiles {margin:3px 0;}\n.hubtile .hubnumber {font-family:"DejaVu Sans";font-size:17pt;font-weight:bold;color:#17263f;}\n.hubtile .hubfoot {color:#536885;font-size:9.5pt;}\n.hubtile progressbar trough,.hubtile progressbar progress,.hubstorage progressbar trough,.hubstorage progressbar progress {\n min-height:6px;background:#e8eef8;border:0;border-radius:5px;box-shadow:none;}\n.hubtile progressbar progress,.hubstorage progressbar progress {background:#3282e5;}\n.hubtile.forest progressbar progress {background:#249883;}\n.hubtile.orchid progressbar progress {background:#8267d4;}\n.hubstorage progressbar.lowspace progress {background:#db7b17;}\n.hubline {padding:10px 14px;}\n.hubline .muted,.hubhead .muted {font-size:10pt;}\n.hubsection {margin:9px 2px 0;}\n.hubsection .strong {font-size:10.5pt;}\n.hubhead .secondary,.hubline .secondary,.hubstorage .secondary {padding:5px 12px;min-height:21px;}\n.control .nav {min-height:27px;padding:3px 10px;}\n.control .sidebar {padding:13px 12px;}\n.control .hubsection {margin-top:5px;}\n.control .hubtile,.control .hubstorage {padding:10px 14px;}\n.control .hubline {padding:9px 14px;}\n.control .hubhead {padding:10px 14px;}\n.control .updatehead {padding:17px 16px;}\n.control .updatehead .primary {min-height:27px;padding:6px 17px;}\n.control .feedurl {padding:3px 9px;border:1px solid #d5deea;background:white;color:#233a56;border-radius:7px;}\n.control .feedurl:focus {border-color:@ACCENT@;}\n.control .updateerror {color:#a1431d;}\n.hubdialog {padding:21px 24px 19px;background:#f9fbfe;border:1px solid #d6dfec;border-radius:13px;min-width:355px;}\n.hubdialog .hubtitle {font-size:13pt;font-weight:600;color:#1a2c44;}\n.hubdialog .muted {font-size:10.5pt;color:#3b4e64;}\n.hubdialog .primary,.hubdialog .secondary {min-height:22px;min-width:68px;padding:6px 14px;}\n.control .nav .m6label {font-size:10.5pt;}\n.control .nav.selected {background:alpha(@ACCENT@,.115);box-shadow:inset 3px 0 @ACCENT@;}\n.control .secondary:active,.control .optionbtn:active {background:#daebff;transition:none;}\n.control .secondary:disabled {opacity:.6;}\n.control .systempage .option {padding:8px 13px;}\n.control.folded .titleband {padding:10px 15px 8px 12px;}\n.control.folded .detail {padding:2px 15px 16px 15px;}\n.control.folded .findsetting {margin:2px;min-height:32px;}\n.control.folded .page-title {font-size:16pt;}\n.control.s8categories {padding:9px;background:#f8faff;}\n.control.s8categories .nav {min-height:27px;padding:3px 12px;}\n\n.hubdialog.btpair {min-width:355px;}\n.btpair .btcode {font-family:"DejaVu Sans Mono",monospace;font-size:20pt;font-weight:600;color:#0753a5;background:#e6f1ff;border-radius:9px;padding:11px 10px;letter-spacing:3px;}\n.btpair entry {padding:7px 10px;border-radius:8px;}\n.hubsection .secondary {min-height:20px;padding:3px 9px;}\n'
APPS=OrderedDict([
    ('computer',('此电脑','monitor','computer','电脑 磁盘 设备 U盘 存储 我的电脑 diannao computer')),
    ('files',('文件资源管理器',S8_FINDER,['thunar','--window'],'thunar 文件夹 电脑 explorer wenjian ziyuan')),
    ('firefox',('Firefox','firefox',['firefox'],'浏览器 网络 火狐 网页 上网 互联网 browser liulanqi huohu web')),
    ('workbuddy',('WorkBuddy','workbuddy',['workbuddy'],'腾讯 办公 AI 智能助手 gongzuo')),
    ('notes',('记事本','notes',['mousepad'],'mousepad 文本 编辑器 notepad jishiben')),
    ('devices',('设备管理',S8_DEVICES,'devices','摄像头 麦克风 蓝牙 音频 USB 外设 默认输入 设备管理 shebei camera bluetooth mic')),
    ('updates',('系统更新',S8_UPDATES,'updates','桌面更新 检查更新 软件升级 版本 在线升级 离线 本地 签名 update gengxin shengji')),
    ('runtime',('运行与存储','disk','runtime','存储空间 温度 存储管理 硬盘 磁盘 运行状态 内存 使用率 清理缓存 恢复默认布局 还原重置桌面 wendu cunchu cpu storage')),
    ('graphics',('图形与性能','graphics','graphics','GPU CPU VPU 视频 硬件加速 性能监控 内存 桌面 渲染 图形 显卡 xingneng tuxing graphics')),
    ('taskbar',('任务栏设置','desktop','taskbar','搜索 图标 固定 居中 靠左 任务视图 renwulan taskbar')),
    ('startsettings',('开始菜单设置','start','startsettings','固定 应用 最近 常用位置 个性化 kaishi start')),
    ('defaults',('默认应用','appmenu','defaults','网页 默认浏览器 浏览器 默认软件 moren defaults browser')),
    ('network',('网络和 Internet','lan','network','IP 以太网 Wi-Fi DHCP 无线网络 路由管理 网络 网线 有线网络 路由 地址 连接 wangluo yitaiwang ethernet network')),
    ('keys',('键盘快捷键','keyboard','keys','帮助 使用指南 快捷键 快捷方式 kuaijiejian hotkey help')),
    ('about',('系统信息','info','about','关于 设备信息 版本 存储 空间 硬盘 guanyu xitong about info RK3588S MINIAI-S900')),
    ('settings',('设置','settings','settings','显示 声音 桌面 设置 系统 shezhi settings')),
    ('router',('路由管理','router','network','网关 网络 无线 MINIAI luyou')),
    ('photos',('照片','photos',['/usr/local/bin/miniai-photos'],'图片 图像 查看器 image zhaopian tupian')),
    ('player',('视频播放器','player',['/usr/bin/python3','-IB','/opt/m6-shell/shell.py','--player-home'],'播放器 电影 视频 媒体 MP4 mkv mpv media video shipin bofangqi')),
    ('videos',('视频文件夹','video',['thunar','--window',str(HOME/'视频')],'视频 文件夹 videos shipin')),
    ('music',('音乐文件夹','music',['thunar','--window',str(HOME/'音乐')],'音乐 文件夹 music yinyue')),
    ('calc',('计算器','calc',['galculator'],'算数 算术 jisuanqi calc')),
    ('terminal',('终端','terminal',['foot'],'命令行 shell terminal cmd zhongduan')),
    ('sogou',('搜狗输入法','sogou',['/opt/sogou/chooser.py'],'sogou 拼音 输入法 键盘 汉字 shurufa')),
    ('taskmgr',('任务管理器','taskmgr',['xfce4-taskmanager'],'监控 cpu 内存 进程 task manager renwu')),
    ('pointer',('鼠标指针','mouse','pointer','鼠标设置 鼠标指针 鼠标样式 指针样式 鼠标颜色 指针颜色 鼠标大小 指针大小 光标 光标大小 箭头 白色 黑色 彩色 亮黄 shubiao zhizhen guangbiao mouse cursor pointer')),
    ('personal',('个性化','brush','personal','墙纸 壁纸 任务栏 背景 外观 主题 颜色 图标详情 悬停 行胜数字 行胜 紫境 紫晶 云瓷 潮汐 曜金 gexinghua bizhi')),
    ('sound',('声音设置','volume',['pavucontrol','-t','3'],'音量 扬声器 输出设备 麦克风 volume yinliang')),
    ('display',('显示设置','screen','display','分辨率 缩放 刷新率 显示器 display xianshi')),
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
APPIDS={'m6-browser.desktop':'firefox','mpv.desktop':'player','m6-player.desktop':'player','thunar.desktop':'files','firefox.desktop':'firefox','workbuddy.desktop':'workbuddy',
    'org.xfce.mousepad.desktop':'notes','r5s-display-settings.desktop':'display','r5s-luci.desktop':'router',
    'org.xfce.ristretto.desktop':'photos','galculator.desktop':'calc','foot.desktop':'terminal',
    'm6-sogou.desktop':'sogou','xfce4-taskmanager.desktop':'taskmgr',
    'org.pulseaudio.pavucontrol.desktop':'sound','m6-settings.desktop':'settings',
    'm6-personal.desktop':'personal','m6-computer.desktop':'computer','local.m6.Desktop.desktop':'settings','xfce-backdrop-settings.desktop':'personal'}
WINS={'m6-sogou':'sogou','local.m6.inputchooser':'sogou','mpv':'player','m6-player':'player','io.mpv.mpv':'player','thunar':'files','firefox':'firefox','firefox-esr':'firefox','org.mozilla.firefox':'firefox',
    'workbuddy':'workbuddy','org.xfce.mousepad':'notes','mousepad':'notes','foot':'terminal',
    'org.xfce.ristretto':'photos','galculator':'calc','xfce4-taskmanager':'taskmgr',
    'org.xfce.taskmanager':'taskmgr','org.pulseaudio.pavucontrol':'sound',
    'pavucontrol':'sound','local.m6.desktop':'settings','m6-computer':'computer','m6-settings':'settings','shell.py':'settings','timed.py':'settings'}
# Only the managed launchers that already activate existing instances.
# A tray-only process, an ambiguous window group, a document and explicit
# new-window requests retain their original session-aware launch paths.
SINGLE_WINDOWS={'app:'+name+'.desktop' for name in (
    'wechat','qq','com.alibabainc.dingtalk','bytedance-feishu','baidunetdisk',
    'wemeetapp','localsend_app','rustdesk')}
if not Path('/opt/sogou/daemon.py').is_file():
    APPS['sogou']=('系统拼音','keyboard',['ibus-setup'],'键盘 拼音 输入法 语言')
for _key,_cmd in [('notes','mousepad'),('photos','ristretto'),('calc','galculator'),('firefox','firefox')]:
    if not shutil.which(_cmd):APPS.pop(_key,None)
OFFICE_BIN=Path('/opt/s800-office/office')
OFFICE_READY=os.access(OFFICE_BIN,os.X_OK)
if OFFICE_READY:
    APPS['capture']=('截图与标注','camera',[str(OFFICE_BIN),'snip'],'截图 截屏 画笔 马赛克 剪图 print screen snip jietu biaozhu 微信截图 weixinjietu alt+a')
    APPIDS['s800-snip.desktop']='capture'
    OPEN_TYPES.update(OFFICE_DOCS)
    WINS.update({'cn.tsingwin.networkfolder':'app:s800-share.desktop',
                 'pdfarranger':'app:com.github.jeromerobert.pdfarranger.desktop',
                 'simple-scan':'app:org.gnome.SimpleScan.desktop'})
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
def show_item55(filename):
    p=Path(filename).absolute()
    def locate():
        try:
            bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
            bus.call_sync('org.freedesktop.FileManager1','/org/freedesktop/FileManager1',
                'org.freedesktop.FileManager1','ShowItems',GLib.Variant('(ass)',([p.as_uri()],'')),
                None,Gio.DBusCallFlags.NONE,4500,None)
        except (GLib.Error,ValueError,OSError):spawn('thunar','--window',str(p.parent))
    threading.Thread(target=locate,daemon=True).start()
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
    run("notify-send",'-a','MINIAI 桌面','-t','2600',title,text)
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
    if name=='mouse':
        try:return pointer_pixels(*pointerkit().mouse_icon(size),size)
        except Exception:return pix('settings',size)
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
MONO39=frozenset(['add', 'back', 'bell', 'check', 'close', 'cut', 'down', 'edit', 'eject', 'gear', 'grid', 'left', 'lines', 'link', 'lock', 'max', 'min', 'minus', 'more', 'mute', 'next', 'paste', 'pause', 'pin', 'play', 'plus', 'power', 'refresh', 'restore', 'right', 'search', 'sound', 'stop', 'tiles', 'time', 'up', 'upload', 'view'])
@lru_cache(144)
def contrast39(name,size):
    p=pix(name,size)
    if not p or not p.get_has_alpha() or p.get_n_channels()!=4:return p
    pixels=bytearray(p.get_pixels())
    stride=p.get_rowstride()
    # Only recolour dark single-ink stock symbols. Preserve transparency,
    # antialiasing and any future multicolour replacements.
    if any(pixels[i+3]>80 and max(pixels[i:i+3])>=150
           for y in range(p.get_height()) for i in range(y*stride,y*stride+p.get_width()*4,4)):
        return p
    for y in range(p.get_height()):
        for i in range(y*stride,y*stride+p.get_width()*4,4):
            pixels[i:i+3]=bytes((222,234,253))
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(pixels)),GdkPixbuf.Colorspace.RGB,
                True,8,p.get_width(),p.get_height(),stride)

def icon(name,size):
    if name=='mouse':return Gtk.Image.new_from_pixbuf(pix(name,size))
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
    if isinstance(name,str) and name in MONO39 and size<=32:
        img=Gtk.Image.new()
        img.symbol39=name
        def sync(widget):
            dark=Gtk.Settings.get_default().get_property('gtk-application-prefer-dark-theme')
            if getattr(widget,'ink39',None)==dark:return
            widget.ink39=dark
            widget.set_from_pixbuf(contrast39(widget.symbol39,size) if dark else pix(widget.symbol39,size))
        sync(img)
        img.connect('style-updated',sync)
        return img
    return Gtk.Image.new_from_pixbuf(pix(name,size))
def btn(content,fn,cls='',tip=None):
    w=style(Gtk.Button(relief=Gtk.ReliefStyle.NONE),'m6button',cls)
    if content is not None:w.add(label(content,align=.5) if isinstance(content,str) else content)
    if fn:w.connect('clicked',lambda _w:fn())
    w.set_focus_on_click(False)
    if tip:
        if cls not in ('task','tile','trayitem','wbtray','searchbutton','listbtn','place','bgpick'):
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
class FlyoutBackground(Gtk.Box):
    """Cache only the common rounded surface, never text, icons or child state."""
    def __init__(self):
        super().__init__(orientation=D)
        style(self,'card')
        self.surface=None
        self.connect('style-updated',self.invalidate_surface)
    def invalidate_surface(self,*_):
        self.surface=None
    def do_draw(self,cr):
        w,h=self.get_allocated_width(),self.get_allocated_height()
        scale=self.get_scale_factor()
        if w<=0 or h<=0 or w*h*scale**2>1800000:
            return Gtk.Box.do_draw(self,cr)
        import cairo
        pad=14
        if self.surface is None or self.base_size!=(w,h,scale):
            surface=cairo.ImageSurface(cairo.FORMAT_ARGB32,(w+2*pad)*scale,(h+2*pad)*scale)
            surface.set_device_scale(scale,scale)
            drawing=cairo.Context(surface)
            context=self.get_style_context()
            Gtk.render_background(context,drawing,pad,pad,w,h)
            Gtk.render_frame(context,drawing,pad,pad,w,h)
            self.surface=surface
            self.base_size=(w,h,scale)
        cr.save()
        cr.set_source_surface(self.surface,-pad,-pad)
        cr.paint()
        cr.restore()
        for child in self.get_children():self.propagate_draw(child,cr)
        return False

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
    # Also handle the player window that predates this panel reload.
    if 'm6-player' in ids or ('shell.py' in ids and win.get_name() in ('视频播放器','打开视频')):return 'player'
    if 'client.py' in ids and win.get_name()=='应用商店':return 'app:cn.tsingwin.Store.desktop'
    if 'tsingpaws_desktop.py' in ids and win.get_name()=='TsingPaws':return 'app:miniai-s800-tsingpaws.desktop'
    if 'share.py' in ids and win.get_name()=='连接网络文件夹':return 'app:s800-share.desktop'
    for k in ids:
        if k in WINS:
            if WINS[k]=='settings' and win.get_name()=='此电脑':return 'computer'
            return WINS[k]
        if k.startswith('workbuddy'):return 'workbuddy'
        if k.startswith('firefox'):return 'firefox'
        if k.endswith('.thunar'):return 'files'
    return 'running:'+ (ids[0] if ids else str(id(win)))
# This code is inserted in the panel, where the icon helpers are already defined.
def norm82(key):
    k=key.casefold().removeprefix('app:').removeprefix('running:').removesuffix('.desktop')
    k=k.removeprefix('miniai-').removeprefix('s800-')
    return re.sub(r'[^a-z0-9\u3400-\u9fff]', '', k)

def icons82():
    byname={}
    for info in Gio.AppInfo.get_all():
        try:
            if not isinstance(info,GioUnix.DesktopAppInfo) or not info.should_show():continue
            code=info.get_id() or ''
            managed=code.startswith('miniai-')
            icon82=info.get_icon()
            if not icon82:continue
            values=[code,info.get_startup_wm_class(),info.get_display_name()]
            if not managed:values.append(Path(info.get_executable() or '').name)
            for value in values:
                name=norm82(value or '')
                if not name or name in ('env','sh','python3','python','bash','flatpak','electron','java','snap'):continue
                if managed or name not in byname:byname[name]=icon82
        except (ValueError,GLib.Error,AttributeError):continue
    return byname

def visible82(p):
    if p is None or min(p.get_width(),p.get_height())<2:return False
    data=p.get_pixels()
    step=p.get_n_channels()
    # A missing window icon can be a solid, opaque black texture.
    stride=p.get_rowstride()
    for y in range(0,p.get_height(),max(1,p.get_height()//24)):
        for x in range(0,p.get_width(),max(1,p.get_width()//24)):
            i=y*stride+x*step
            if (step==3 or data[i+3]>32) and max(data[i:i+3])>28:return True
    return False

@lru_cache(80)
def native82(file,size):
    return GdkPixbuf.Pixbuf.new_from_file_at_scale(str(file),size,size,True)

def artwork82(win,key,original,size=28):
    # These are our own launchers. Their artwork stays fixed across launches.
    if key=='files':return S8_FINDER
    if key in ('settings','player','computer'):return {'settings':'settings','player':'player','computer':'monitor'}[key]
    ids=list((win.get_class_ids() or []) if win else [])+[key]
    title=((win.get_name() or '').strip() if win else '')
    ids=[norm82(i) for i in ids if i]
    path=Path('/opt/miniai-store')
    native=path/'native-icons'
    exact={'wpsoffice':'wps','wps':'wps','wpspdf':'wps','et':'wps','wpp':'wps','kingsoft':'wps',
           'kso':'wps','腾讯会议':'wemeet','voovmeeting':'wemeet','tencentmeeting':'wemeet',
           'comalibabaincdingtalk':'ding','dingtalk':'ding','bytedancefeishu':'feishu','baidunetdisk':'netdisk',
           'weixin':'wechat','微信':'wechat','orgmozillafirefox':'firefox','qqnt':'qq'}
    files=[]
    if title=='应用商店' or set(ids)&{'cntsingwinstore','store','clientpy','miniaistore'}:files.append(path/'store-v2-256.png')
    if 'googlechrome' in ids:files.append(path/'google-chrome.png')
    if '腾讯会议' in title and len(title)<65:files.append(native/'s800-wemeet.png')
    if title=='微信':files.append(native/'s800-wechat.png')
    for name in ids:
        if name.startswith(('wpsoffice','wpswriter','wpsspreadsheet','wpspresentation','kingsoftwps')):name='wps'
        if name.startswith(('wemeet','tencentmeeting','comtencentwemeet')):name='wemeet'
        if name.startswith(('wechat','weixin','workbuddy','firefox')):
            name=next(s for s in ('wechat','weixin','workbuddy','firefox') if name.startswith(s))
        if name:files.append(native/('s800-'+exact.get(name,name)+'.png'))
    for file in files:
        if not file.is_file():continue
        try:
            p=native82(file,size)
            if visible82(p):return p
        except GLib.Error:pass
    if win and isinstance(original,GdkPixbuf.Pixbuf):
        try:
            g=win.get_gicon()
            if isinstance(g,Gio.ThemedIcon) and 'window-maximize-symbolic' in g.get_names():original=None
        except (AttributeError,GLib.Error,TypeError):pass
    for sym in [ICON_INDEX82.get(i) for i in ids+[norm82(title)]]+[original]:
        if not sym:continue
        try:
            if isinstance(sym,Gio.Icon):
                match=Gtk.IconTheme.get_default().lookup_by_gicon(sym,size,Gtk.IconLookupFlags.FORCE_SIZE)
                if not match:continue
                p=match.load_icon()
            elif isinstance(sym,GdkPixbuf.Pixbuf):p=sym
            else:
                if sym=='grid':continue
                return sym
            if visible82(p):return p
        except (GLib.Error,TypeError,ValueError):pass
    return 'grid'

ICON_INDEX82={}

def task_title(win):return (win.get_name() or '未命名窗口').strip()[:190]

def m6_quick_station(cfg,data):
    # Unknown states keep manual confirmation. Open networks and interruption of
    # a local hotspot always require the operator's explicit consent.
    ap=cfg.get('ap') or {}
    action=data.get('action')
    auth=(cfg.get('station') or {}).get('auth') if action=='resume' else data.get('auth')
    return (ap.get('enabled') is False and ap.get('guest') is False and
            action in ('connect','resume') and auth in ('psk2','sae'))
def m6_keep_ready(auto,trial):
    return bool(auto and trial.get('state')=='ready' and trial.get('left',0)>1)

"""M6 network indicator. Read-only, local, no scan, no service round-trip."""
import socket
from pathlib import Path

def net84_level(quality, level):
    # M6's driver reports a positive vendor-specific level. Use link quality
    # (0..70) there, and use dBm only when it is actually a negative value.
    if -120 <= level < 0:
        return 'excellent' if level>=-55 else 'good' if level>=-67 else 'ok' if level>=-77 else 'weak'
    if quality>0:
        return 'excellent' if quality>=56 else 'good' if quality>=40 else 'ok' if quality>=23 else 'weak'
    return 'connected'

def net84_address(interface):
    import fcntl,struct
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sk:
            res=fcntl.ioctl(sk.fileno(),0x8915,struct.pack('256s',interface.encode('ascii')[:15]))
            return res[20:24]!=bytes(4) and res[20:22]!=b'\xa9\xfe'
    except (OSError,ValueError,UnicodeError):return False

def net84_hotspot(sysnet=Path('/sys/class/net')):
    """A station can replace the AP interface entirely on this board."""
    try:
        states=[(p/'operstate').read_text().strip() for p in sysnet.iterdir()
                if p.name.startswith('phy') and '-ap' in p.name]
    except OSError:return None
    if 'up' in states:return True
    return False if all(s in ('down','lowerlayerdown','dormant','notpresent')
                        for s in states) else None

def net84_station(status):
    if status is None:return '正在检查'
    return {'up':'已连接','pending':'正在获取地址'}.get(status[1],'未连接')

def net84_probe(sysnet=Path('/sys/class/net'),wireless=Path('/proc/net/wireless'),has_address=net84_address):
    def carrier(node):
        try:return (node/'carrier').read_text().strip()=='1'
        except OSError:return False
    wired=carrier(sysnet/'eth0')
    # OpenWrt/mac80211 names the station phyN-staM. A live access point
    # (phyN-apM), bridge or saved Wi-Fi profile is not a connected station.
    try:
        stations=[p for p in sysnet.glob('phy*-sta*') if carrier(p)]
    except OSError:stations=[]
    if not stations:return wired,'',''
    ready=next((p for p in stations if has_address(p.name)),None)
    if ready is None:return wired,'pending','acquiring'
    try:
        for row in wireless.read_text().splitlines():
            key,_,values=row.partition(':')
            if key.strip()==ready.name:
                fields=values.split()
                return wired,'up',net84_level(float(fields[1]),float(fields[2]))
    except (OSError,ValueError,IndexError):pass
    return wired,'up','connected'

def net84_describe(status):
    wired,station,strength=status
    if station=='up':
        details='Wi-Fi 已连接'
        if wired:details+='  ·  有线网络已连接'
        icon=('network-wireless-'+('signal-' if strength in ('weak','ok','good','excellent') else '')+strength+'-symbolic')
        return icon,details,'Wi-Fi 已连接'
    if station=='pending':
        details='Wi-Fi 正在获取地址'
        if wired:details+='  ·  有线网络已连接'
        return 'network-wireless-acquiring-symbolic',details,'Wi-Fi 连接中'
    return '',('有线网络已连接' if wired else '网络未连接'),'Wi-Fi'

def s800_network_content(host):
    """Native network settings for the local device."""
    from copy import deepcopy
    from ipaddress import IPv4Address, IPv4Interface
    import math,time
    PAGES={'overview':'网络概览','wan':'上网设置','ap':'本机热点','clients':'联网设备','lan':'局域网',
           'check':'网络诊断','security':'安全中心','advanced':'高级设置'}

    FIELDS={'mode':'上网方式','ip':'IPv4 地址','mask':'子网掩码','gw':'默认网关','dns':'DNS 服务器',
     'account':'拨号账号','manual':'手动 DNS','enabled':'无线热点','ssid':'网络名称','band':'频段','channel':'信道',
     'auth':'加密方式','hide':'隐藏热点','guest':'访客网络','dhcp':'DHCP 服务','begin':'起始地址','end':'结束地址',
     'lease':'租期','shield':'拦截外网主动访问','remote':'远程管理','redirects':'端口转发','isolate':'隔离访客设备',
     'upnp':'自动端口映射','ipv6':'IPv6','mtu':'MTU','blocked':'禁止联网','limit':'下载限速','name':'设备名称'}

    def require(ok,text):
        if not ok:raise ValueError(text)
    def number(v,lo,hi,label):
        s=str(v).strip()
        require(0<len(s)<=6 and s.isascii() and s.isdigit() and lo<=int(s)<=hi,f'{label}请填写 {lo} 到 {hi} 之间的整数')
        return int(s)

    import ipaddress,os,re,socket,ssl,subprocess as sp,time,json
    from pathlib import Path
    HOST='openwrt.org'

    SNAP={}
    def text(path):
        try:return Path(path).read_text().strip()
        except OSError:return ''
    def num(key):
        v=text('/sys/class/net/eth0/'+key)
        return int(v) if v.isdigit() else None
    def counters():return time.monotonic(),num('statistics/rx_bytes'),num('statistics/tx_bytes')
    def speed(x):
        if x is None:return '—',''
        if x>=1024**2:return f'{x/1024**2:.1f}','MB/s'
        return f'{x/1024:.1f}','KB/s'

    class Rate:
        def __init__(self):self.before=None;self.buffer=[]
        def read(self,row):
            val=(None,None)
            if not self.before or row[0]-self.before[0]>=2.5:self.buffer=[]
            if self.buffer and self.before and None not in row+self.before:
                dt=row[0]-self.before[0]
                if 0.05<dt<5:val=tuple(max(0,(row[i]-self.before[i])/dt) for i in [1,2])
            self.before=row
            self.buffer=(self.buffer+[val])[-60:]
            return val
    def read_ip(*args):
        try:return sp.check_output(['/sbin/ip',*args],stderr=sp.DEVNULL,timeout=1).decode('utf8','replace')
        except (OSError,sp.SubprocessError):return None
    def ip4(dev):
        s=read_ip('-o','-4','addr','show','dev',dev)
        if s:
            m=re.search(r'\binet (\d[\d./]+)',s)
            if m:
                try:return str(ipaddress.IPv4Interface(m[1]))
                except ValueError:pass
        return ''
    def clients(data):
        if data is None:return None
        seen={}
        for line in data.splitlines():
            a=line.split()
            if len(a)<2 or a[-1] not in ('REACHABLE','DELAY','PROBE') or 'lladdr' not in a:continue
            try:
                ip=str(ipaddress.IPv4Address(a[0]))
                mac=a[a.index('lladdr')+1].lower()
                if re.fullmatch('([0-9a-f]{2}:){5}[0-9a-f]{2}',mac):seen[mac]=ip
            except (ValueError,IndexError):continue
        return sorted(seen.values(),key=ipaddress.IPv4Address)
    def sample():
        wan=ip4('eth0');lan=ip4('br-lan')
        route=read_ip('-o','-4','route','list')
        return dict(wan=wan,lan=lan,ip=wan.partition('/')[0],gateway=lan.partition('/')[0],
            carrier={'1':True,'0':False}.get(text('/sys/class/net/eth0/carrier')),mbps=num('speed'),
            ap=net84_hotspot(),
            default=any(line.startswith('default ') and 'dev eth0' in line for line in route.splitlines()) if route is not None else None,
            clients=clients(read_ip('neigh','show','dev','br-lan')),taken=time.strftime('%H:%M:%S'),mono=time.monotonic())
    def external():
        # Invoked only by the explicit diagnosis button. Do not send HTTP data.
        try:
            records=socket.getaddrinfo(HOST,443,socket.AF_INET,socket.SOCK_STREAM)
            addresses=[ipaddress.IPv4Address(r[4][0]) for r in records]
            host=next(str(a) for a in addresses if a.is_global and not a.is_multicast)
        except (OSError,StopIteration,ValueError):return False,None
        try:
            ctx=ssl.create_default_context()
            with socket.create_connection((host,443),timeout=3) as conn:
                with ctx.wrap_socket(conn,server_hostname=HOST):return True,True
        except OSError:return True,False

    from types import SimpleNamespace
    link=SimpleNamespace(SNAP=SNAP,Rate=Rate,sample=sample,external=external,counters=counters,speed=speed)

    import gi
    gi.require_version('Gtk','3.0')
    gi.require_version('Gdk','3.0')
    from gi.repository import Gtk as G, Gdk, GLib, GdkPixbuf,Gio,Pango

    if not hasattr(host, '_s800net_css'):
        provider=G.CssProvider()
        provider.load_from_data(b'.s800net *{font-family:"Noto Sans CJK SC",sans-serif;font-size:15px;color:#1c2c45;-gtk-icon-shadow:none;text-shadow:none;}.s800net window{background:#f8faff;}.s800net .side{background:linear-gradient(165deg,#eef4fc,#f0f4fb 64%,#ebf1f9);border-right:1px solid #dfe7f3;padding:28px 15px 22px;}.s800net .title{font-size:26px;font-weight:700;letter-spacing:0.5px;}.s800net .brand{font-size:19px;font-weight:700;}.s800net .h2{font-size:17px;font-weight:600;}.s800net .name{font-weight:600;}.s800net .hint{color:#63748c;font-size:13px;}.s800net .minor{font-size:12px;color:#607794;}.s800net .group{font-size:12px;color:#657892;margin:14px 15px 3px;}.s800net .header{padding:23px 31px 17px;}.s800net .content{padding:1px 31px 23px;}.s800net .card{background:white;border:1px solid #dee6f0;border-radius:15px;}.s800net .pad{padding:18px 22px;}.s800net .hero{border-radius:17px;background:linear-gradient(115deg,#ecf5ff,#e6f0ff 50%,#edf1fe);border:1px solid #dce8fa;padding:19px 14px;}.s800net .disk{background:white;border:1px solid #e6edfc;box-shadow:0 5px 12px rgba(16,67,147,.07);border-radius:50px;min-width:60px;min-height:60px;}.s800net .core{background:linear-gradient(145deg,#4598fa,#2562d8);border-color:transparent;}.s800net .rate{font-family:"DejaVu Sans";font-size:21px;font-weight:600;}.s800net .rate-down{color:#1766cc;}.s800net .rate-up{color:#117e76;}.s800net .green{color:#097557;}.s800net .red{color:#b33735;}.s800net .blue{color:#185db5;}.s800net .brown{color:#925012;}.s800net .pill{background:#e1ecfe;border-radius:7px;padding:4px 10px;color:#1c5fac;font-size:13px;}.s800net .ok{background:#e2f5ee;color:#126b51;}.s800net .orange{background:#fff0d9;color:#935617;}.s800net .amber{background:#fff6e6;border-radius:12px;padding:12px 17px;border:1px solid #f7e0ba;}.s800net .info{background:#eaf2ff;border-radius:12px;padding:12px 17px;border:1px solid #d4e6fe;}.s800net .rule{min-height:1px;background:#e9eff6;}.s800net button{box-shadow:none;background:transparent;border:1px solid transparent;border-radius:9px;padding:0;min-height:0;text-shadow:none;outline-offset:-3px;transition:background-color .11s ease;}.s800net button.nav{padding:9px 14px;}.s800net button.nav:hover,.s800net button.light:hover,.s800net button.flat:hover{background:#e3ecfa;}.s800net button.nav.on{background:#d8e8ff;}.s800net button.nav.on label{color:#135dc0;font-weight:600;}.s800net button.light,.s800net button.primary,.s800net button.flat,.s800net button.danger{padding:7px 15px;}.s800net button.light{background:#fff;border-color:#d5dfed;}.s800net button.light label,.s800net button.flat label{color:#1559a8;font-size:14px;}.s800net button.primary{background:#216ad5;}.s800net button.primary:hover{background:#195dc1;}.s800net button.primary label,.s800net button.danger label{color:white;font-size:14px;font-weight:600;}.s800net button.danger{background:#b93536;}.s800net button:disabled{opacity:0.5;}.s800net button.item,.s800net .line{padding:13px 20px;border-radius:13px;}.s800net button.item:hover{background:#f1f6ff;}.s800net button.item:active,.s800net button.nav:active{background:#deeafd;}.s800net entry,.s800net combobox button{background:white;box-shadow:none;border-radius:8px;padding:4px 10px;border:1px solid #d1ddeb;min-height:29px;}.s800net entry:focus{border-color:#3883dc;box-shadow:0 0 0 1px #3883dc;}.s800net entry:disabled{background:#f1f4f9;}.s800net switch image{opacity:0;}.s800net button.flat:disabled label{color:#556783;opacity:1;}.s800net button.flat:disabled{opacity:1;}.s800net switch{color:transparent;min-height:24px;min-width:46px;border-radius:16px;background:#bdcbdd;border:0;}.s800net switch slider{min-height:22px;min-width:22px;border-radius:22px;background:white;margin:2px;}.s800net switch:checked{color:transparent;background:#236fd7;}.s800net scrollbar{background:transparent;}.s800net scrollbar slider{background:#bccadd;border:0;border-radius:5px;min-width:6px;}.s800net .dialog{padding:25px 28px;}.s800net .card{box-shadow:none;}.s800net .hero{padding:11px 17px;border-radius:12px;}.s800net .graph{padding:9px 16px;border-radius:12px;}.s800net .rate{font-size:17px;}.s800net .tile{padding:8px 13px;background:#fff;border:1px solid #dde5ee;border-radius:10px;}.s800net .tile:hover{background:#f1f7ff;border-color:#bcd4ef;}.s800net .tile:active{background:#e4effc;}.s800net .tile .hint{margin:0;font-size:12.5px;}.s800net .hint{margin:0;font-size:13px;}.s800net .name{font-size:15px;}.s800net .flat{padding:4px 7px;}.s800net .line{padding:9px 15px;}.s800net .pad{padding:13px 16px;}.s800net .light,.s800net .primary{padding:6px 12px;}.s800net .pill{padding:4px 8px;}.s800net .info,.s800net .amber{padding:9px 14px;}\n    .s800net.dialog {padding:23px 26px;background:#f8faff;}')
        G.StyleContext.add_provider_for_screen(host.settings.get_screen(),provider,G.STYLE_PROVIDER_PRIORITY_APPLICATION+160)
        host._s800net_css=provider
    paths={
    'overview':'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
    'wan':'<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
    'lan':'<rect x="8" y="2.5" width="8" height="6" rx="1.5"/><path d="M12 8.5V12M6 15.5V12h12v3.5"/><rect x="2" y="15.5" width="8" height="6" rx="1.5"/><rect x="14" y="15.5" width="8" height="6" rx="1.5"/>',
    'ap':'<path d="M2 8Q12-.5 22 8M5.5 12Q12 6.5 18.5 12M9 16Q12 13.5 15 16"/><circle cx="12" cy="19.5" r=".7"/>',
    'router':'<rect x="2.5" y="11" width="19" height="9" rx="2.7"/><path d="M6 11 4.3 4M18 11l1.7-7M6.5 15.5h.1m3.4 0h.1m4.3 0h3.3"/>',
    'lock':'<rect x="5" y="10" width="14" height="11" rx="2.5"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/>',
    'next':'<path d="m9 5 7 7-7 7"/>',
    'back':'<path d="M20 12H4m7-7-7 7 7 7"/>',
    'link':'<path stroke-dasharray="3 6" d="M3 12H107"/>',
    'time':'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>'
    }
    def sty(w,name):
        for part in name.split():w.get_style_context().add_class(part)
        return w
    def icon(k,size=22,c='#3d648e'):
        width=110 if k=='link' else 24
        xml=f'<svg width="{size}" height="{24 if k=="link" else size}" viewBox="0 0 {width} 24" xmlns="http://www.w3.org/2000/svg"><g fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{paths[k]}</g></svg>'
        loader=GdkPixbuf.PixbufLoader.new_with_type('svg')
        loader.write(xml.encode());loader.close()
        return G.Image.new_from_pixbuf(loader.get_pixbuf())

    paths.update({
     'clients':'<rect x="2" y="4" width="14" height="12" rx="2"/><path d="M9 16v4M5 20h8"/><rect x="15" y="9" width="7" height="12" rx="1.5"/>',
     'check':'<path d="M2 13h5l3-9 4 16 3-10 2 3h3"/>',
     'security':'<path d="M12 2 3.5 5.5v5q.5 8 8.5 11 8-3 8.5-11v-5Z"/><path d="m8 12 2.5 2.5 5.5-6"/>',
     'advanced':'<path d="M3 6h4m4 0h10M3 18h10m4 0h4"/><circle cx="9" cy="6" r="2.5"/><circle cx="15" cy="18" r="2.5"/>',
     'restore':'<path d="M3 11a9 9 0 1 1 2.5 7M3 4v7h7"/><path d="M12 8v5l3 1.5"/>',
     'warn':'<path d="M10.5 4a1.7 1.7 0 0 1 3 0L22 19a1.6 1.6 0 0 1-1.5 2h-17A1.6 1.6 0 0 1 2 19Z"/><path d="M12 9v4m0 3v.3"/>',
     'unlock':'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0M12 14v3"/>',
     'up':'<path d="M12 20V4m-6 6 6-6 6 6"/>',
     'down':'<path d="M12 4v16m-6-6 6 6 6-6"/>',
     'tick':'<path d="m4 12 5 5L20 6"/>'
    })
    def box(cl='',gap=0,v=False):
        return sty(G.Box(orientation=1 if v else 0,spacing=gap),cl)
    def add(b,w,grow=False):
        b.pack_start(w,grow,True,0);return w
    def lab(b,s,cl='',grow=False,center=False,wrap=False):
        w=sty(G.Label(label=str(s) if s not in (None,'') else '—',xalign=.5 if center else 0),cl)
        if wrap:w.set_line_wrap(True);w.set_max_width_chars(45);w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        return add(b,w,grow)
    def button(b,title,fn,cl='light'):
        w=add(b,sty(G.Button(),cl));w.set_valign(G.Align.CENTER)
        if title:w.add(G.Label(label=title))
        w.connect('clicked',lambda *_:fn())
        return w
    def rule(b):
        w=add(b,box('rule'));w.set_margin_start(20);w.set_margin_end(20)
    def card(b,cl=''):
        return add(b,box('card '+cl,v=True))
    def row(b,ico=None,cb=None):
        if b.get_children():rule(b)
        if cb:
            bt=button(b,'',cb,'item')
            r=box(gap=13);bt.add(r)
        else:r=add(b,box('line',gap=13))
        if ico:add(r,icon(ico,21,'#316bb1'))
        return r
    def detail(b,ico,title,value,cb=None,sub=None,tone=''):
        r=row(b,ico,cb)
        col=add(r,box(gap=2,v=True),True)
        lab(col,title,'name')
        if sub:lab(col,sub,'hint')
        l=lab(r,value,tone)
        if cb:add(r,icon('next',16,'#7186a2'))
        else:l.set_selectable(True)
        return l
    def note(b,text,alert=False,fn=None,title=''):
        r=add(b,box('amber' if alert else 'info',11))
        add(r,icon('warn' if alert else 'security',20,'#ad6822' if alert else '#246ccb'))
        lbl=lab(r,text,'brown' if alert else 'blue',True,wrap=True)
        if fn:button(r,title,fn,'flat')
        return lbl
    def wipe(b):
        for w in b.get_children():w.destroy()
    def tag(flag,on='已连接',off='未连接'):
        return '状态未知' if flag is None else on if flag else off
    def label_value(x):
        return str(x) if x not in (None,'') else '—'





    class Form:
        def __init__(self,ui,title,handler=None):
            self.ui=ui;ui.form=self;self.widgets={};self.lines={}
            self.fields=card(ui.content)
            self.msg=lab(ui.content,' ','red',wrap=True)
            self.msg.set_no_show_all(True);self.msg.hide()
            bar=add(ui.content,box(gap=10))
            add(bar,box(),True)
            button(bar,'重置本页',lambda:ui.go(ui.page))
            self.submit=button(bar,title,lambda:self.send(handler),'primary')
        def put(self,key,title,x):
            self.lines[key]=row(self.fields)
            r=self.lines[key]
            lab(r,title,'',True)
            self.widgets[key]=x
            if not isinstance(x,G.Switch):x.set_size_request(208,-1)
            add(r,x).set_valign(G.Align.CENTER)
            x.get_accessible().set_name(title)
            return x
        def text(self,key,value,title=None,hint='',length=60):
            e=G.Entry();e.set_width_chars(13);e.set_max_length(length);e.set_text(str(value));e.set_placeholder_text(hint)
            return self.put(key,title or FIELDS[key],e)
        def switch(self,key,value,title=None):
            w=G.Switch();w.set_active(value)
            return self.put(key,title or FIELDS[key],w)
        def choice(self,key,value,items,title=None):
            x=G.ComboBoxText()
            for opt in items:x.append_text(opt)
            x.set_active(items.index(value) if value in items else 0)
            return self.put(key,title or FIELDS[key],x)
        def visible(self,keys,enabled):
            for k in keys:
                r=self.lines[k]
                r.set_no_show_all(not enabled)
                r.set_visible(enabled)
                if enabled:r.show_all()
                parent=r.get_parent()
                if parent:
                    all_rows=parent.get_children()
                    i=all_rows.index(r)
                    if i:
                        all_rows[i-1].set_no_show_all(not enabled);all_rows[i-1].set_visible(enabled)
        def read(self,key):
            x=self.widgets[key]
            if isinstance(x,G.Switch):return x.get_active()
            if isinstance(x,G.ComboBoxText):return x.get_active_id() or x.get_active_text()
            if key in ("password","ssid"):return x.get_text()
            return x.get_text().strip()

        def select(self,key,value,choices):
            w=G.ComboBoxText()
            for k,s in choices.items():w.append(k,s)
            if value not in choices:w.append(value,'当前值  '+value)
            w.set_active_id(value)
            return self.put(key,FIELDS[key],w)
        def secret(self,label,existing):
            e=self.text('password','',label,'留空保留原密码' if existing else '请输入密码',96)
            e.set_visibility(False)
            e.set_input_purpose(G.InputPurpose.PASSWORD)
            if hasattr(G.InputHints,'PRIVATE'):e.set_input_hints(G.InputHints.PRIVATE)
        def send(self,handler):
            try:
                src={k:self.read(k) for k in self.widgets}
                password=src.pop('password','')
                self.msg.hide()
                if handler:handler(src,password)
                else:self.ui.propose(self.ui.page,src)
            except ValueError as e:
                self.msg.set_text(str(e));self.msg.show();self.ui.reveal_error()
    PAGES.update(point='网络还原点',station='连接 Wi-Fi',policies='家庭管理',tunnel='VPN',utilities='网络工具')
    class Model:
        def __init__(self):
            self.active={};self.revision=0;self.pending=None;self.unlocked=False
        def touch(self):pass
        def lock(self):pass
        def resolve(self,*_):pass
    MODES={'dhcp':'自动获取 IP（DHCP）','pppoe':'宽带拨号（PPPoE）','static':'静态 IP'}
    AUTH={'none':'开放网络','psk2':'WPA2 个人版','sae-mixed':'WPA2 / WPA3 混合','sae':'WPA3 个人版'}
    BANDS={'2g':'2.4 GHz','5g':'5 GHz'}
    CHANNELS={'2g':['auto','1','6','11'],'5g':['auto','36','40','44','48','149','153','157','161']}
    def translate(k,x):
        if type(x)==bool:return '开启' if x else '关闭'
        if type(x)==list:return str(len(x))+' 条'
        if k=='account':return '已填写' if x else '未填写'
        return {**MODES,**AUTH,**BANDS,'auto':'自动'}.get(x,str(x) or '未填写')
    def request(payload):
        try:
            with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
                s.settimeout(70);s.connect('/opt/s800-net/control.sock')
                s.sendall(json.dumps(payload,ensure_ascii=False).encode()+b'\n')
                return json.loads(s.makefile('rb').readline(131072))
        except (OSError,ValueError):return {'error':'未连接到本机网络服务，请稍后刷新'}
    class Settings:
        def wan(self):
            v=self.model.active['wan']
            note(self.content,'切换上网方式可能短暂断网。')
            def apply(d,key):
                if d['mode']!='static':
                    for k in ('ip','gw','mask'):d[k]=v[k]
                if d['mode']!='pppoe':d['account']='';key=''
                if d['mode']=='static':d['manual']=True
                if not d['manual']:d['dns']=''
                self.propose('wan',d,key)
            f=Form(self,'检查更改',apply)
            mode=f.select('mode',v['mode'],MODES)
            f.text('account',v['account'],'宽带账号',length=96)
            f.secret('宽带密码',v['mode']=='pppoe')
            for k in ('ip','mask','gw'):f.text(k,v[k])
            manual=f.switch('manual',v['manual'])
            f.text('dns',v['dns'],hint='多个地址以空格分隔')
            def adjust(*_):
                m=f.read('mode')
                f.visible(['account','password'],m=='pppoe');f.visible(['ip','mask','gw'],m=='static')
                f.visible(['manual'],m!='static');f.visible(['dns'],m=='static' or manual.get_active())
            mode.connect('changed',adjust);manual.connect('notify::active',adjust);adjust()
        def ap(self):
            x=self.model.active['ap']
            note(self.content,'访客热点将替换主热点，修改后需重新连接。',True)
            def apply(d,key):
                if not d['enabled']:
                    d=dict(x,enabled=False,guest=False);key=''
                if d['auth']=='none':key=''
                self.propose('ap',d,key)
            f=Form(self,'检查更改',apply)
            enable=f.switch('enabled',x['enabled'])
            f.text('ssid',x['ssid'],length=32)
            band=f.select('band',x['band'],BANDS)
            def channels(b):return {k:'自动' if k=='auto' else k for k in CHANNELS.get(b,[])}
            ch=f.select('channel',x['channel'],channels(x['band']))
            auth=f.select('auth',x['auth'],AUTH)
            f.secret('无线密码',x['auth']!='none')
            f.switch('hide',x['hide']);f.switch('guest',x['guest'],'切换为访客热点')
            def update(*_):
                ch.remove_all()
                for key,title in channels(f.read('band')).items():ch.append(key,title)
                ch.set_active(0)
            def adjust(*_):
                f.visible(['ssid','band','channel','auth','hide','guest'],enable.get_active())
                f.visible(['password'],enable.get_active() and f.read('auth')!='none')
            band.connect('changed',update);auth.connect('changed',adjust);enable.connect('notify::active',adjust);adjust()
        def lan(self):
            x=self.model.active['lan']
            note(self.content,'网关与地址池须在同一网段。修改网关后，已连接的设备可能需要重新获取地址。')
            f=Form(self,'检查更改')
            for k in ('ip','mask'):f.text(k,x[k],'局域网网关' if k=='ip' else FIELDS[k])
            dh=f.switch('dhcp',x['dhcp'],'DHCPv4 服务')
            f.text('begin',x['begin']);f.text('end',x['end'])
            f.select('lease',x['lease'],{str(h)+'h':str(h)+' 小时' for h in (1,6,12,24)})
            def adjust(*_):f.visible(['begin','end','lease'],dh.get_active())
            dh.connect('notify::active',adjust);adjust()
        def clients(self):
            known=self.model.active['clients']
            devices=self.record['devices']
            lab(self.content,'已发现的局域网设备','h2')
            lines=card(self.content)
            if not (devices or known):note(self.content,'暂未发现设备')
            for m in sorted(set(devices)|set(known))[:80]:
                cfg=known.get(m)
                a,live=devices.get(m,[(cfg or {}).get('ip',''),False])
                label=(cfg or {}).get('name','设备 '+m[-5:].upper())
                detail(lines,'clients',label,'已禁止联网' if cfg and cfg['blocked'] else str(cfg['limit'])+' Mbps' if cfg and cfg['limit'] else '近期活跃' if live else '未活跃',
                    lambda k=m,v=a,l=label:self.device(k,v,l),a+'   ·   '+m.upper())
        def device(self,m,a,name):
            self.clear()
            k=self.model.active['clients'].get(m)
            button(self.content,'‹  返回设备列表',lambda:self.go('clients'),'flat').set_halign(G.Align.START)
            note(self.content,'限速将保留 IPv4 地址，填 0 取消限速。')
            lab(self.content,a+'    '+m.upper(),'h2')
            def save(d,key):
                d['limit']=number(d['limit'],0,10000,'下载限速')
                self.propose('clients',dict(d,mac=m,ip=a,clear=False))
            f=Form(self,'检查更改',save)
            f.text('name',name,length=25);f.text('limit',(k or {}).get('limit',0),'IPv4 下载限速（Mbps）')
            f.switch('blocked',(k or {}).get('blocked',False))
            if k:button(self.content,'移除该设备的管理规则',lambda:self.propose('clients',dict(k,clear=True,mac=m)),'flat')
            self.finish()
        def ssh_row82(self):
            line=row(card(self.content),'security')
            lab(line,'SSH 远程管理','name')
            tip=lab(line,'正在读取…','hint',True)
            sw=add(line,G.Switch())
            sw.set_valign(G.Align.CENTER)
            sw.get_accessible().set_name('SSH 远程管理')
            sw.set_sensitive(False)
            busy=[False]
            def render(out):
                if self.closed or not line.get_parent():return
                busy[0]=True
                result=(out or {}).get('ok')
                if result is None:
                    tip.set_text((out or {}).get('error','读取失败，请刷新'))
                    sw.set_active(sw.get_state())
                else:
                    address=result.get('address') or '等待局域网地址'
                    tip.set_text(('root@'+address+'  ·  22') if result['enabled'] and result.get('address')
                                 else ('已开启，等待局域网地址' if result['enabled'] else '允许局域网内所有电脑连接'))
                    sw.set_active(result['enabled'])
                    sw.set_state(result['enabled'])
                sw.set_sensitive(True)
                busy[0]=False
            def change(widget,value):
                if busy[0]:return False
                busy[0]=True
                sw.set_sensitive(False)
                tip.set_text('正在开启…' if value else '正在关闭…')
                def finished(out):
                    if not out or 'ok' not in out:
                        self.notify((out or {}).get('error','SSH 状态未确认，请刷新'))
                        self.worker(lambda:request(dict(op='ssh82')),render,8)
                    else:render(out)
                self.worker(lambda:request(dict(op='ssh82',enabled=bool(value))),finished,60)
                return True
            sw.connect('state-set',change)
            self.worker(lambda:request(dict(op='ssh82')),render,8)

        def security(self):
            x=self.model.active['security']
            self.ssh_row82()
            c=card(self.content)
            ap=self.model.active['ap']
            detail(c,'ap','无线加密',translate('auth',ap['auth']),lambda:self.go('ap'))
            detail(c,'lan','端口转发',str(len(x['redirects']))+' 条规则',self.ports,'管理从此处创建的 IPv4 规则')
            note(self.content,'开启入站保护可能中断远程维护。网页管理使用 80 和 443 端口。',True)
            f=Form(self,'检查更改',lambda d,key:self.propose('security',dict(x,**d)))
            f.switch('shield',x['shield'],'拦截外网主动访问')
            f.switch('isolate',x['isolate'],'隔离无线终端')
            f.switch('remote',x['remote'],'允许从上网口访问网页管理')
        def ports(self):
            self.clear();x=self.model.active['security']
            button(self.content,'‹  返回安全中心',lambda:self.go('security'),'flat').set_halign(G.Align.START)
            note(self.content,'指定端口将向上级网络开放。',True)
            if x['redirects']:
                lines=card(self.content)
                for i,v in enumerate(x['redirects']):
                    r=row(lines);lab(r,f"{v['proto']}    {v['port']}    →    {v['ip']}  /  {v['inside']}",'',True)
                    button(r,'移除',lambda j=i:self.propose('security',dict(x,redirects=x['redirects'][:j]+x['redirects'][j+1:])), 'flat')
            def add_rule(d,key):
                for k,n,low in (('port','外部端口',1024),('inside','内部端口',1)):d[k]=number(d[k],low,65535,n)
                self.propose('security',dict(x,redirects=x['redirects']+[d]))
            f=Form(self,'检查并添加',add_rule)
            f.choice('proto','TCP',['TCP','UDP'],'协议');f.text('port','','外部端口',hint='1024 – 65535')
            f.text('ip','','内网设备地址');f.text('inside','','内部端口');self.finish()
        def station(self):
            x=self.model.active['station']
            note(self.content,'连接 Wi-Fi 将暂停本机热点，断开后恢复。' if self.model.active.get('ap',{}).get('enabled') else '连接加密网络后将检查连接，通过后自动保存。')
            if x['saved']:
                caption=lab(self.content,((self.station_status84()+'  ') if x['enabled'] else '已保存  ')+x['saved'],'h2')
                if x['enabled']:self.station_label84=(caption,'  '+x['saved'])
                bar=add(self.content,box(gap=10))
                def change(action):self.propose('station',dict(action=action,ssid=x['saved'],band='',auth=''))
                button(bar,'断开并恢复热点' if x['enabled'] else '重新连接',lambda:change('stop' if x['enabled'] else 'resume'))
                button(bar,'忘记此网络',lambda:change('forget'))
            line=add(self.content,box(gap=10))
            lab(line,'附近的 Wi-Fi','h2',True)
            button(line,'扫描',self.scan25,'primary')
            self.wifi_box=add(self.content,box(v=True,gap=6))
            GLib.idle_add(lambda:self.scan25() if self.page=='station' and not self.closed else None)
        def scan25(self):
            if self.closed or self.action_busy:return
            b=self.wifi_box
            for c in b.get_children():c.destroy()
            l=lab(b,'正在扫描…','hint');b.show_all()
            def done(rows):
                if self.closed or self.page!='station' or b!=self.wifi_box:return
                l.set_text('选择网络以连接' if rows else '未发现支持的无线网络，请稍后重新扫描')
                pane=card(b)
                for x in rows:
                    detail(pane,'ap',x['ssid'],str(x['signal'])+' dBm',lambda v=x:self.join25(v),BANDS[x['band']]+'  ·  '+AUTH[x['auth']])
                b.show_all()
            self.send('scan',done)
        def join25(self,v):
            self.clear()
            lab(self.content,v['ssid'],'h2')
            note(self.content,BANDS[v['band']]+'  ·  '+AUTH[v['auth']]+('  ·  开放网络不加密，请留意隐私。' if v['auth']=='none' else ''))
            f=Form(self,'连接并检查',lambda d,key:self.propose('station',dict(action='connect',ssid=v['ssid'],band=v['band'],auth=v['auth']),key))
            if v['auth']!='none':f.secret('网络密码',False)
            self.finish()
        def policies(self):
            button(self.content,'添加设备规则',lambda:self.policy25(''))
            pane=card(self.content)
            def done(v):
                if self.page!='policies' or self.closed:return
                groups=self.model.active['policies']
                items=sorted(set(v['clients'])|set(groups))
                if not items:lab(pane,'暂无局域网设备','hint')
                for m in items[:64]:
                    ip=v['clients'].get(m,[''])[0] or groups.get(m,{}).get('ip','')
                    r=v['totals'].get(m,[0,0])
                    detail(pane,'clients',ip or m,'%.1f MB'%((r[0]+r[1])/1048576),lambda mac=m:self.policy25(mac),m.upper()+('  ·  已设规则' if m in groups else ''))
                pane.show_all()
            GLib.idle_add(lambda:self.send('traffic',done) if self.page=='policies' and not self.closed else None)
        def policy25(self,m):
            self.clear();x=self.model.active['policies'].get(m,{})
            note(self.content,'固定地址续租时生效，留空停用。时段按路由器时间执行。')
            f=Form(self,'检查更改',lambda d,_:self.propose('policies',d))
            f.text('mac',m,'设备 MAC 地址','02:00:00:00:00:01',17)
            f.text('ip',x.get('ip',''),'固定 IPv4 地址','可选',15)
            f.text('start',x.get('start',''),'禁网开始','22:00',5)
            f.text('end',x.get('end',''),'恢复联网','07:00',5)
            self.finish()
        def tunnel(self):
            x=self.model.active['tunnel']
            note(self.content,'WireGuard 仅连接指定的远端私网。若对端没有响应，设备会自动撤销。')
            if x['on']:
                lab(self.content,x['endpoint']+'   →   '+x['route'],'h2')
                button(self.content,'断开并移除',lambda:self.propose('tunnel',dict(on=False,address='',peer='',endpoint='',port=0,route='')))
                return
            def submit(d,key):
                require(d['port'].isdigit(),'端口应为数字')
                self.propose('tunnel',dict(d,on=True,port=int(d['port'])),key)
            f=Form(self,'连接并验证',submit)
            f.text('endpoint','','服务器 IPv4')
            f.text('port','51820','端口')
            f.text('address','','本机隧道地址','10.8.0.2/32')
            f.text('route','','远端网段','10.9.0.0/24')
            f.text('peer','','对端公钥')
            f.secret('本机私钥',False)
        def utilities(self):
            button(self.content,'自动检查与修复',lambda:self.dialog('修复网络',['必要时可能短暂断网。'],'开始检查',lambda:self.send('repair',lambda x:self.notify('检查通过' if x.get('route') and x.get('external') else '仍有异常，请查看网络诊断'))))
            bar=add(self.content,box(gap=10));ip=add(bar,G.Entry(),True);ip.set_placeholder_text('局域网 iperf3 服务端 IPv4')
            button(bar,'测速 3 秒',lambda:self.send('pingtest',lambda x:self.notify('局域网上传  '+str(x)+' Mbps'),ip=ip.get_text().strip()))
            lab(self.content,'上传测试上限 100 Mbps，需在目标电脑运行 iperf3 服务。','hint',wrap=True)
            button(self.content,'代理和网络文件夹',lambda:self.host.goto('folders'))

        def point(self):self.advanced()
        def advanced(self):
            pt=self.record['backup']
            c=card(self.content)
            detail(c,'restore','本机网络还原点','更新备份' if pt else '创建备份',self.savepoint,pt['time'] if pt else None)
            if pt:detail(c,'advanced','恢复还原点','检查恢复',lambda:self.propose('restore',pt['rev']))
            if self.page=='point':
                note(self.content,'未确认恢复时将自动回退。')
                if self.record.get('last'):lab(self.content,'上次操作  ·  '+self.record['last'],'hint',wrap=True)
                return
            x=self.model.active['advanced']
            note(self.content,'仅在可信网络中开启 UPnP。拨号 MTU 上限为 1492。')
            def apply(d,key):
                d['mtu']=number(d['mtu'],1280,1500,'MTU');self.propose('advanced',d)
            f=Form(self,'检查更改',apply)
            f.switch('ipv6',x['ipv6'],'IPv6 上网口');f.switch('upnp',x['upnp'],'UPnP 自动端口映射')
            f.text('mtu',x['mtu'])

    class Overview:
        def update_rate(self):
            for (label,unit),v in zip(self.values,self.rate.buffer[-1] if self.rate.buffer else (None,None)):
                a,b=link.speed(v);label.set_text(a);unit.set_text(b)
            self.span.set_text('上网口   ·   最近 '+str(len(self.rate.buffer))+' 秒' if len(self.rate.buffer)>1 else '上网口   ·   正在采集')
            self.plot.queue_draw()
        def draw_plot(self,area,cr):
            import cairo
            w,h=area.get_allocated_width(),area.get_allocated_height()-4
            cr.set_line_width(1)
            for i in range(4):
                y=2.5+int(i*(h-1)/3)
                cr.set_source_rgb(.9,.93,.97);cr.move_to(0,y);cr.line_to(w,y);cr.stroke()
            pairs=self.rate.buffer
            scale=max([1024]+[v for p in pairs for v in p if v is not None])*1.10
            for j,rgb in [(0,(.12,.44,.91)),(1,(.03,.60,.51))]:
                chunks=[[]]
                for i,p in enumerate(pairs):
                    if p[j] is None:chunks.append([]);continue
                    chunks[-1].append((w-3-(len(pairs)-i-1)*(w-5)/max(1,len(pairs)-1),h-1-p[j]*(h-2)/scale))
                for points in chunks:
                    if not points:continue
                    cr.new_path();cr.move_to(*points[0])
                    for p in points[1:]:cr.line_to(*p)
                    curve=cr.copy_path()
                    cr.line_to(points[-1][0],h);cr.line_to(points[0][0],h);cr.close_path()
                    grad=cairo.LinearGradient(0,0,0,h)
                    grad.add_color_stop_rgba(0,*rgb,.20);grad.add_color_stop_rgba(1,*rgb,.02)
                    cr.set_source(grad);cr.fill()
                    cr.append_path(curve);cr.set_source_rgb(*rgb);cr.set_line_width(2);cr.stroke()
                    cr.arc(*points[-1],2.7,0,math.tau);cr.fill()
        def check(self):
            x=self.live
            lab(self.content,'本机链路','h2')
            data=card(self.content)
            for title,k in [('网线连接','carrier'),('上网口地址','ip'),('默认路由','default'),('局域网网关','gateway')]:
                v=x.get(k)
                value=tag(v,'正常','未检测到') if k in ('carrier','default') else v or '未获取'
                detail(data,'tick' if v else 'warn',title,value,None,None,'green' if v else 'brown')
            bar=add(self.content,box(gap=12))
            lab(bar,'外网连通性','h2',True)
            b=button(bar,'正在检测…' if self.probing else '重新检测' if self.diag else '开始检测',self.diagnose,'primary')
            b.set_sensitive(not self.probing)
            if self.diag:
                dns,tls,stamp=self.diag
                detail(card(self.content),'wan','DNS 解析',tag(dns,'成功','未通过'),sub=stamp,tone='green' if dns else 'brown')
                detail(card(self.content),'security','加密连接',tag(tls,'成功','未通过') if tls is not None else '未执行',tone='green' if tls else 'brown')
            if x.get('carrier') is None:note(self.content,'尚未取得链路状态，请稍后刷新。',True)
            elif not x.get('carrier'):note(self.content,'请先检查上网口网线和上级路由器的供电。',True)
            elif not x.get('ip') or not x.get('default'):note(self.content,'上网配置不完整，请核对获取地址的方式和网关。',True,lambda:self.go('wan'),'上网设置')
            elif self.diag and not self.diag[0]:note(self.content,'未解析到公网地址，请检查 DNS 设置或上级网络。',True,lambda:self.go('wan'),'查看设置')
            elif self.diag and not self.diag[1]:note(self.content,'目标站点握手失败，请核对系统时间、证书或上级网络。',True)
            elif self.diag:note(self.content,'到检测站点的加密连接正常。')
        def diagnose(self):
            if self.probing:return
            self.probing=True;self.diag=None;self.go('check')
            def done(v):
                self.probing=False
                self.diag=(*(v or (None,None)),time.strftime('%H:%M:%S'))
                if self.page=='check':self.go('check')
            self.worker(link.external,done,8)

    import threading,logging
    class Router(Settings,Overview):
        def stop(self,*_):
            self.closed=True
            self.model.lock();self.model.resolve(False)
            for i in list(self.workers):GLib.source_remove(i)
            self.workers.clear()
            if self.timer:GLib.source_remove(self.timer)
            self.dismiss()
        def present(self):
            self.win.present()
            if self.pane:self.pane.present()
        def visibility(self,w,event):
            self.hidden=bool(event.new_window_state&(Gdk.WindowState.ICONIFIED|Gdk.WindowState.WITHDRAWN))
            if self.hidden:
                self.model.lock();self.rate.before=None
            elif not self.busy:self.refresh()
        def worker(self,fn,callback,seconds):
            if self.closed:return
            def finish(value=None,alarm=False):
                if tid not in self.workers or self.closed:return False
                self.workers.pop(tid)
                if not alarm:GLib.source_remove(tid)
                callback(value)
                return False
            def run():
                try:v=fn()
                except Exception:
                    logging.exception('status read failed')
                    v=None
                GLib.idle_add(finish,v)
            tid=GLib.timeout_add_seconds(seconds,finish,None,True)
            self.workers[tid]=True
            threading.Thread(target=run,daemon=True).start()
        def refresh(self):
            if self.closed or self.busy or self.hidden:return
            self.busy=True
            def done(data):
                self.busy=False
                self.last_read=time.monotonic()
                if not data:
                    self.status.set_text('更新失败  ·  '+self.live.get('taken','请重试'))
                    return
                old=self.live
                self.live=data
                self.status.set_text('更新于 '+data['taken'])
                fields=('ip','gateway','carrier','ap','default','mbps','clients')
                if not self.pane and self.page in ('overview','check'):
                    if any(old.get(k)!=data.get(k) for k in fields):self.go(self.page)
            self.worker(link.sample,done,6)
        def station_status84(self):
            return net84_station(getattr(self.host,'_net84',None))
        def tick(self):
            if self.closed:return False
            item=getattr(self,'station_label84',None)
            if item:
                caption,suffix=item
                if not caption.get_parent():self.station_label84=None
                elif caption.get_text()!=self.station_status84()+suffix:
                    caption.set_text(self.station_status84()+suffix)
            if self.model.pending is not None:
                if not self.model.left():self.resolve(False,True)
                elif self.pane:self.count.set_text(f'{self.model.left()} 秒后自动撤销')
            self.poll()
            self.sync_lock()
            if self.hidden or not self.win.get_mapped():return True
            if self.page=='overview':
                self.rate.read(link.counters())
                self.update_rate()
            if self.page in ('overview','check') and time.monotonic()-self.last_read>4:self.refresh()
            return True
        def lock_now(self):
            self.model.lock();self.sync_lock()
        def clear(self):
            self.form=None;wipe(self.content)
        def finish(self):
            self.content.show_all()
            self.scroll.get_vadjustment().set_value(0)
            self.sync_lock()
        def reveal_error(self):
            def scroll():
                if not self.closed:
                    v=self.scroll.get_vadjustment()
                    v.set_value(max(0,v.get_upper()-v.get_page_size()))
            GLib.idle_add(scroll)
        def dismiss(self):
            if self.pane:
                old=self.pane;self.pane=None;old.destroy()
        def dialog(self,title,lines,yes,fn,cancel='取消',negative=None,pending=False):
            if self.pane:self.pane.present();return
            pane=G.Window(transient_for=self.win,modal=True,title=title,destroy_with_parent=True)
            pane.set_resizable(False);pane.set_position(G.WindowPosition.CENTER_ON_PARENT)
            self.pane=pane
            col=box('s800net dialog',13,True);pane.add(col);col.set_size_request(477,-1)
            head=add(col,box(gap=12));add(head,icon('time' if pending else 'security',27,'#2366c9'))
            lab(head,title,'brand',True)
            if pending:self.count=lab(col,'60 秒后自动撤销','h2 blue')
            for i,line in enumerate(lines[:8]):
                lab(col,line,'hint' if i==0 else '',wrap=True)
            if len(lines)>8:lab(col,'另有 '+str(len(lines)-8)+' 项变更','hint')
            def execute(handler):
                if self.pane is not pane:return
                self.dismiss()
                if handler:handler()
            bar=add(col,box(gap=9));bar.set_margin_top(10);add(bar,box(),True)
            if cancel:self.cancel_button=button(bar,cancel,lambda:execute(negative))
            self.ok_button=button(bar,yes,lambda:execute(fn),'primary')
            pane.connect('delete-event',lambda *_:(execute(negative),True)[1])
            pane.connect('key-press-event',lambda w,e:(execute(negative),True)[1] if e.keyval==Gdk.KEY_Escape else False)
            pane.show_all();pane.present()
        def notify(self,text):
            self.dialog('网络和 Internet',[text],'知道了',None,None)

    class Embedded(Router):
        def __init__(self,host):
            self.host=host
            self.win=host.settings
            self.app=host
            self.model=host._router_preview
            self.live={};self.rate=link.Rate()
            self.diag=None;self.probing=False;self.examples=False
            self.pane=None;self.busy=False;self.closed=False;self.workers={}
            self.last_read=0;self.hidden=False;self.page='overview'
            self.scroll=host.content_scroll
            self.main=add(host.detail,box('s800net',9,True))
            self.main.connect('destroy',self.detach)
            self.handlers=[self.win.connect('window-state-event',self.visibility),
                           self.win.connect('button-press-event',lambda *_:self.model.touch()),
                           self.win.connect('key-press-event',self.keys)]
            head=add(self.main,box(gap=7))
            self.home_button=button(head,'网络概览',lambda:self.go('overview'),'flat')
            self.home_button.set_no_show_all(True);self.home_button.get_child().show()
            self.heading=lab(head,'网络概览','h2',True)
            self.mode=lab(head,'','pill ok');self.mode.set_no_show_all(True)
            self.result=button(head,'网络',lambda:None,'flat')
            self.result.set_no_show_all(True);self.result.get_child().show()
            self.status=lab(head,'读取中…','hint')
            self.refresh_button=button(head,'刷新',self.reload_view)
            self.lock_btn=button(head,'',self.lock_now,'flat')
            self.lock_btn.set_no_show_all(True)
            sub=box(gap=3);self.lock_btn.add(sub)
            self.lock_icon=add(sub,icon('lock',16))
            self.lock_label=lab(sub,'锁定','hint')
            sub.show_all()
            self.content=add(self.main,box(gap=10,v=True))
            self.tiles={}
            self.go('overview')
            self.rate.read(link.counters())
            self.refresh()
            self.timer=GLib.timeout_add(1000,self.tick)
        def keys(self,w,e):
            if self.closed or self.host.pref_search.has_focus():return False
            self.model.touch()
            if e.keyval==Gdk.KEY_F5:
                self.reload_view();return True
            return False
        def detach(self,*_):
            if self.closed:return
            if self.host.net_embed is self:self.host.net_embed=None
            for handler in self.handlers:
                if self.win.handler_is_connected(handler):self.win.disconnect(handler)
            self.stop()
        def sync_lock(self):
            self.lock_btn.set_visible(False)
        record=None
        action_busy=False
        trial=None
        checking=False
        reader=0
        def load(self,page):
            self.reader+=1
            n=self.reader
            self.content.set_sensitive(True)
            self.clear();self.page=page
            self.heading.set_text('›   '+PAGES[page]);self.home_button.set_visible(True)
            self.mode.hide();self.status.hide()
            self.refresh_button.set_visible(True)
            lab(self.content,'正在读取路由器配置…','hint');self.finish()
            def done(out):
                if n!=self.reader or page!=self.page:return
                self.clear()
                if not out or 'ok' not in out:
                    note(self.content,(out or {}).get('error','网络服务暂时未响应，请刷新重试'),True)
                elif out['ok']['pending']:
                    note(self.content,'正在检查上一次网络更改，完成或自动恢复后请刷新。',True)
                else:
                    self.record=out['ok'];self.model.active=self.record['cfg']
                    reason=self.record.get('readonly')
                    if reason:
                        note(self.content,reason,True)
                        w=self.model.active['wan']
                        note(self.content,'上网口  '+(w['ip'] or '未获取地址')+'    局域网  '+self.model.active['lan']['ip'])
                    elif self.page in ('station','ap') and self.record.get('wifi_issue'):
                        note(self.content,self.record['wifi_issue'],True)
                    else:getattr(self,page)()
                self.finish()
            self.worker(lambda:request({'op':'read'}),done,8)
        def reload_view(self):
            if self.trial or self.action_busy or self.pane:return
            if self.page in ('overview','check'):self.refresh();return
            self.load(self.page)
        def send(self,op,done,**fields):
            if self.action_busy:return
            self.action_busy=True
            self.content.set_sensitive(False);self.refresh_button.set_sensitive(False)
            self.mode.show();self.mode.set_text({'plan':'正在检查','apply':'应用中…','cancel':'恢复中…','confirm':'验证中…'}.get(op,'正在处理'))
            def result(out):
                self.action_busy=False
                self.mode.hide()
                self.refresh_button.set_sensitive(True)
                self.content.set_sensitive(True)
                if not out or 'ok' not in out:
                    self.trial=None
                    self.notify((out or {}).get('error','服务未响应，未经确认的更改将自动恢复。请稍后刷新。'))
                    return
                done(out['ok'])
            self.worker(lambda:request(dict(fields,op=op)),result,75)
        def savepoint(self):
            def save():
                self.send('point',lambda _:(self.go(self.page),self.notify('已将当前网络配置保存在本机。')),rev=self.record['rev'])
            self.dialog('更新网络还原点' if self.record['backup'] else '创建网络还原点',
                ['备份包括无线和拨号配置，仅由路由器本机管理服务读取。新备份将替代原还原点。'],'保存备份',save)
        def propose(self,page,data,password=''):
            if self.pane or self.action_busy or self.trial:return
            lines=['更改可能短暂断开连接。断网、关闭设置或 60 秒内未确认都会恢复原配置。']
            if page in ('station','policies','tunnel'):
                lines.append({'station':'单网卡切换上网方式会暂停热点。保留后自动重连，断开后恢复热点。','policies':'设置将应用到对应设备，固定地址在续租后生效。','tunnel':'只将指定私有网段交给 WireGuard，默认上网路径不变。'}[page])
                if page=='station':
                    cfg=self.record.get('cfg') or {}
                    if not cfg.get('ap',{}).get('enabled'):lines[-1]='请在网络检查通过后保留设置。'
                    if data.get('auth')=='none' or (data.get('action')=='resume' and cfg.get('station',{}).get('auth')=='none'):lines.append('开放网络未加密，请留意隐私。')
                lines.append(str(data.get('ssid') or data.get('mac') or data.get('route') or '断开连接'))
            elif page=='restore':lines.append('恢复 '+self.record['backup']['time']+' 保存的全部网络配置，包括网络密码与防火墙规则。')
            elif page=='clients':
                lines.append(('移除设备规则  ' if data['clear'] else '设备  ')+data['ip']+'  '+data['name'])
                if not data['clear']:lines.append('禁止联网  '+translate('',data['blocked'])+'    限制下载  '+(str(data['limit'])+' Mbps' if data['limit'] else '不限速'))
            else:
                old=self.model.active[page]
                if page=='security' and old['shield'] and not data['shield']:lines.append('注意，关闭入站保护会允许上级网络主动访问设备服务。')
                if page=='security' and data['remote'] and data['shield']:lines.append('网页管理将仅允许当前上级私有网段访问。')
                if page=='ap' and data['enabled'] and data['auth']=='none':lines.append('未加密热点允许附近的人直接连接。')
                if page=='ap' and data['guest']:lines.append('访客模式会启用设备隔离，主热点将暂停。')
                if page=='wan' and data['mode']=='pppoe':lines.append('拨号连接会将过大的 MTU 调整到 1492。')
                for k,v in data.items():
                    if old[k]==v:continue
                    if k=='redirects':
                        for r in old[k]+v:
                            if (r in old[k])!=(r in v):
                                lines.append(('添加' if r in v else '移除')+f" {r['proto']} {r['port']} → {r['ip']}:{r['inside']}")
                    else:lines.append(FIELDS.get(k,k)+'    '+translate(k,old[k])+'  →  '+translate(k,v))
                if password:lines.append('已输入新密码')
            def planned(x):
                self.auto_wifi=page=='station' and m6_quick_station(self.record.get('cfg',{}),data)
                def start():
                    if self.form and 'password' in self.form.widgets:self.form.widgets['password'].set_text('')
                    self.send('apply',self.start_trial,id=x['id'])
                if self.auto_wifi:
                    self.action_busy=True;self.content.set_sensitive(False)
                    def checked_start():
                        self.action_busy=False
                        if self.closed:return
                        self.content.set_sensitive(True)
                        if self.page==page and not self.pane and not self.trial:start()
                    later(350,checked_start);return
                self.dialog('应用网络更改',lines,'应用并检查',start)
            self.send('plan',planned,page=page,data=data,rev=self.record['rev'],**{'pass':password})
        def start_trial(self,result):
            if result.get('state') in ('kept','reverted'):self.end_trial(result);return
            self.trial=result['id']
            if getattr(self,'auto_wifi',False):
                self.dialog('正在连接 Wi-Fi',['通过检查后自动保存。关闭此窗口可撤销本次更改。'],'保留设置',None,'立即恢复',lambda:self.decide('cancel'),True)
                self.ok_button.hide()
            else:
                self.dialog('请确认网络是否正常',['请确认网页和常用应用仍能联网。网络检查通过后即可保留。'],'保留设置',lambda:self.decide('confirm'),'立即恢复',lambda:self.decide('cancel'),True)
            self.ok_button.set_sensitive(False)
            self.count.set_text('检查网络中…')
            self.poll()
        def decide(self,verb):
            if not self.trial:return
            tx=self.trial;self.trial=None
            self.send(verb,self.end_trial,id=tx)
        def end_trial(self,result):
            self.trial=None;self.dismiss();self.go(self.page)
            if result.get('state')=='kept':
                if not getattr(self,'auto_wifi',False):self.notify('新网络设置已保留。')
            else:self.notify('已恢复原配置。'+result.get('reason','')+'。设备重新联网可能需要片刻。')
            self.refresh()
        def poll(self):
            if self.closed or not self.trial or self.checking or not self.pane:return
            self.checking=True;tx=self.trial
            def done(out):
                self.checking=False
                if tx!=self.trial:return
                if not out or 'ok' not in out:
                    self.dismiss();self.trial=None
                    self.notify('连接中断，未确认的更改将由路由器自动恢复。请稍后刷新。')
                    return
                r=out['ok']
                if r['state'] in ('kept','reverted'):self.end_trial(r);return
                if r['state']=='restoring':
                    self.count.set_text('正在恢复原配置，请稍候…')
                    self.ok_button.set_sensitive(False);self.cancel_button.set_sensitive(False)
                    return
                self.count.set_text(str(r['left'])+' 秒后恢复  ·  '+r.get('reason','检查中'))
                if m6_keep_ready(getattr(self,'auto_wifi',False),r):
                    self.dismiss();self.decide('confirm');return
                self.ok_button.set_sensitive(r['state']=='ready' and r['left']>1)
            self.worker(lambda:request(dict(op='poll',id=tx)),done,9)
        def go(self,key):
            if self.closed or self.action_busy:return
            if self.pane:self.pane.present();return
            if key not in ('overview','check'):self.load(key);return
            self.reader+=1
            self.clear();self.page=key
            top=key=='overview'
            self.heading.set_text(PAGES[key] if top else '›   '+PAGES[key])
            self.home_button.set_visible(not top)
            self.mode.hide()
            self.status.set_no_show_all(not top);self.status.set_visible(top)
            self.refresh_button.set_visible(True)
            getattr(self,key)()
            self.finish()
            if time.monotonic()-self.last_read>4:self.refresh()

        def overview(self):
            x=self.live
            self.tiles={}
            panel=add(self.content,box('hero',12))
            add(panel,icon('router',34,'#1762ba'))
            col=add(panel,box(gap=2,v=True),True)
            lab(col,'MINIAI-S900','h2')
            gw=x.get('gateway')
            lab(col,'局域网网关   '+(gw or '未获取'),'hint')
            if gw:
                copy=button(panel,'复制地址',lambda:None,'light')
                copy.connect('clicked',lambda w:self.host.copy_value('http://'+gw+'/',w))
            self.ssh_row82()
            metrics=add(self.content,box('card graph',14))
            readings=add(metrics,box(gap=3,v=True))
            readings.set_size_request(171,-1)
            self.values=[]
            for key,color,title in [('down','#226fd9','下载'),('up','#137c70','上传')]:
                r=add(readings,box(gap=4));add(r,icon(key,16,color))
                lab(r,title,'hint')
                self.values.append((lab(r,'—','rate rate-'+key),lab(r,' ','hint')))
            self.span=lab(readings,'正在采集','minor')
            self.plot=add(metrics,G.DrawingArea(),True)
            self.plot.set_size_request(110,65);self.plot.connect('draw',self.draw_plot)
            self.update_rate()
            self.grid=add(self.content,G.Grid(column_spacing=9,row_spacing=8,column_homogeneous=True))
            ents=x.get('clients')
            items=[('wan',('上网口  '+x['ip']) if x.get('ip') else tag(x.get('carrier'),'等待获取地址','网线未连接')),
                   ('ap',tag(x.get('ap'),'已开启','未开启')),
                   ('lan',None),
                   ('clients','近期活跃  '+str(len(ents))+' 台' if ents is not None else None),
                   ('check',None),('security',None),
                   ('advanced',None),('point',None),
                   ('station',self.station_status84()),('policies',None),
                   ('tunnel',None),('utilities',None)]
            for i,(key,desc) in enumerate(items):
                bt=sty(G.Button(),'tile')
                name='网络还原点' if key=='point' else '联网设备' if key=='clients' else PAGES[key]
                bt.get_accessible().set_name(name)
                bt.connect('clicked',lambda _,k=key:self.go(k))
                self.tiles[key]=bt
                inner=box(gap=10);bt.add(inner)
                add(inner,icon(dict(point='restore',station='ap',policies='clients',tunnel='security',utilities='check').get(key,key),22,'#2a68b2'))
                txt=add(inner,box(gap=1,v=True),True)
                lab(txt,name,'name')
                txt.set_valign(G.Align.CENTER)
                if desc:
                    l=lab(txt,desc,'hint');l.set_ellipsize(Pango.EllipsizeMode.END);l.set_max_width_chars(25)
                    if key=='station':self.station_label84=(l,'')
                add(inner,icon('next',14,'#708198'))
                self.grid.attach(bt,i%2,i//2,1,1)
            self.last_compact=False
            def resize(grid,allocation):
                target=allocation.width<536
                if self.closed or target==self.last_compact or self.page!='overview' or grid is not self.grid:return
                self.last_compact=target
                def flow():
                    if self.closed or self.page!='overview' or grid is not self.grid:return
                    for i,bt in enumerate(self.tiles.values()):
                        grid.child_set_property(bt,'left-attach',0 if target else i%2)
                        grid.child_set_property(bt,'top-attach',i if target else i//2)
                GLib.idle_add(flow)
            self.grid.connect('size-allocate',resize)

    host._router_preview=Model()
    return Embedded(host)




# Additional settings stay dormant until their page is opened.
SUITE_NAV=[('accounts','user','账户'),('hardware','keyboard','输入与显示'),('battery','power','锁屏与电源'),('software','appmenu','应用和打印'),('filetypes','files','文件关联'),('folders','lan','共享与代理'),('toolkit','camera','效率与通知'),('rescue','restore','备份和恢复')]
SUITE_SEARCH=dict(battery='电源 锁屏 自动 熄屏 唤醒 显示器 Win L',accounts='密码 安全 登录 锁屏 用户 账户',hardware='键盘 鼠标 速度 滚轮 主按钮 重复 双击 数字键 时区 NTP 电源 夜间 多屏 旋转 声音 音量 麦克风',
    software='卸载 修复 已安装的应用 任务管理器 进程 大文件 启动项 打印机 打印队列 储存 存储 磁盘 清理 USB 弹出',
    filetypes='文件类型 默认应用 视频 图片 PDF WPS Word 文档 表格 PPT',
    folders='SMB 映射 网络文件夹 文件共享 代理 proxy',toolkit='录屏 截图 长截图 剪贴板 历史 勿扰 重命名 标签 分屏 通知',
    rescue='备份 恢复 初始设置 修复 入门 引导 出厂 清空 重置 还原 保留文件 网络诊断')
SUITE_FILE=HOME/'.config/s800/preferences.json'
SUITE_DEFAULT=dict(speed=0,factor=100,reverse=False,swap=False,double=400,delay=500,rate=25,num=True,
    clipkey='W-v',shotkey='A-a',clip=False,recsrc='none',region=False,zone='Asia/Shanghai',h24=True,night=0,dpms=10,layout='',layout2='',apps=[],silence=[],quiet=False,guide=False)
SUITE_VALID=dict(speed=range(-100,101),factor=range(25,301),double=range(200,901),delay=range(150,1201),rate=range(5,61),
    clipkey=['W-v','W-C-v','W-S-v'],shotkey=['A-a','C-A-a','C-S-F8'],recsrc=['none','system','mic'],zone=['Asia/Shanghai','Asia/Tokyo','Asia/Singapore','Asia/Dubai','Europe/London','Europe/Paris','America/New_York','America/Los_Angeles','UTC'],night=[0,5200,4500,3800],dpms=[0,1,2,3,5,10,15,30,60,120])
S25_AUTOS={'wechat.desktop':'微信','qq.desktop':'QQ','firefox.desktop':'Firefox','org.xfce.mousepad.desktop':'记事本','libreoffice-startcenter.desktop':'LibreOffice'}
"""Public metadata. Only named desktop apps are managed by the privileged worker."""
BUNDLES={
 "wechat": "s800-office/runtime/opt/wechat",
 "qq": "s800-office/runtime/opt/QQ",
 "wps": "s800-office/runtime/opt/kingsoft",
 "workbuddy": "workbuddy/runtime/opt/WorkBuddy",
 "chatgpt": "s800-chatgpt/runtime/usr/lib/chatgpt",
 "ding": "s800-workstation/runtime/opt/apps/com.alibabainc.dingtalk",
 "feishu": "s800-workstation/runtime/opt/bytedance",
 "wemeet": "s800-workstation/runtime/opt/wemeet",
 "localsend": "s800-workstation/runtime/opt/localsend_app",
 "baidu": "s800-workstation/runtime/opt/baidunetdisk",
 "rustdesk": "s800-workstation/runtime/usr/share/rustdesk"
}
APP54={}
def item54(key,title,group,ids,binary,match,version=''):
    APP54[key]=dict(title=title,group=group,ids=[n+'.desktop' for n in ids.split()],path=binary,match=match.split(),version=version)
item54('wechat','微信','沟通','wechat','/opt/s800-office/runtime/opt/wechat/wechat','wechat weixin','4.1.13.29')
item54('qq','QQ','沟通','qq','/opt/s800-office/runtime/opt/QQ/qq','qq','3.2.36-55723')
item54('wps','WPS Office','办公','wps-office wps-office-wps wps-office-et wps-office-wpp wps-office-pdf','/opt/s800-office/runtime/opt/kingsoft/wps-office/office6/wpsoffice','wpsoffice wps wpp et wpspdf','12.1.2.30327')
item54('workbuddy','WorkBuddy','AI 助手','workbuddy','/opt/workbuddy/runtime/opt/WorkBuddy/workbuddy','workbuddy','5.11.8')
item54('chatgpt','ChatGPT / Codex','AI 助手','chatgpt','/opt/s800-chatgpt/runtime/usr/lib/chatgpt/ChatGPT','chatgpt codex','26.1212.42035')
item54('ding','钉钉','沟通','com.alibabainc.dingtalk','/opt/s800-workstation/runtime/opt/apps/com.alibabainc.dingtalk','dingtalk com.alibabainc.dingtalk','9.0.0.261201001')
item54('feishu','飞书','沟通','bytedance-feishu','/opt/s800-workstation/runtime/opt/bytedance','feishu bytedance-feishu','8.4.23')
item54('wemeet','腾讯会议','沟通','wemeetapp','/opt/s800-workstation/runtime/opt/wemeet','wemeet wemeetapp','3.26.10.401')
item54('localsend','LocalSend','工具','localsend_app','/opt/s800-workstation/runtime/opt/localsend_app','localsend_app localsend','1.19.1')
item54('baidu','百度网盘','工具','baidunetdisk','/opt/s800-workstation/runtime/opt/baidunetdisk','baidunetdisk','4.17.7')
item54('rustdesk','RustDesk','工具','rustdesk','/opt/s800-workstation/runtime/usr/share/rustdesk/rustdesk','rustdesk','1.5.5')
item54('libreoffice','LibreOffice','办公','libreoffice-startcenter libreoffice-writer libreoffice-calc libreoffice-impress','/usr/bin/libreoffice','libreoffice soffice.bin soffice')
item54('chromium','Chromium','网络','chromium','/usr/bin/chromium','chromium chrome')
item54('firefox','Firefox','网络','firefox','/usr/bin/firefox','firefox firefox-bin')
item54('gimp','GIMP','创作','gimp','/usr/bin/gimp-3.2','gimp gimp-3.2')
item54('thunderbird','Thunderbird','办公','thunderbird','/usr/bin/thunderbird','thunderbird')
item54('pinta','Pinta','创作','com.github.PintaProject.Pinta','/usr/bin/pinta','pinta')
item54('remmina','Remmina','网络','org.remmina.Remmina','/usr/bin/remmina','remmina')
item54('keepassxc','KeePassXC','工具','org.keepassxc.KeePassXC','/usr/bin/keepassxc','keepassxc')
item54('papers','文档查看器','办公','org.gnome.Papers','/usr/bin/papers','papers')
item54('pdfarranger','PDF 编排','办公','com.github.jeromerobert.pdfarranger','/usr/bin/pdfarranger','pdfarranger')
item54('file-roller','归档管理器','工具','org.gnome.FileRoller','/usr/bin/file-roller','file-roller')
item54('simple-scan','文档扫描仪','办公','org.gnome.SimpleScan','/usr/bin/simple-scan','simple-scan')
item54('drawing','画图','创作','com.github.maoschanz.drawing','/usr/bin/drawing','drawing')
item54('gcolor3','取色器','创作','nl.hjdskes.gcolor3','/usr/bin/gcolor3','gcolor3')
item54('gnome-font-viewer','字体查看器','创作','org.gnome.font-viewer','/usr/bin/gnome-font-viewer','gnome-font-viewer')
item54('gnome-calculator','科学计算器','工具','org.gnome.Calculator','/usr/bin/gnome-calculator','gnome-calculator')
item54('baobab','磁盘用量分析器','工具','org.gnome.baobab','/usr/bin/baobab','baobab')
item54('geany','Geany 代码编辑器','创作','geany','/usr/bin/geany','geany')
item54('meld','Meld 文件对比','工具','org.gnome.Meld','/usr/bin/meld','meld')
item54('gnome-mines','扫雷','休闲','org.gnome.Mines','/usr/bin/gnome-mines','gnome-mines')
item54('gnome-sudoku','数独','休闲','org.gnome.Sudoku','/usr/bin/gnome-sudoku','gnome-sudoku')
item54('gnome-2048','2048','休闲','org.gnome.TwentyFortyEight','/usr/bin/gnome-2048','gnome-2048')
item54('gnome-taquin','数字华容道','休闲','org.gnome.Taquin','/usr/bin/gnome-taquin','gnome-taquin')
LEGACY54={'drawing':[],'gnome-font-viewer':[],'gcolor3':['libportal','libportal-gtk3'],'gnome-calculator':['libgee','gtksourceview5','mpc1']}
FRESH54={'geany','baobab','meld','gnome-mines','gnome-sudoku','gnome-2048','gnome-taquin'}


S25_AUTOS.update({v['ids'][0]:v['title'] for v in APP54.values()})
IDS54={d:k for k,r in APP54.items() for d in r['ids']}
BASE54=Path('/opt/s800-apps54')
def state54(name='inventory'):
    try:return json.loads((BASE54/(name+'.json')).read_bytes())
    except (ValueError,OSError):return {}
def msize54(n):
    return GLib.format_size(int(n))
def key54(key):
    return IDS54.get(key.removeprefix('app:'),key if key in APP54 else '')
def installed54(k,rows):
    return rows.get(k,{}).get('installed',True)
def sample54():
    out={}
    byname={v:k for k,x in APP54.items() for v in x['match']}
    for f in Path('/proc').glob('[0-9]*'):
        try:
            if f.stat().st_uid!=os.getuid():continue
            pid=int(f.name)
            if pid==os.getpid():continue
            raw=(f/'stat').read_text()
            info=raw.rsplit(')',1)[1].split()
            exe=os.readlink(f/'exe')
            key=byname.get(Path(exe).name.lower()) or byname.get(raw[raw.index('(')+1:raw.rindex(')')].lower())
            if not key and 'python' in exe:
                args=(f/'cmdline').read_bytes().split(b'\0')[:3]
                key=next((n for n in ('drawing','pdfarranger','meld') if APP54[n]['path'].encode() in args),None)
            if not key:continue
            out[pid]=(key,info[19],int(info[11])+int(info[12]),int(info[21])*os.sysconf('SC_PAGE_SIZE'))
        except (OSError,ValueError,IndexError):pass
    return out
def stats54():
    now=time.monotonic();before=sample54();time.sleep(.30);after=sample54()
    total=(time.monotonic()-now)*os.sysconf('SC_CLK_TCK')*max(1,os.cpu_count() or 1)
    result={}
    for pid,(k,birth,cpu,memory) in after.items():
        group=result.setdefault(k,[{},0,0])
        group[0][pid]=birth;group[2]+=memory
        if pid in before and before[pid][1]==birth:group[1]+=100*max(0,cpu-before[pid][2])/total
    return result
def stop54(k,ids,force):
    if k not in APP54:raise ValueError('受保护的进程')
    handles={}
    try:
        for pid in ids:
            try:handles[pid]=os.pidfd_open(pid)
            except ProcessLookupError:pass
        rows=sample54()
        for pid,handle in handles.items():
            if rows.get(pid,())[:2]!=(k,ids[pid]):continue
            try:signal.pidfd_send_signal(handle,signal.SIGKILL if force else signal.SIGTERM)
            except ProcessLookupError:pass
    finally:
        for fd in handles.values():os.close(fd)
    time.sleep(.5)
    return any(row[0]==k for row in sample54().values())
def storage54():
    thumbs=HOME/'.cache/thumbnails'
    large=[];scanned=0;cache=0
    for src in [thumbs,DESKTOP]+[HOME/d for d in ('下载','文档','视频','图片','Downloads','Documents','Videos','Pictures')]:
        if not src.is_dir() or src.resolve()!=src or not src.is_relative_to(HOME):continue
        device=src.stat().st_dev
        for base,dirs,files in os.walk(src):
            root=Path(base)
            def safe(n):
                try:return not n.startswith('.') and not (root/n).is_symlink() and (root/n).stat().st_dev==device
                except OSError:return False
            dirs[:]=[n for n in dirs if safe(n)]
            for name in files:
                scanned+=1
                if scanned>50000:return cache,sorted(large,reverse=True)[:20],True
                f=root/name
                try:
                    if f.is_symlink() or not f.is_file():continue
                    n=f.stat().st_size
                    if src==thumbs:cache+=n
                    elif n>=100*1024*1024:large.append((n,f))
                except OSError:pass
    return cache,sorted(large,reverse=True)[:20],False
def clean54():
    f=HOME/'.cache/thumbnails'
    if not f.is_dir() or f.resolve()!=f or f.stat().st_uid!=os.getuid() or os.path.ismount(f):raise ValueError('缓存位置已经改变')
    if not shutil.rmtree.avoids_symlink_attacks:raise ValueError('请从文件夹手动清理')
    shutil.rmtree(f)
def links54(k,present):
    meta=APP54[k]
    state=HOME/'.local/state/s800/launchers'/k
    apps=HOME/'.local/share/applications'
    choices=[(apps/n,state/n) for n in meta['ids']]
    for name in [meta['title'].replace('/',' · '),{'wps':'WPS Office','firefox':'Firefox 浏览器','libreoffice':'LibreOffice 办公'}.get(k)]:
        if not name:continue
        path=DESKTOP/(name+'.desktop')
        if path.is_file() and not path.is_symlink():
            source=path.read_text(errors='replace')
            if ('X-S800-Link='+k+'\n') not in source and not any(('Exec='+exe+'\n') in source for exe in {'wps':['/opt/s800-office/office wpsoffice'],'libreoffice':['/opt/s800-office/office startcenter'],'firefox':['firefox']}.get(k,[])):continue
        choices.append((path,state/('desktop-'+path.name)))
    for src,bak in choices:
        if present:src,bak=bak,src
        if src.is_file() and not src.is_symlink() and not os.path.lexists(bak):
            bak.parent.mkdir(parents=True,exist_ok=True)
            src.rename(bak)
    if k=='workbuddy':
        file=apps/'workbuddy.desktop'
        mask='[Desktop Entry]\nType=Application\nHidden=true\nX-S800-Mask=true\n'
        if not present and not os.path.lexists(file):file.write_text(mask)
        elif present and file.is_file() and file.read_text()==mask:
            file.unlink()
            if (state/file.name).is_file():(state/file.name).rename(file)
def app_data_policy85():
    """User-owned application profiles only. No paths supplied by an app or a manifest."""
    import os
    import re
    import shutil
    import stat
    from pathlib import Path

    # Relative names under the current user's home, never wildcards. In particular
    # do not delete the shared S800 runtime, user documents, databases saved by
    # KeePassXC or the photo library. Unknown applications cannot request removal.
    PROFILES = {
        'wechat': ('.local/share/s800-office/wechat',),
        'qq': ('.local/share/s800-office/qq',),
        'wps': ('.local/share/s800-office/kingsoft',),
        'workbuddy': ('.local/share/workbuddy-desktop/home',),
        'chatgpt': ('.local/share/s800-chatgpt/home',),
        'google-chrome': ('.local/share/tsingwin-google-chrome',),
        'libreoffice': ('.config/libreoffice', '.cache/libreoffice'),
        'firefox': ('.mozilla/firefox', '.cache/mozilla/firefox', '.config/mozilla/firefox'),
        'thunderbird': ('.thunderbird', '.cache/thunderbird'),
        'gimp': ('.config/GIMP','.cache/gimp'),
        'pinta': ('.config/Pinta','.cache/Pinta'),
        'remmina': ('.config/remmina','.cache/remmina','.local/share/remmina'),
        'keepassxc': ('.config/keepassxc','.cache/keepassxc'),
        'simple-scan': ('.cache/simple-scan','.local/share/simple-scan'),
        'papers': ('.config/papers','.cache/papers','.local/share/papers'),
        'file-roller': ('.config/file-roller','.cache/file-roller'),
        'pdfarranger': ('.config/pdfarranger','.cache/pdfarranger'),
        'drawing': ('.config/drawing','.cache/drawing'),
        'gcolor3': ('.config/gcolor3',),
        'gnome-font-viewer': ('.cache/gnome-font-viewer',),
        'gnome-calculator': ('.local/share/gnome-calculator','.cache/gnome-calculator'),
        'chromium': ('.config/chromium','.cache/chromium'),
        'calc': ('.config/galculator',),
        'mousepad': ('.config/Mousepad',),
        'ristretto': ('.config/ristretto',),
        'terminal': ('.config/foot',),
    }
    for key, name in [('wemeet','wemeet'),('ding','ding'),('feishu','feishu'),
                      ('baidu','netdisk'),('rustdesk','rustdesk'),('localsend','localsend')]:
        PROFILES[key]=('.local/share/s800-workstation/'+name,)
    ALIASES={'s800-'+k:k for k in PROFILES}
    ALIASES.update({'s800-codex':'chatgpt','s800-netdisk':'baidu','s800-scan':'simple-scan',
                    's800-archive':'file-roller','localsend-s800':'localsend',
                    'google-chrome':'google-chrome'})

    def warning(key):
        if key in ('wechat','qq','ding','feishu','wemeet'):
            return '将删除本机聊天记录、登录信息、设置和缓存，无法恢复。'
        if key=='thunderbird':
            return '将删除本机邮件、账户、设置和缓存，无法恢复。'
        if key in ('firefox','chromium','google-chrome'):
            return '将删除本机书签、密码、浏览记录和设置，无法恢复。'
        return '将删除本机登录信息、设置、缓存等应用数据，无法恢复。'

    def _mounts():
        for entry in Path('/proc/self/mountinfo').read_text(errors='surrogateescape').splitlines():
            yield Path(re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),entry.split()[4]))

    def _check_idle(key, paths):
        # Isolated launchers bind a profile into the child namespace. For native
        # clients also check for their process names before removing a profile.
        match={'firefox':('firefox','firefox-bin'),'libreoffice':('soffice','soffice.bin'),
               'gimp':('gimp','gimp-3.2'),'chromium':('chrome','chromium'),
               'simple-scan':('simple-scan',),'gnome-calculator':('gnome-calculato',)}
        names=match.get(key,(key,))
        items={os.fsencode(p) for p in paths}
        for node in Path('/proc').glob('[0-9]*'):
            try:
                if node.stat().st_uid!=os.getuid():continue
                name=(node/'comm').read_text(errors='ignore').strip().lower()
                if name in ('bwrap','xdg-dbus-proxy'):
                    if items.intersection((node/'cmdline').read_bytes().split(b'\0')):
                        raise ValueError('请先完全退出应用，再清理数据')
                elif name in names and key not in ('wechat','qq','wps','workbuddy','chatgpt','ding','wemeet','feishu','baidu','rustdesk','localsend'):
                    raise ValueError('请先完全退出应用，再清理数据')
            except (FileNotFoundError,ProcessLookupError):continue

    def plan(key):
        home=Path.home()
        uid=os.getuid()
        if (key not in PROFILES or uid!=1000 or uid!=os.geteuid() or home.resolve()!=home
                or home.stat().st_uid!=uid or not shutil.rmtree.avoids_symlink_attacks):
            raise ValueError('无法安全清理应用数据')
        mounts=list(_mounts())
        roots=[home/name for name in PROFILES[key]]
        _check_idle(key,roots)
        result=[]
        for p in roots:
            # Check each component, including broken symlinks. Even a link owned
            # by this user must never redirect a cleanup into their Documents.
            parent=home
            for name in p.relative_to(home).parts:
                parent=parent/name
                try:st=parent.lstat()
                except FileNotFoundError:break
                if (not stat.S_ISDIR(st.st_mode) or st.st_uid!=uid or parent.resolve()!=parent
                    or st.st_mode & 0o022 or (parent!=home/'.local/share' and parent in mounts)):
                    raise ValueError('应用数据位置异常，未清理')
            else:
                if any(m.is_relative_to(p) for m in mounts):raise ValueError('数据目录包含挂载点，未清理')
                result.append((p,st.st_dev,st.st_ino))
        return tuple(result)

    def clear(key, expected):
        # The uninstall must have committed first. Refuse a newly-created or
        # redirected profile. Delete through a pinned parent directory descriptor.
        if expected!=plan(key):raise ValueError('应用数据已变化，未清理')
        for p,dev,ino in expected:
            fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try:
                st=os.stat(p.name,dir_fd=fd,follow_symlinks=False)
                if (Path('/proc/self/fd',str(fd)).resolve()!=p.parent or
                    (st.st_dev,st.st_ino)!=(dev,ino) or not stat.S_ISDIR(st.st_mode)):
                    raise ValueError('应用数据已变化，未清理')
                # WorkBuddy exposes its generated documents through ~/WorkBuddy.
                # Keep the output directory and any private copies of user folders.
                keep={'桌面','文档','下载','图片','视频','音乐','公共','模板',
                      'Desktop','Documents','Downloads','Pictures','Videos','Music','Public','Templates'}
                if key=='workbuddy':keep.add('WorkBuddy')
                folder=os.open(p.name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                try:
                    s=os.fstat(folder)
                    if (s.st_dev,s.st_ino)!=(dev,ino):raise ValueError('应用数据已变化，未清理')
                    retained=False
                    for name in os.listdir(folder):
                        t=os.stat(name,dir_fd=folder,follow_symlinks=False)
                        if stat.S_ISDIR(t.st_mode):
                            if name in keep:
                                child=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=folder)
                                try:
                                    if os.listdir(child):
                                        retained=True
                                        continue
                                finally:os.close(child)
                            shutil.rmtree(name,dir_fd=folder)
                        else:os.unlink(name,dir_fd=folder)
                finally:os.close(folder)
                if not retained:os.rmdir(p.name,dir_fd=fd)
            finally:os.close(fd)

    def shared(key):
        base=Path.home()/'.local/share/miniai-store'
        return any((base/i/'active').is_symlink() for i,k in ALIASES.items() if k==key)
    return PROFILES,warning,plan,clear,shared

class Apps54:
    tab54='已安装'
    busy54=''
    last54=''
    def manage73(self,action,parameter):
        if not parameter or self.wizard63 or self.opened in ('welcome','standby') or getattr(self,'dispatching',False):return
        verb,_,key=parameter.get_string().partition(':')
        if verb not in ('add','del') or key not in APP54 or key=='chromium':return
        if self.present_modal():return
        if self.busy54:return notice('正在处理',self.busy54)
        info=state54().get(key,{})
        if not info.get('managed') or bool(info.get('installed'))!=(verb=='del'):
            notice('应用状态已改变','请刷新应用列表')
            return
        self.hide()
        self.switch54('已安装',key if verb=='del' else '')
        # No operation is issued until the user accepts this desktop's own dialog.
        if self.settings and self.pref_mode=='software':self.confirm54(key,verb)
    def remove_store73(self,ident):
        if not re.fullmatch('[a-z0-9][a-z0-9-]{0,63}',ident):return
        try:
            sp.Popen(['/usr/bin/python3','-IB','/opt/miniai-store/client.py','--uninstall',ident],
                     cwd=HOME,stdin=DEVNULL,stdout=DEVNULL,stderr=DEVNULL,start_new_session=True)
        except OSError:notice('暂时无法打开商店')
    def switch54(self,tab,k=''):
        if self.present_modal():return
        self.last54=""
        self.tab54=tab if tab in ('启动项','进程','存储','打印机') else '已安装'
        self.detail54=k
        # Reusing the window must still rebuild a requested subpage or detail.
        self.show_settings('software',refresh=True)
    def graphic54(self,k):
        a=self.s25_app(APP54[k]['ids'][0])
        if a and a.get_icon():return icon(a.get_icon(),32)
        art=BASE54/(k+'.svg')
        if art.is_file():return icon(Gio.FileIcon.new(Gio.File.new_for_path(str(art))),32)
        return icon('appmenu',30)
    def location54(self,k):
        self.hide()
        p=Path(APP54[k]['path'])
        if p.exists():self.folder84(p,locate=True)
        else:notice('程序文件暂不可用','请检查应用的安装状态')
    def shortcut54(self,k):
        self.hide()
        meta=APP54[k]
        a=self.s25_app(meta['ids'][0])
        if not a:return notice('无法创建快捷方式','没有找到程序入口')
        dest=DESKTOP/(meta['title'].replace('/',' · ')+'.desktop')
        try:
            data=Path(a.get_filename()).read_text()
            data=data.replace('[Desktop Entry]','[Desktop Entry]\nX-S800-Link='+k,1)
            with dest.open('x') as file:file.write(data)
            dest.chmod(0o755)
            run('gio','set',str(dest),'metadata::trusted','true')
            notice('已发送到桌面',meta['title'])
        except FileExistsError:notice('桌面已有同名项目','已保留原文件')
        except OSError:notice('创建失败','请检查桌面文件夹')
    def menu54(self,key,actions):
        k=key54(key)
        if not k:return
        def choose(op):
            self.hide()
            self.switch54('已安装',k)
            if op:later(120,self.confirm54,k,op)
        actions.extend([None,('files','打开文件所在位置',lambda:self.location54(k)),('desktop','发送到桌面',lambda:self.shortcut54(k)),('settings','管理应用',lambda:choose(''))])
        if state54().get(k,{}).get('managed'):
            actions.append(('settings','以管理员身份修复',lambda:choose('repair')))
            actions.append(('appmenu','卸载',lambda:choose('del')))
    def clear54(self,k):
        ids=APP54[k]['ids']
        self.s25_change(apps=[d for d in self.s25_get('apps') if d not in ids])
        for p in ['pinned','startPins']:self.cfg[p]=[item for item in self.cfg[p] if key54(item)!=k]
        self.save(refresh=True)
    def reset54(self,k):
        if k in ('geany','gcolor3','meld'):
            if any(r[0]==k for r in sample54().values()):return notice('请先退出应用')
            cfg=HOME/'.config'/k
            if cfg.is_dir() and cfg.resolve()==cfg:
                dst=HOME/'.local/state/s800/resets'/(k+'-'+str(time.time_ns()))
                dst.parent.mkdir(parents=True,exist_ok=True);cfg.rename(dst)
        self.clear54(k);notice('已重置桌面偏好',APP54[k]['title'])
        self.switch54('已安装',k)
    def uninstall85(self,k,name):
        if self.present_modal():return
        profiles,warn,_,_,shared=app_data_policy85()
        allowed=k in profiles and not shared(k)
        dlg=Gtk.Dialog(title='卸载 '+name,transient_for=self.settings,modal=True,destroy_with_parent=True)
        dlg.set_decorated(False)
        panel=pack(dlg.get_content_area(),box('hubdialog',v=True,gap=12))
        pack(panel,label('卸载 '+name+'？','hubtitle'))
        keep=Gtk.CheckButton.new_with_label('保留应用数据')
        keep.set_active(True)
        if allowed:pack(panel,keep)
        actions=pack(panel,box(gap=9))
        end(actions,btn('卸载',lambda:dlg.response(Gtk.ResponseType.OK),'primary'))
        cancel=end(actions,btn('取消',dlg.destroy,'secondary'))
        def answer(d,result):
            erase=allowed and not keep.get_active()
            d.destroy()
            if result!=Gtk.ResponseType.OK:return
            if not erase:return self.request54(k,'del')
            self.hub_confirm('同时删除「'+name+'」的应用数据？',warn(k),
                             lambda:self.request54(k,'del',True),'卸载并删除数据')
        dlg.connect('response',answer)
        dlg.show_all()
        cancel.grab_focus()

    def confirm54(self,k,op):
        if self.busy54:return notice('正在处理',self.busy54)
        name=APP54[k]['title']
        if op=='del':return self.uninstall85(k,name)
        msg={'add':('安装','确认安装此应用？'),
             'upgrade':('更新','请先保存并关闭应用。更新前将检查版本、签名和依赖。'),

             'repair':('修复','请先退出应用。修复将保留个人设置。'),
             'reset':('重置','取消开始菜单和任务栏固定，关闭自动启动。'+('将原设置移入本机备份。' if k in ('geany','gcolor3','meld') else '保留应用内部设置。'))}[op]
        self.hub_confirm(msg[0]+' '+name,msg[1],lambda:self.reset54(k) if op=='reset' else self.request54(k,op),msg[0])
    def request54(self,k,op,erase=False):
        if self.busy54:return
        self.busy54='正在'+{'add':'安装','repair':'修复','upgrade':'更新','del':'卸载','refresh':'检查更新'}[op]+(' '+APP54[k]['title'] if op!='refresh' else '')+'…'
        self.last54=''
        if self.settings and self.pref_mode=='software':self.goto('software')
        def worker():
            try:
                if erase:
                    _,_,plan,clear,shared=app_data_policy85()
                    if op!='del' or shared(k):return False,'其他版本仍在使用应用数据'
                    try:targets=plan(k)
                    except (ValueError,OSError,RuntimeError) as failure:return False,str(failure)
                r=s25_rpc('apps54',name=k,verb=op)
                if 'error' in r:return False,r['error']
                for i in range(1800):
                    job=state54('job')
                    if job.get('ticket')==r['ticket'] and job['status']!='running':
                        if erase and job['status']=='ok':
                            try:
                                if (job.get('name')!=k or job.get('op')!='del' or shared(k) or
                                    state54().get(k,{}).get('installed') is not False):
                                    raise ValueError('状态已变化')
                                clear(k,targets)
                            except (ValueError,OSError,RuntimeError):return True,'已卸载，应用数据未完全清理'
                            return True,'已卸载并清理应用数据'
                        return job['status']=='ok',job['text']
                    time.sleep(.35)
                return False,'操作仍在后台，请稍后刷新'
            except Exception:return False,'应用服务连接失败，请稍后刷新'
        def finish(value):
            ok,text=value;self.busy54='';self.last54=text
            if ok and op in ('add','del','upgrade','repair'):
                try:
                    if op in ('del','add'):links54(k,op=='add')
                    self.load_apps()
                    if op=='del':
                        self.clear54(k)
                        if getattr(self,'detail54','')==k:self.detail54=''
                    else:self.invalidate_start()
                except Exception:self.last54=text+'，请刷新桌面图标'
            if self.settings and self.pref_mode=='software':self.goto('software')
            else:notice('应用管理',self.last54);self.last54=''
        self.s25_job('应用管理',worker,finish)

    def appdetail54(self,k,info):
        meta=APP54[k]
        b=self.s25_group('应用信息')
        controls=box(gap=7)
        pack(controls,self.s25_button('打开',lambda:self.s25_open(meta['ids'][0])))
        if info['managed']:pack(controls,self.s25_button('卸载',lambda:self.confirm54(k,'del')))
        self.s25_row(b,self.graphic54(k),meta['title'],info['version']+'  ·  '+msize54(info['bytes']),controls)
        self.s25_row(b,'files','程序位置',meta['path'],self.s25_button('打开位置',lambda:self.location54(k)))
        self.s25_row(b,'desktop','桌面快捷方式',None,self.s25_button('发送到桌面',lambda:self.shortcut54(k)))
        if not info['managed']:return
        b=self.s25_group('维护')
        for op,title in [('repair','修复'),('reset','重置桌面偏好')]:
            self.s25_row(b,'settings' if op!='del' else 'appmenu',title,None,self.s25_button(title,lambda o=op:self.confirm54(k,o)))
    def installed_list71(self,rows):
        bar=pack(self.detail,box(gap=9))
        query=pack(bar,Gtk.SearchEntry(placeholder_text='搜索应用'),True)
        query.set_width_chars(10)
        opts=['全部分类']+sorted({x['group'] for x in APP54.values()})
        categories=pack(bar,self.combo([(x,x) for x in opts],opts[0],lambda _:draw()))
        sort=pack(bar,self.combo([('name','按名称'),('size','按大小')],'name',lambda _:draw()))
        counter=pack(self.detail,label('','muted'))
        main=pack(self.detail,box('optionbg',v=True,gap=1))
        def draw(*_):
            term=query.get_text().casefold().strip()
            category=categories.get_active_id()
            mode=sort.get_active_id()
            result=[]
            for k,v in APP54.items():
                info=rows.get(k)
                if not info or not info['installed']:continue
                if category!=opts[0] and category!=v['group']:continue
                if term not in (' '.join([k,v['title'],v['group']]+v['ids'])).casefold():continue
                result.append(k)
            result.sort(key=lambda k:(-rows[k]['bytes'] if mode=='size' else 0,APP54[k]['title'].casefold()))
            clear(main)
            others=[(k,d) for k,d in self.apps.items() if category==opts[0] and k.startswith('app:') and not key54(k) and term in (k+' '+d[0]).casefold()]
            counter.set_text(str(len(result)+len(others))+' 个应用')
            if not result and not others:self.s25_row(main,'appmenu','没有匹配的应用',None)
            for k in result:
                v=APP54[k];info=rows[k];bar=box(gap=7)
                detail=v['group']+'  ·  '+info['version']+'  ·  '+msize54(info['bytes'])
                pack(bar,self.s25_button('打开',lambda n=k:self.s25_open(APP54[n]['ids'][0])))
                pack(bar,self.s25_button('管理',lambda n=k:self.switch54('已安装',n)))
                if info['managed']:pack(bar,self.s25_button('卸载',lambda n=k:self.confirm54(n,'del')))
                self.s25_row(main,self.graphic54(k),v['title'],detail,bar)
            if others:self.hub_title(main,'其他应用与系统组件')
            for k,d in others:
                bar=box(gap=7)
                pack(bar,self.s25_button('打开',lambda n=k:self.launch(n)))
                match=re.fullmatch(r'app:miniai-([a-z0-9][a-z0-9-]{0,63})[.]desktop',k)
                if match and d[2].get_string('Exec')=='/usr/bin/python3 -IB /opt/miniai-store/engine.py launch '+match[1]:
                    pack(bar,self.s25_button('卸载',lambda ident=match[1]:self.remove_store73(ident)))
                self.s25_row(main,d[1],d[0],None,bar)
            main.show_all()
        query.connect('search-changed',draw)
        draw()
    def startup54(self,rows):
        def toggle(d,on):
            val=set(self.s25_get('apps'))
            if on:val.add(d)
            else:val.discard(d)
            self.s25_change(apps=sorted(val))
        b=self.s25_group('登录时启动')
        for d,title in sorted(S25_AUTOS.items(),key=lambda item:(item[0] not in self.s25_get('apps'),item[1].lower())):
            k=IDS54.get(d,'')
            if not installed54(k,rows) or not self.s25_app(d):continue
            size=rows.get(k,{}).get('bytes',0)
            risk='较高' if size>300*1024**2 else '中等' if size>60*1024**2 else '较低'
            self.s25_row(b,self.graphic54(k) if k else 'notes',title,'启动影响预估  ·  '+risk+'（按应用大小）',self.s25_switch(d in self.s25_get('apps'),lambda on,n=d:toggle(n,on)))
    def processes54(self):
        b=self.s25_group('运行中的应用')
        def stop(k,ids,force):
            title='强制结束' if force else '结束任务'
            def completed(alive):
                notice(title,'仍有进程在运行，请先确认保存提示' if alive else '应用已经退出')
                if self.settings and self.pref_mode=='software' and self.tab54=='进程':self.goto('software')
            self.hub_confirm(title+' · '+APP54[k]['title'],'此应用的所有窗口都将关闭，未保存的内容可能丢失。',lambda:self.s25_job(title,lambda:stop54(k,ids,force),completed),title)
        def show(entries):
            if self.presenting54():return
            clear(b)
            for k,(pids,percent,mem) in sorted(entries.items(),key=lambda pair:-pair[1][2]):
                bar=box(gap=6)
                for force,title in [(False,'结束任务'),(True,'强制结束')]:
                    pack(bar,self.s25_button(title,lambda n=k,p=pids,f=force:stop(n,p,f)))
                self.s25_row(b,self.graphic54(k),APP54[k]['title']+' ('+str(len(pids))+')','CPU %.1f%%  ·  内存 %s'%(percent,msize54(mem)),bar)
            if not entries:self.s25_row(b,'taskmgr','暂无目录应用在运行',None)
            b.show_all()
        def poll():
            if not self.settings or not b.get_parent():return False
            if self.settings.get_visible() and not self.presenting54():self.s25_job('进程采样',stats54,show,b)
            return True
        self.s25_row(b,'taskmgr','正在读取进程…',None)
        poll();GLib.timeout_add(3000,poll)
        self.hub_title(self.detail,'运行中的应用',self.s25_button('全部进程',lambda:self.launch('taskmgr')))
    def presenting54(self):
        return any(x.get_modal() and x.get_visible() for x in Gtk.Window.list_toplevels())
    def space54(self,rows):
        b=self.s25_group('本机存储')
        total,used,free=shutil.disk_usage(HOME)
        self.s25_row(b,'disk','可用 '+msize54(free),'总容量 '+msize54(total),self.s25_button('刷新',lambda:self.goto('software')))
        meter=pack(b,Gtk.ProgressBar(fraction=used/total))
        meter.set_margin_start(15);meter.set_margin_end(15)
        top=sorted([k for k in rows if rows[k]['installed']],key=lambda k:-rows[k]['bytes'])
        self.hub_title(self.detail,'应用占用  ·  '+msize54(sum(rows[k]['bytes'] for k in top)),self.s25_button('查看全部',lambda:self.switch54('已安装')))
        t=pack(self.detail,box('optionbg',v=True))
        for k in top[:3]:
            self.s25_row(t,self.graphic54(k),APP54[k]['title'],msize54(rows[k]['bytes']),self.s25_button('管理',lambda n=k:self.switch54('存储',n)))
        cache=self.s25_group('临时文件与大文件')
        self.s25_row(cache,'disk','正在分析…',None)
        def show(result):
            size,files,limited=result
            clear(cache)
            def purge():
                self.s25_job('清理缩略图',clean54,lambda _:self.goto('software') if self.settings and self.pref_mode=='software' else notice('缩略图已清理'))
            btn1=self.s25_button('清理',lambda:self.hub_confirm('清理缩略图','只清除可重新生成的预览缓存，原文件会保留。',purge,'清理'))
            btn1.set_sensitive(bool(size))
            self.s25_row(cache,'disk','缩略图缓存',msize54(size),btn1)
            self.hub_title(cache,'大文件  ·  100 MB 以上，最多 20 项'+('  ·  已扫描 5 万项' if limited else ''))
            if not files:self.s25_row(cache,'files','没有发现大文件',None)
            for size,path in files:
                self.s25_row(cache,'files',path.name,msize54(size)+'  ·  '+path.parent.name,self.s25_button('打开位置',lambda f=path:self.folder84(f,locate=True)))
            cache.show_all()
        self.s25_job('存储分析',storage54,show,cache)
    def s25_software(self):
        tab=self.tab54
        rows=state54()
        k=getattr(self,'detail54','')
        if k and not rows.get(k,{}).get('installed'):self.detail54=k=''
        detail=self.busy54 or self.last54
        title=APP54[k]['title'] if k else {'已安装':'已安装的应用','进程':'任务管理器','存储':'存储管理','打印机':'打印机和设备'}.get(tab,tab)
        action=self.s25_button('返回列表',lambda:self.switch54(tab)) if k else None
        if action:action.set_sensitive(not self.busy54 or bool(k))
        symbol={'进程':'taskmgr','存储':'disk','启动项':'start'}.get(tab,'appmenu')
        self.hub_intro(symbol,title,detail or None,action)
        if self.busy54:
            meter=pack(self.detail,Gtk.ProgressBar())
            GLib.timeout_add(130,lambda:bool(meter.get_parent()) and not meter.pulse())
        bar=pack(self.detail,box(gap=5))
        for name in ('已安装','启动项','进程','存储','打印机'):
            pack(bar,btn(name,lambda n=name:self.switch54(n),'primary' if name==tab else 'secondary'),True)
        if k:return self.appdetail54(k,rows[k])
        if tab=='打印机':return self.s54_devices()
        if tab=='存储':return self.space54(rows)
        if tab=='进程':return self.processes54()
        if not rows:return self.s25_row(self.s25_group('应用管理'),'appmenu','本机目录尚未就绪','请检查应用服务')
        if tab=='启动项':return self.startup54(rows)
        self.installed_list71(rows)

def suited(data):
    out={}
    if not isinstance(data,dict):raise ValueError()
    for k,base in SUITE_DEFAULT.items():
        val=data.get(k,base)
        if type(val)!=type(base) or (k in SUITE_VALID and val not in SUITE_VALID[k]):raise ValueError(k)
        if k=='apps' and not all(x in S25_AUTOS for x in val):raise ValueError(k)
        if k=='silence' and not all(re.fullmatch(r'[\w .-]{1,42}',x) for x in val):raise ValueError(k)
        if k in ('layout','layout2') and val and not re.fullmatch(r'[\w.-]{1,40}:(normal|90|180|270):-?\d{1,5}:-?\d{1,5}',val):raise ValueError(k)
        out[k]=val
    return out
def s25_rpc(op,**fields):
    if TEST:raise ValueError('独立桌面不操作正式设备')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
        c.settimeout(45);c.connect('/opt/s800-net/control.sock')
        c.sendall(json.dumps(dict(op=op,**fields)).encode()+b'\n')
        v=json.loads(c.makefile('rb').readline(131072))
        if 'ok' not in v:raise ValueError(v.get('error','服务繁忙'))
        return v['ok']
def s25_exec(*args,seconds=7):
    return sp.check_output(args,stdin=DEVNULL,stderr=DEVNULL,timeout=seconds).decode().strip()

def s25_attr(t,n,v):
    import struct
    a,b=n.encode(),v.encode()
    return bytes([t])+struct.pack('>H',len(a))+a+struct.pack('>H',len(b))+b
def s25_printer_probe(addr,port=631,resource='/ipp/print'):
    import http.client,ipaddress
    addr=str(ipaddress.IPv4Address(addr))
    if not addr.startswith(('192.168.','10.')) and not ipaddress.IPv4Address(addr) in ipaddress.IPv4Network('172.16.0.0/12') and addr!='127.0.0.1':raise ValueError('请输入局域网中的 IPv4 地址')
    u='ipp://'+addr+':'+str(port)+resource
    fields=['printer-make-and-model','printer-state','printer-is-accepting-jobs','document-format-supported','media-default','printer-uri-supported','ipp-versions-supported','color-supported','sides-supported','printer-state-reasons','media-ready','urf-supported','media-supported']
    b=b'\x01\x01\x00\x0b\x00\x00\x00\x01\x01'+s25_attr(71,'attributes-charset','utf-8')+s25_attr(72,'attributes-natural-language','en')+s25_attr(69,'printer-uri',u)
    for i,k in enumerate(fields):b+=s25_attr(68,'requested-attributes' if not i else '',k)
    c=http.client.HTTPConnection(addr,port,timeout=4)
    try:
        c.request('POST',resource,b+b'\x03',{'Content-Type':'application/ipp'})
        r=c.getresponse();v=r.read(262144)
        if r.status!=200 or len(v)<9 or v[2]!=0 or v[4:8]!=b'\0\0\0\1':raise ValueError('设备未返回有效的 IPP 信息')
    finally:c.close()
    i=8;name='';out={}
    while i<len(v):
        tag=v[i];i+=1
        if tag==3:break
        if tag<=15:continue
        n=int.from_bytes(v[i:i+2],'big');i+=2
        if n:name=v[i:i+n].decode('ascii','replace')
        i+=n;m=int.from_bytes(v[i:i+2],'big');i+=2
        raw=v[i:i+m];i+=m
        if name in fields:out.setdefault(name,[]).append(int.from_bytes(raw,'big') if tag in (33,34,35) else raw.decode('utf8','replace')[:120])
    if 'printer-make-and-model' not in out:raise ValueError('未检测到打印机型号')
    return u,out
class Suite25:
    s25_cfg=None
    s25_blank=None
    s25_sun=None
    s25_rec=None
    s25_watcher=None
    s25_clips=[]
    s25_pending={}
    s25_orientation=None
    def s25_get(self,k):
        if self.s25_cfg is None:
            try:self.s25_cfg=suited(json.loads(SUITE_FILE.read_bytes()))
            except Exception:self.s25_cfg=suited({})
        return self.s25_cfg[k]
    def s25_change(self,**delta):
        self.s25_get('speed')
        nxt=suited({**self.s25_cfg,**delta})
        update_file(SUITE_FILE,json.dumps(nxt,ensure_ascii=False,indent=2))
        self.s25_cfg=nxt
    def s25_set(self,k,v):
        self.s25_change(**{k:v})
        if k in ('speed','factor','reverse','swap','double','delay','rate','num','clipkey','shotkey'):
            self.s25_debounce('devices',self.s25_input)
        elif k=='night':self.s25_night()
        elif k=='dpms':self.s25_energy()
        elif k in ('zone','h24'):self.clock()
        elif k=='clip':self.s25_watch()
        elif k in ('quiet','silence'):self.s25_notify()
    def s25_debounce(self,key,fn):
        prev=self.s25_pending.pop(key,None)
        if prev:GLib.source_remove(prev)
        def finish():
            self.s25_pending.pop(key,None);fn()
        self.s25_pending[key]=later(185,finish)
    def s25_job(self,ticket,fn,done=None,guard=None):
        if not hasattr(self,'s25_work'):self.s25_work=set()
        item=(ticket,id(guard)) if guard is not None else (ticket,0)
        if item in self.s25_work:return
        self.s25_work.add(item)
        def finish(v,err):
            self.s25_work.discard(item)
            if guard is not None and (not self.settings or not guard.get_parent()):return False
            if err:notice(ticket,err)
            elif done:done(v)
            else:notice(ticket,'操作完成')
            return False
        def job():
            try:result=fn()
            except Exception as exc:
                msg=str(exc) if type(exc)==ValueError and re.fullmatch(r'[^\\\n]{1,72}',str(exc)) and re.search('[一-龟]',str(exc)) else '操作未完成，请检查设备或连接后重试'
                GLib.idle_add(finish,None,msg)
            else:GLib.idle_add(finish,result,None)
        threading.Thread(target=job,daemon=True).start()
    def s25_group(self,title):
        self.hub_title(self.detail,title)
        return pack(self.detail,box('optionbg',v=True,gap=2))
    def s25_row(self,b,image,title,info,widget=None):
        return self.hub_line(b,image,title,info,widget)
    def s25_button(self,txt,fn):return btn(txt,fn,'secondary')
    def s25_switch(self,value,cb):
        x=Gtk.Switch(active=value);x.connect('notify::active',lambda w,_:cb(w.get_active()));return x
    def s25_check(self,key):return self.s25_switch(self.s25_get(key),lambda v:self.s25_set(key,v))
    def s25_choice(self,key,items):
        return self.combo(items,self.s25_get(key),lambda x:self.s25_set(key,type(SUITE_DEFAULT[key])(x)))
    def s25_range(self,key,lo,hi,step,cb=None,value=None):
        x=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,lo,hi,step)
        x.set_digits(0);x.set_value_pos(Gtk.PositionType.RIGHT);x.set_size_request(176,-1)
        x.set_value(self.s25_get(key) if value is None else value)
        def change(w):
            v=int(w.get_value())
            self.s25_debounce('slider'+key,lambda:cb(v) if cb else self.s25_set(key,v))
        x.connect('value-changed',change)
        return x
    def s25_prompt(self,title,items,fn,action='保存'):
        if self.present_modal():return
        d=Gtk.Dialog(title=title,transient_for=self.settings,modal=True,destroy_with_parent=True)
        d.set_decorated(False);c=pack(d.get_content_area(),box('hubdialog',v=True,gap=10))
        pack(c,label(title,'hubtitle'));fields=[]
        for heading,initial,hint in items:
            pack(c,label(heading,'muted'));w=pack(c,Gtk.Entry());w.set_width_chars(34)
            w.set_placeholder_text(hint);w.set_text(initial);fields.append(w)
        error=pack(c,label('','muted'));row=pack(c,box(gap=7))
        def save(*_):
            try:fn(*(w.get_text().strip() for w in fields))
            except (ValueError,TypeError):error.set_text('请检查输入的格式和范围');return
            d.destroy()
        end(row,btn(action,save,'primary'));end(row,self.s25_button('取消',d.destroy))
        fields[-1].connect('activate',save);d.show_all();fields[0].grab_focus()
    def suite_page(self,page):
        getattr(self,'s25_'+page)()
    def s25_init(self):
        self.s25_get('speed')
        for cb in (self.s25_input,self.s25_watch,self.s25_night,self.s25_energy):
            try:cb()
            except Exception:logging.exception('S800 settings')
        if self.s25_get('quiet'):later(900,self.s25_notify)
        if self.s25_get('layout'):later(2700,self.s25_layout)
        once=RUN/'s800-autolaunch'
        if not TEST and not once.exists():
            update_file(once,'1')
            for i,app in enumerate(self.s25_get('apps')):
                if installed54(key54(app),state54()):later(3100+1400*i,self.s25_open,app)
    def s25_stop(self):
        if self.s25_rec and self.s25_rec.poll() is None:self.s25_rec.send_signal(signal.SIGINT)
        for p in [self.s25_sun,self.s25_watcher]:
            if p and p.poll() is None:p.terminate()
        if self.s25_blank:self.s25_blank.close();run('wlopm','--on','*')

    def s25_input(self):
        import xml.etree.ElementTree as ET
        p=HOME/'.config/labwc/rc.xml'
        if not p.is_file() or p.is_symlink() or (not TEST and not Path('/opt/s800-net/enable25').exists()):return
        raw=p.read_bytes()
        if len(raw)>512000:return
        root=ET.fromstring(raw)
        g=self.s25_get
        def child(parent,key):
            old=parent.find(key)
            return old if old is not None else ET.SubElement(parent,key)
        lib=child(root,'libinput')
        mouse=lib.find("device[@category='non-touch']")
        if mouse is None:mouse=ET.SubElement(lib,'device',category='non-touch')
        for prop,val in dict(pointerSpeed=g('speed')/100,scrollFactor=g('factor')/100,naturalScroll=g('reverse'),leftHanded=g('swap')).items():
            child(mouse,prop).text=str(val).lower()
        child(child(root,'mouse'),'doubleClickTime').text=str(g('double'))
        kb=child(root,'keyboard')
        for prop,val in dict(repeatRate=g('rate'),repeatDelay=g('delay'),numlock='on' if g('num') else 'off').items():child(kb,prop).text=str(val)
        prefix='gdbus call --session --dest local.m6.Desktop --object-path /local/m6/Desktop --method org.gtk.Actions.Activate '
        for key,command in [(g('clipkey'),prefix+"clipdesk '[]' '{}'"),('W-S-r',prefix+"recorddesk '[]' '{}'"),(g('shotkey'),'/opt/s800-desktop-v11/shortcut snip')]:
            items=kb.findall('keybind')
            existing=next((a for a in items if any(command==v.get('command') for v in a.findall('action')) and a.get('key')!='W-S-s'),None)
            if any(a is not existing and a.get('key','').lower()==key.lower() for a in items):
                notice('快捷键冲突',key);continue
            if existing is None:
                existing=ET.SubElement(kb,'keybind')
                ET.SubElement(existing,'action',name='Execute',command=command)
            existing.set('key',key)
        ET.indent(root)
        text=ET.tostring(root,encoding='unicode')+'\n'
        if text.encode()!=raw:
            orig=SUITE_FILE.parent/'initial-rc.xml'
            if not orig.exists():update_file(orig,raw.decode())
            update_file(p,text)
            pid=int(os.environ.get('LABWC_PID','0'))
            if pid>1 and (Path('/proc')/str(pid)/'comm').read_text().strip()=='labwc':os.kill(pid,signal.SIGHUP)
        Gtk.Settings.get_default().set_property('gtk-double-click-time',g('double'))
        file=HOME/'.config/gtk-3.0/settings.ini'
        old=file.read_text() if file.exists() else '[Settings]\n'
        text=re.sub(r'(?m)^gtk-double-click-time\s*=.*\n?','',old).rstrip()+'\ngtk-double-click-time='+str(g('double'))+'\n'
        if text!=old:update_file(file,text)
    def s25_night(self):
        old=self.s25_sun
        if old and old.poll() is None:old.terminate()
        n=self.s25_get('night')
        self.s25_sun=None
        if not n:return
        def start():
            if self.s25_get('night')!=n:return
            p=self.s25_sun=run('wlsunset','-S','07:00','-s','19:00','-t',str(n),'-T',str(n+1))
            def verify():
                if self.s25_sun is p and (not p or p.poll() is not None):
                    self.s25_change(night=0);notice('夜间模式','此显示输出不支持色温调节')
            later(750,verify)
        later(220,start)
    def locked80(self):
        try:
            pid=int((RUN/'miniai-locked').read_text())
            return Path('/proc',str(pid),'exe').samefile('/usr/bin/swaylock')
        except (OSError,ValueError):return False
    def wake80(self):
        self._wait80=None
        run('wlopm','--on','*')
        def clear():
            if not self._screen80:
                try:(RUN/'miniai-blank').unlink(missing_ok=True)
                except OSError:pass
        self._screen80=False
        later(180,clear)
    def blank80(self,manual=False):
        if self.wizard63 or self.opened in ('welcome','powerconfirm'):return
        delay=self.cfg.get('idleMinutes')
        if profile63()['password'] and (manual or delay and delay<=self.s25_get('dpms')) and not self.locked80():
            self.standby()
            tag=self._wait80=object()
            def wait(n=0):
                if self._wait80 is not tag:return
                if self.locked80():self.blank80(manual)
                elif n<120:later(100,wait,n+1)
            later(100,wait)
            return
        self._screen80=True
        try:(RUN/'miniai-blank').touch()
        except OSError:pass
        run('wlopm','--off','*')
    def sleep80(self):
        self.hide()
        if self.wizard63:return
        if getattr(self,'_sleep80',None):self._sleep80.close()
        self.standby()
        def start():self.blank80(True)
        def resume():
            self.wake80()
            monitor=self._sleep80
            self._sleep80=None
            if monitor:GLib.idle_add(monitor.close)
        try:
            self._sleep80=IdleScreen(1/60,start)
            self._sleep80.resume=resume
        except OSError:notice('显示器','无法切换显示状态')
    def s25_energy(self):
        if self.s25_blank:
            self.s25_blank.close();self.s25_blank=None
            run('wlopm','--on','*')
        if self.s25_get('dpms'):
            self.s25_blank=IdleScreen(self.s25_get('dpms'),self.blank80)
            self.s25_blank.resume=self.wake80
    def s25_layout(self):
        def restore():
            screens={x['name'] for x in json.loads(s25_exec('wlr-randr','--json')) if x['enabled']}
            args=[]
            for k in ('layout','layout2'):
                if not self.s25_get(k):continue
                name,rot,x,y=self.s25_get(k).split(':')
                if name in screens:args+=['--output',name,'--transform',rot,'--pos',x+','+y]
            if args:s25_exec('wlr-randr',*args)
        self.s25_job('恢复显示布局',restore,lambda _:None)
    def s25_rotate(self,screen,x,y,rot):
        if self.present_modal() or self.s25_orientation:return
        name=screen['name'];pos=screen['position']
        def setview(x,y,r):return ['wlr-randr','--output',name,'--transform',r,'--pos',str(x)+','+str(y)]
        undo=setview(pos['x'],pos['y'],screen['transform'])
        d=Gtk.Dialog(title='显示布局',transient_for=self.settings,destroy_with_parent=True,modal=True)
        self.s25_orientation=d
        info=pack(d.get_content_area(),label('保留此显示布局吗？','hubtitle'),pad=20)
        d.add_button('还原',0);d.add_button('保留',1)
        d.set_default_response(0)
        state=[15,False]
        def close(*_):
            if self.s25_orientation is not d:return
            self.s25_orientation=None
            if not state[1]:run(*undo)
            if self.settings and self.pref_mode=='hardware':later(300,lambda:self.settings and self.pref_mode=='hardware' and self.goto('hardware'))
        def confirm(_,answer):
            if answer==1:
                self.s25_change(**{screen['slot']:f'{name}:{rot}:{x}:{y}'})
                state[1]=True
            d.destroy()
        def tick():
            if self.s25_orientation is not d:return False
            state[0]-=1;info.set_text('保留当前布局？  %d 秒后还原'%state[0])
            if state[0]<=0:d.destroy();return False
            return True
        d.connect('destroy',close);d.connect('response',confirm)
        try:s25_exec(*setview(x,y,rot),seconds=2)
        except Exception:d.destroy();notice('显示布局','无法应用此设置');return
        d.show_all();GLib.timeout_add(1000,tick)
    def s25_battery(self):
        self.hub_intro('power','锁屏与电源管理',None)
        b=self.s25_group('闲置时间')
        row=lambda a,t,i,w:self.s25_row(b,a,t,i,w)
        mins=[(0,'从不')]+[(i,str(i)+' 分钟') for i in (1,2,3,5,10,15,30,60,120)]
        def lockdelay(v):
            self.cfg['idleMinutes']=int(v)
            self.save();self.watch_idle()
        row('clock','闲置后自动锁屏','解锁需要本地密码' if profile63()['password'] else '本地账户未设密码，按键即可返回',self.combo([(str(i),n) for i,n in mins],self.cfg['idleMinutes'],lockdelay))
        row('monitor','闲置后关闭显示器','按任意键或移动鼠标唤醒',self.s25_choice('dpms',mins))
        b=self.s25_group('手动控制')
        row('keys','立即锁屏','Win + L',self.s25_button('锁屏',self.standby))
        row('power','关闭显示器','保持网络连接和后台下载',self.s25_button('立即关闭',self.sleep80))
    def s25_hardware(self):
        g=self.s25_get
        self.hub_intro('mouse','键盘和鼠标',None,self.s25_button('指针样式',lambda:self.goto('pointer')))
        b=self.s25_group('鼠标')
        row=lambda a,t,i,w:self.s25_row(b,a,t,i,w)
        row('mouse','指针速度',None,self.s25_range('speed',-100,100,5))
        row('mouse','滚动距离（%）',None,self.s25_range('factor',25,300,25))
        row('mouse','反向滚动',None,self.s25_check('reverse'))
        row('mouse','右键作为主按钮',None,self.s25_check('swap'))
        row('clock','双击间隔（毫秒）',None,self.s25_range('double',200,900,50))
        b=self.s25_group('键盘')
        row('keyboard','重复延迟（毫秒）',None,self.s25_range('delay',150,1200,50))
        row('keyboard','重复速度（次/秒）',None,self.s25_range('rate',5,60,1))
        row('keyboard','连接时开启 Num Lock',None,self.s25_check('num'))
        row('keyboard','剪贴板快捷键',None,self.s25_choice('clipkey',[('W-v','Win + V'),('W-S-v','Win + Shift + V'),('W-C-v','Win + Ctrl + V')]))
        row('camera','截图快捷键',None,self.s25_choice('shotkey',[('A-a','Alt + A'),('C-A-a','Ctrl + Alt + A'),('C-S-F8','Ctrl + Shift + F8')]))
        test=Gtk.Entry();test.set_placeholder_text('按住按键试输入');row('keyboard','键盘测试',None,test)
        b=self.s25_group('显示器')
        row('monitor','屏幕参数',None,self.s25_button('显示设置',lambda:self.goto('display')))
        row('monitor','夜间模式',None,self.s25_choice('night',[(0,'关闭'),(5200,'轻柔'),(4500,'暖色'),(3800,'琥珀')]))

        def screens(items,body=b):
            active=[x for x in items if x.get('enabled')]
            for i,d in enumerate(active[:2]):
                d['slot']='layout2' if i else 'layout';pos=d['position']
                w=self.combo([('normal','横向'),('90','纵向'),('180','横向翻转'),('270','纵向翻转')],d['transform'],lambda v,m=d,p=pos:self.s25_rotate(m,p['x'],p['y'],v))
                self.s25_row(body,'monitor',d['name'],'旋转屏幕，15 秒内确认',w)
                if i:
                    def arrange(m=d):
                        def change(x,y):
                            if not all(-8192<=int(z)<=8192 for z in (x,y)):raise ValueError()
                            self.s25_rotate(m,int(x),int(y),m['transform'])
                        self.s25_prompt('扩展桌面位置',[('横坐标',str(m['position']['x']),''),('纵坐标',str(m['position']['y']),'')],change)
                    self.s25_row(body,'screen','第二屏位置','相对主屏左上角的像素坐标',self.s25_button('排列',arrange))
            body.show_all()
        self.s25_job('显示器列表',lambda:json.loads(s25_exec('wlr-randr','--json')),screens,b)
        b=self.s25_group('时间和日期')
        row('clock','任务栏时区',None,self.s25_choice('zone',list(zip(SUITE_VALID['zone'],['北京','东京','新加坡','迪拜','伦敦','巴黎','纽约','洛杉矶','UTC']))))
        row('clock','24 小时制','任务栏时间格式',self.s25_check('h24'))
        def status(v,body=b):
            def sync():
                self.hub_confirm('时间同步','更改系统自动校时设置。',lambda:self.s25_job('时间同步',lambda:s25_rpc('clock',enabled=not v['ntp']),lambda _:self.goto('hardware'),body))
            self.s25_row(body,'clock','自动同步时间','运行中' if v['ntp'] else '已停止',self.s25_button('停止' if v['ntp'] else '启用',sync))
            if v['alarm'] is not None:
                def alarm():
                    def apply(minutes):
                        n=int(minutes)
                        if not 0<=n<=10080:raise ValueError()
                        self.s25_job('RTC 计时',lambda:s25_rpc('alarm',minutes=n),lambda _:self.goto('hardware'),body)
                    if v['alarm']:self.hub_confirm('取消 RTC 计时','取消当前硬件唤醒计划。',lambda:apply('0'))
                    else:self.s25_prompt('硬件唤醒计时',[('分钟数，关机唤醒取决于供电和固件','30','1 至 10080')],apply)
                self.s25_row(body,'clock','RTC 唤醒',time.strftime('%m-%d %H:%M',time.localtime(int(v['alarm']))) if v['alarm'] else '未设定，保持外部供电',self.s25_button('取消计划' if v['alarm'] else '设置',alarm))
            body.show_all()
        if not TEST:self.s25_job('系统时间',lambda:s25_rpc('sysinfo'),status,b)
        b=self.s25_group('声音')
        row('volume','音量合成器',None,self.s25_button('打开',lambda:self.utility84('sound','pavucontrol','-t','1')))
        def mixer(body=b):
            for kind,cn in [('sink','扬声器'),('source','麦克风')]:
                def devices(data,n=kind,t=cn):
                    sel,items=data
                    items=[x for x in items if not x['name'].endswith('.monitor')]
                    choices=[(x['name'],str(x['index'])+'  '+x['description'][:17]) for x in items]
                    if not choices:return
                    c=self.combo(choices,sel,lambda v:run('pactl','set-default-'+n,v))
                    self.s25_row(body,'volume',t,'默认设备',c)
                    body.show_all()
                self.s25_job(cn,lambda n=kind:(s25_exec('pactl','get-default-'+n),json.loads(s25_exec('pactl','-f','json','list',n+'s'))),devices,body)
        if not TEST:mixer()

    @staticmethod
    def s25_app(key):
        from gi.repository import GioUnix
        try:return GioUnix.DesktopAppInfo.new(key)
        except (TypeError,GLib.Error):return None
    def s25_open(self,key):
        if self.from_settings84(key):return
        a=self.s25_app(key)
        if a:a.launch([],None)
        else:notice('应用暂不可用','请检查应用是否已经安装')
    def s25_filetypes(self):
        self.hub_intro('files','默认打开方式',None)
        for grp,items in [('办公文档',[('Word 文档','docx'),('旧版 Word 文档','doc'),('Excel 表格','xlsx'),('旧版 Excel 表格','xls'),('演示文稿','pptx'),('旧版演示文稿','ppt'),('PDF 文档','pdf')]),('图片和视频',[('JPEG 图片','jpg'),('PNG 图片','png'),('WebP 图片','webp'),('MP4 视频','mp4'),('MKV 视频','mkv'),('文本文件','txt')])]:
            b=self.s25_group(grp)
            for n,ext in items:
                mime=Gio.content_type_guess('sample.'+ext,None)[0]
                apps=Gio.AppInfo.get_all_for_type(mime)
                first=Gio.AppInfo.get_default_for_type(mime,False)
                choices={a.get_id():a.get_display_name()[:20] for a in ([first] if first else [])+apps if a and a.get_id()}
                for p,i in [('doc','wps'),('xls','et'),('ppt','wpp'),('pdf','pdf')]:
                    if ext.startswith(p):
                        k='wps-office-'+i+'.desktop'
                        if self.s25_app(k):choices[k]='WPS '+n
                def change(k,t=mime):
                    a=self.s25_app(k)
                    try:
                        if not a or not a.set_as_default_for_type(t):raise ValueError()
                    except Exception:notice('未能更改默认应用','请检查应用是否可用')
                self.s25_row(b,'files',n,'.'+ext,self.combo(list(choices.items()),first.get_id() if first else '',change))
    def s25_catalog(self,b):
        catalog=[('drawing','画图','裁剪、旋转与绘画','com.github.maoschanz.drawing'),('gcolor3','取色器','配色与色值管理','nl.hjdskes.gcolor3'),('gnome-font-viewer','字体查看器','预览并安装字体','org.gnome.font-viewer'),('gnome-calculator','科学计算器','科学、金融与编程计算','org.gnome.Calculator')]
        def inventory():
            raw=Path('/lib/apk/db/installed').read_text()
            return dict(re.findall(r'(?m)^P:(\S+)\nV:(\S+)',raw))
        def render(local):
            clear(b)
            for package,title,desc,app in catalog:
                installed=local.get(package)
                targets=list(Path('/opt/s800-catalog').glob(package+'-[0-9]*.apk'))
                if not targets:continue
                version=targets[0].stem[len(package)+1:]
                bar=box(gap=6)
                def ask(verb,word,p=package,t=title):
                    def start():
                        b.set_sensitive(False)
                        def execute():
                            try:return s25_rpc('catalog',name=p,verb=verb)
                            finally:GLib.idle_add(lambda:b.get_parent() and b.set_sensitive(True))
                        def done(_):
                            notice(t,word+'完成');self.s25_catalog(b)
                        self.s25_job('管理应用',execute,done,b)
                    self.hub_confirm(word+t,'本机原生应用，使用已验证的软件包。个人文档会保留。',start,word)
                if installed:
                    pack(bar,self.s25_button('打开',lambda a=app:self.s25_open(a+'.desktop')))
                    if '.s800-'+package in local:
                        if installed!=version:pack(bar,self.s25_button('更新',lambda f=ask:f('upgrade','更新')))
                        pack(bar,self.s25_button('卸载',lambda f=ask:f('del','卸载')))
                else:pack(bar,self.s25_button('安装',lambda f=ask:f('add','安装')))
                self.s25_row(b,{'drawing':'brush','gcolor3':'graphics','gnome-calculator':'appmenu','gnome-font-viewer':'files'}[package],title,desc+'  ·  '+(installed or version),bar)
            b.show_all()
        self.s25_job('读取应用目录',inventory,render,b)
    def s25_printers(self,b):
        def inspect():
            import cups,pwd
            s25_exec('/opt/s800-office/printer','--ensure',seconds=16)
            cups.setServer('/run/cups/cups.sock')
            c=cups.Connection()
            printers=c.getPrinters()
            from urllib.parse import urlparse
            for name,p in list(printers.items())[:4]:
                uri=urlparse(p.get('device-uri',''))
                if uri.scheme=='ipp' and uri.hostname and uri.path=='/ipp/print':
                    try:
                        _,v=s25_printer_probe(uri.hostname,uri.port or 631)
                        states=v.get('printer-state-reasons',[])
                        p['s25_health']='需要纸张，请检查纸盒和纸型' if any('media-needed' in x or 'media-empty' in x for x in states) else '卡纸' if any('media-jam' in x for x in states) else {3:'就绪',4:'打印中',5:'设备暂停'}.get(v['printer-state'][0],'状态未知')
                    except Exception:p['s25_health']='设备未响应'
            pending=c.getJobs(my_jobs=True,which_jobs='not-completed',requested_attributes=['job-id','job-state','job-printer-state-reasons'])
            try:
                past=c.getJobs(my_jobs=True,which_jobs='completed',requested_attributes=['job-id','job-state','job-printer-state-reasons','job-media-sheets-completed'])
            except Exception:past={}
            return c.getDefault(),printers,pending,past
        def show(data):
            default,printers,jobs,past=data;clear(b)
            def again(_=None):self.s25_printers(b)
            bar=box(gap=6)
            pack(bar,self.s25_button('刷新',again))
            pack(bar,self.s25_button('添加 IPP',lambda:self.s25_prompt('添加网络打印机',[('局域网 IPv4','','192.168.0.100')],add)))
            pack(bar,self.s25_button('USB 和高级选项',lambda:self.utility84('printer','/opt/s800-office/printer')))
            self.s25_row(b,'files','本机打印服务',None,bar)
            for name,p in printers.items():
                status={3:'空闲',4:'打印中',5:'已暂停'}.get(p['printer-state'],'等待')
                control=label('默认','statusok') if default==name else self.s25_button('设为默认',lambda n=name:self.s25_job('默认打印机',lambda:s25_exec('lpoptions','-h','/run/cups/cups.sock','-d',n),again,b))
                self.s25_row(b,'files',name,p.get('s25_health',status)+'  ·  '+p.get('printer-info',''),control)
            for i,item in list(jobs.items())[:24]:
                self.s25_row(b,'clock','打印任务 #'+str(i),{3:'排队',4:'已保留',5:'正在打印',6:'暂停'}.get(item.get('job-state'),'等待'),self.s25_button('取消任务',lambda j=i:self.hub_confirm('取消打印','取消任务 #'+str(j)+'？',lambda:self.s25_job('取消打印',lambda:s25_exec('cancel','-h','/run/cups/cups.sock',str(j)),again,b))))
            if not jobs:self.s25_row(b,'clock','队列为空',None)
            for jid in sorted(past,reverse=True)[:3]:
                job=past[jid]
                why=str(job.get('job-printer-state-reasons',''))
                state={7:'已取消',8:'失败',9:'已完成'}.get(job.get('job-state'),'已结束')
                if 'media-needed' in why or 'media-empty' in why:state+='  ·  请检查纸盒和纸张规格'
                elif job.get('job-media-sheets-completed'):state+='  ·  '+str(job['job-media-sheets-completed'])+' 张'
                self.s25_row(b,'clock','最近任务 #'+str(jid),state)
            b.show_all()
        def add(ip):
            import ipaddress
            if not ipaddress.IPv4Address(ip).is_private:raise ValueError()
            self.s25_job('添加打印机',lambda:s25_rpc('printadd',ip=ip),lambda _:self.s25_printers(b),b)
        self.s25_job('打印服务',inspect,show,b)
    def s25_storage(self,b):
        def measure():
            totals=[]
            for name in ['图片','视频','文档','下载','.cache/thumbnails']:
                p=HOME/name
                if p.is_dir() and not p.is_symlink():
                    totals.append((p,round(int(s25_exec('du','-sk',str(p),seconds=30).split()[0])/1024,1)))
            return totals
        def show(items):
            clear(b)
            for p,mb in items:
                def clean():
                    import shutil
                    base=HOME/'.cache/thumbnails'
                    if base.resolve()!=base:raise ValueError()
                    for child in base.iterdir():
                        if child.is_dir() and not child.is_symlink() and child.name in ('normal','large','x-large','xx-large','fail'):shutil.rmtree(child)
                thumb=p.name=='thumbnails'
                self.s25_row(b,'disk','可再生成的缩略图' if thumb else p.name,str(mb)+' MB',self.s25_button('清理' if thumb else '打开',lambda t=thumb,d=p:self.hub_confirm('清理缩略图','只清理预览缓存，保留图片和文档。',lambda:self.s25_job('清理缩略图',clean,lambda _:self.s25_storage(b),b)) if t else self.folder84(str(d))))
            b.show_all()
        self.s25_job('存储统计',measure,show,b)
    def s54_devices(self):
        b=self.s25_group('打印机与队列')
        if not TEST:self.s25_printers(b)
        else:self.s25_row(b,'files','打印队列','独立桌面不访问个人任务')
        b=self.s25_group('存储与可移动设备')
        details=pack(self.detail,box('optionbg',v=True))
        self.s25_row(b,'disk','本机磁盘',self.free_text(),self.s25_button('分析空间',lambda:self.s25_storage(details)))
        found=False
        for d in Gio.VolumeMonitor.get().get_connected_drives():
            if not (d.can_eject() or d.can_stop()):continue
            found=True
            def eject(drive=d):
                def finished(obj,res):
                    try:
                        if obj.can_eject():obj.eject_with_operation_finish(res)
                        else:obj.stop_finish(res)
                        notice('存储设备','设备已安全移除')
                    except GLib.Error:notice('设备仍在使用','请先关闭文件后重试')
                f=drive.eject_with_operation if drive.can_eject() else drive.stop
                f(Gio.MountUnmountFlags.NONE,Gtk.MountOperation.new(self.settings),None,finished)
            self.s25_row(b,'disk',d.get_name(),'关闭已打开的文件再弹出',self.s25_button('安全弹出',eject))
        if not found:self.s25_row(b,'disk','未连接可弹出的设备',None)
    def s25_folders(self):
        self.hub_intro('lan','网络文件夹',None,self.s25_button('连接',lambda:self.utility84('share','/opt/s800-office/share.py')))
        b=self.s25_group('常用网络位置')
        p=HOME/'.config/gtk-3.0/bookmarks'
        lines=p.read_text().splitlines() if p.exists() else []
        def mapping(uri='',forget=False):
            import runpy
            uri=runpy.run_path('/opt/s800-office/share.py')['validate'](uri)
            current=p.read_text().splitlines() if p.exists() else []
            new=[x for x in current if x!=uri+' 网络文件夹']
            if not forget:new.append(uri+' 网络文件夹')
            update_file(p,'\n'.join(new)+'\n')
            self.goto('folders')
        self.s25_row(b,'files','添加共享',None,self.s25_button('映射文件夹',lambda:self.s25_prompt('映射网络文件夹',[('共享路径','','smb://192.168.2.10/share')],mapping)))
        for item in lines:
            if item.startswith('smb://') and item.endswith(' 网络文件夹'):
                uri=item.split(' ')[0];bar=box(gap=6)
                pack(bar,self.s25_button('打开',lambda path=uri:run('gio','open',path)))
                pack(bar,self.s25_button('移除',lambda path=uri:mapping(path,True)))
                self.s25_row(b,'files','网络文件夹',uri,bar)
        b=self.s25_group('本机只读共享')
        def state(data,body=b):
            clear(body)
            on=data['on']
            def switch():
                title='停止共享' if on else '共享专用文件夹'
                msg='已连接的用户会断开。' if on else '局域网和本机热点上的所有人无需密码即可读取此文件夹。请勿放入私人文件。'
                self.hub_confirm(title,msg,lambda:self.s25_job('共享文件夹',lambda:s25_rpc('sharing',on=not on),lambda d:state(d,body),body),title)
            bar=box(gap=5)
            pack(bar,self.s25_button('打开文件夹',lambda:self.folder84('/opt/MINIAI-Public')))
            pack(bar,self.s25_button('停止共享' if on else '开始共享',switch))
            self.s25_row(body,'files','公共文件夹','smb://'+data['ip']+'/MINIAI' if on else '未共享',bar)
            body.show_all()
        if not TEST:self.s25_job('检查共享',lambda:s25_rpc('sharing'),state,b)
        b=self.s25_group('桌面代理')
        mode=Gio.Settings.new('org.gnome.system.proxy')
        http=Gio.Settings.new('org.gnome.system.proxy.http')
        def change(address,port):
            if not re.fullmatch(r'[a-zA-Z0-9.-]{1,200}',address) or not 0<int(port)<65536:raise ValueError()
            for schema in ('http','https'):
                cfg=Gio.Settings.new('org.gnome.system.proxy.'+schema)
                cfg.set_string('host',address);cfg.set_int('port',int(port))
            mode.set_string('mode','manual');self.goto('folders')
        bar=box(gap=6)
        pack(bar,self.s25_button('手动设置',lambda:self.s25_prompt('HTTP 和 HTTPS 代理',[('代理主机',http.get_string('host'),'例如 proxy.example.com'),('端口',str(http.get_int('port') or 8080),'')],change)))
        if mode.get_string('mode')!='none':pack(bar,self.s25_button('停用',lambda:(mode.set_string('mode','none'),self.goto('folders'))))
        self.s25_row(b,'internet','跟随系统的应用',{'none':'未使用代理','auto':'自动配置','manual':http.get_string('host')}.get(mode.get_string('mode'),'未知'),bar)

    def s25_watch(self):
        if self.s25_watcher and self.s25_watcher.poll() is None:self.s25_watcher.terminate()
        self.s25_watcher=None;self.s25_clips=[]
        if not self.s25_get('clip'):return
        script="import sys,os,json;v=sys.stdin.buffer.read(4097);print(json.dumps(v.decode('utf8','replace')) if 0<len(v)<=4096 and os.getenv('CLIPBOARD_STATE','data')=='data' else 'null')"
        p=self.s25_watcher=sp.Popen(['wl-paste','--type','text','--watch','python3','-IBS','-c',script],stdin=DEVNULL,stderr=DEVNULL,stdout=sp.PIPE)
        def add(txt):
            if self.s25_watcher is p and txt and txt.strip():
                self.s25_clips=([txt]+[x for x in self.s25_clips if x!=txt])[:15]
            return False
        def read():
            with p.stdout:
                for line in p.stdout:
                    try:GLib.idle_add(add,json.loads(line))
                    except ValueError:pass
            p.wait()
        threading.Thread(target=read,daemon=True).start()
    def s25_clip_view(self):
        if self.present_modal():return
        if not self.s25_get('clip'):
            self.hub_confirm('启用剪贴板历史','只保存最近 15 条短文本，注销后清空。请留意复制的密码或验证码。',lambda:(self.s25_set('clip',True),self.goto('toolkit')),'启用')
            return
        d=Gtk.Dialog(title='剪贴板',transient_for=self.settings,modal=True,destroy_with_parent=True)
        d.set_decorated(False);d.set_default_size(412,432)
        body=pack(d.get_content_area(),box('hubdialog',v=True,gap=10),True)
        top=pack(body,box(gap=10));pack(top,label('剪贴板','hubtitle'),True)
        end(top,self.s25_button('关闭',d.destroy));end(top,self.s25_button('全部清除',lambda:(self.s25_clips.clear(),run('wl-copy','--clear'),d.destroy())))
        scroll=pack(body,EasedScroll(),True);c=box(v=True,gap=6);scroll.add(c)
        if not self.s25_clips:pack(c,label('暂无剪贴板记录','muted'))
        for t in self.s25_clips:
            def copy(value=t):
                Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(value,-1)
                d.destroy()
                if self.settings:self.settings.destroy()
            pack(c,btn(label(' '.join(t.split()),'optionname',limit=34),copy,'secondary'))
        d.show_all()
    def s25_notify(self):
        path=HOME/'.config/mako/config'
        old=path.read_text() if path.exists() else ''
        clean=re.sub(r'(?ms)^# S800 per app\n.*?^# S800 end\n?','',old)
        text=clean.rstrip()+'\n# S800 per app\n'+''.join('[app-name="'+name+'"]\ninvisible=1\n' for name in self.s25_get('silence'))+'# S800 end\n'
        update_file(path,text)
        def reload():
            try:s25_exec('makoctl','reload')
            except Exception:update_file(path,old);raise
        self.s25_job('通知规则',reload,lambda _:None)
    def s25_toggle_app(self,name,visible):
        items=set(self.s25_get('silence'))
        if visible:items.discard(name)
        else:items.add(name)
        self.s25_set('silence',sorted(items))
    def s25_toolkit(self):
        self.hub_intro('keyboard','剪贴板历史','仅记录短文本  ·  注销后自动清空',self.s25_check('clip'))
        b=self.s25_group('截图和录屏')
        self.s25_row(b,'camera','截图并标注','Win + Shift + S',self.s25_button('截图',lambda:(self.settings.iconify(),later(350,run,'/opt/s800-desktop-v11/shortcut','snip'))))
        self.s25_row(b,'files','长截图',None,self.s25_button('选择图片',self.s25_join))
        self.s25_row(b,'volume','录屏声音',None,self.s25_choice('recsrc',[('none','无声'),('mic','麦克风'),('system','系统声音')]))
        self.s25_row(b,'monitor','仅录制选区',None,self.s25_check('region'))
        running=self.s25_rec and self.s25_rec.poll() is None
        self.s25_row(b,'camera','录制屏幕','Win + Shift + R',self.s25_button('停止并保存' if running else '开始录制',self.s25_record))
        b=self.s25_group('常用操作')
        self.s25_row(b,'files','剪贴板',self.s25_get('clipkey').replace('W-','Win + ').replace('S-','Shift + ').replace('C-','Ctrl + ').replace('v','V'),self.s25_button('查看历史',self.s25_clip_view))
        self.s25_row(b,'files','文件管理器',None,self.s25_button('快速访问',lambda:self.folder84(str(HOME))))
        self.s25_row(b,'files','批量重命名',None,self.s25_button('添加文件',lambda:self.utility84('bulk','thunar','-B')))
        self.s25_row(b,'monitor','分屏布局','Win + Z',self.s25_button('更多快捷键',lambda:self.goto('keys')))
        b=self.s25_group('通知横幅')
        self.s25_row(b,'bell','免打扰',None,self.s25_switch(self._quiet_mode,lambda v:self.toggle_quiet() if self._quiet_mode!=v else None))
        for name in sorted(set(['文件管理器','MINIAI 桌面']+[n for n in ('微信','WeChat','QQ','WorkBuddy','Firefox') if any(v[0]==n for v in self.apps.values())]+self.s25_get('silence'))):
            self.s25_row(b,'bell',name,None,self.s25_switch(name not in self.s25_get('silence'),lambda v,n=name:self.s25_toggle_app(n,v)))
        def add(n):
            if not re.fullmatch(r'[\w .-]{1,42}',n):raise ValueError()
            self.s25_toggle_app(n,False);self.goto('toolkit')
        self.s25_row(b,'bell','其他来源',None,self.s25_button('静音',lambda:self.s25_prompt('静音应用',[('应用名','','')],add)))
    def s25_join(self):
        if self.present_modal():return
        d=Gtk.FileChooserDialog(title='选择截图，按文件名排序',transient_for=self.settings,modal=True,destroy_with_parent=True,action=Gtk.FileChooserAction.OPEN)
        d.set_select_multiple(True);d.set_current_folder(str(HOME/'图片'))
        d.add_buttons('取消',Gtk.ResponseType.CANCEL,'拼接',Gtk.ResponseType.ACCEPT)
        def finish(d,r):
            files=sorted(d.get_filenames());d.destroy()
            if r==Gtk.ResponseType.ACCEPT:self.s25_job('截图拼接',lambda:self.s25_stitch(files),lambda p:run('gio','open',str(p)))
        d.connect('response',finish);d.show_all()
    @staticmethod
    def s25_stitch(files):
        from PIL import Image,ImageChops,ImageStat
        if not 2<=len(files)<=12:raise ValueError('请选择 2 至 12 张等宽截图')
        pieces=[];height=0;prev=None;pixels=0
        for file in files:
            with Image.open(file) as pic:
                w,h=pic.size;pixels+=w*h
                if pixels>36000000 or h<72 or w<50 or (pieces and pieces[0].width!=w):raise ValueError('请使用等宽截图，总计不超过 3600 万像素')
                image=pic.convert('RGB')
            cur=image.resize((48,h)).convert('L')
            offset=0
            if prev:
                sample=cur.crop((0,0,48,32))
                scores=[]
                for i in range(max(1,prev.height-h+1),prev.height-32):
                    err=ImageStat.Stat(ImageChops.difference(sample,prev.crop((0,i,48,i+32)))).mean[0]
                    if err<3:
                        overlap=prev.height-i
                        diff=ImageChops.difference(cur.crop((0,0,48,overlap)),prev.crop((0,i,48,prev.height)))
                        if ImageStat.Stat(diff).mean[0]<3:offset=overlap;break
                if not offset:raise ValueError('未找到重叠内容，请裁掉固定顶栏并保留相同区域')
            pieces.append(image.crop((0,offset,w,h)));height+=h-offset;prev=cur
        final=Image.new('RGB',(w,height));y=0
        for piece in pieces:final.paste(piece,(0,y));y+=piece.height
        dest=HOME/'图片'/('长截图-'+str(time.time_ns())+'.png')
        dest.parent.mkdir(exist_ok=True);final.save(dest)
        return dest
    def s25_record(self):
        if self.s25_rec and self.s25_rec.poll() is None:
            self.s25_rec.send_signal(signal.SIGINT);return
        if getattr(self,'s25_selecting',False):return
        self.s25_selecting=True
        if self.settings:self.settings.iconify()
        def prepare():
            try:
                time.sleep(.35)
                args=['wf-recorder','--audio-backend=pulse','--no-dmabuf','-c','libx264','-p','preset=ultrafast','-p','crf=24','-p','threads=3','-x','yuv420p','-r','24']
                if self.s25_get('region'):
                    area=s25_exec('slurp',seconds=90)
                    if not re.fullmatch(r'-?\d+,-?\d+ \d+x\d+',area):raise ValueError()
                    left,top,w,h=map(int,re.split('[, x]',area))
                    if min(w,h)<16:raise ValueError('录制区域太小')
                    args+=['-g',f'{left},{top} {w//2*2}x{h//2*2}']
                source=self.s25_get('recsrc')
                if source=='system':args+=['--audio='+s25_exec('pactl','get-default-sink')+'.monitor']
                if source=='mic':args+=['--audio='+s25_exec('pactl','get-default-source')]
                folder=HOME/'视频';folder.mkdir(exist_ok=True)
                path=folder/('录屏-'+time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns()%10000)+'.mkv')
                return args+['-f',str(path)],path
            finally:GLib.idle_add(lambda:setattr(self,'s25_selecting',False))
        def start(data):
            args,path=data;p=self.s25_rec=run(*args)
            if not p:return
            notice('正在录屏','按 Win + Shift + R 结束')
            def check():
                if p.poll() is None:return True
                if self.s25_rec is p:self.s25_rec=None
                if p.returncode==0 and path.exists() and path.stat().st_size>1024:notice('录屏已保存','视频 / '+path.name)
                else:notice('录屏未完成','请检查声音设备、选区和可用空间')
                if self.settings and self.pref_mode=='toolkit':self.goto('toolkit')
                return False
            GLib.timeout_add(600,check)
            if self.settings and self.pref_mode=='toolkit':self.goto('toolkit')
        self.s25_job('准备录屏',prepare,start)

    def s25_savepoint(self):
        try:
            self.s25_write_backup()
        except (OSError,ValueError,TypeError,GLib.Error):
            notice('备份失败','请检查可用空间和目录权限')
            return False
        self.goto('rescue')
        return True
    def s25_write_backup(self):
        self.s25_get('speed')
        import hashlib
        settings={**self.s25_cfg}
        prefs={k:v for k,v in self.cfg.items() if k in ('accent','bar','motion','quietMode','idleMinutes','showSeconds','pinned','center','size','small','search','labels','align')}
        types={}
        for ext in ('doc','docx','xls','xlsx','ppt','pptx','pdf','jpg','png','webp','mp4','mkv','txt'):
            mime=Gio.content_type_guess('t.'+ext,None)[0]
            app=Gio.AppInfo.get_default_for_type(mime,False)
            if app:types[ext]=app.get_id()
        data=dict(schema=1,options=settings,desktop=prefs,types=types)
        blob=json.dumps(data,ensure_ascii=False,sort_keys=True)
        folder=SUITE_FILE.parent/'backups'
        folder.mkdir(parents=True,exist_ok=True)
        stamp=time.strftime('%Y%m%d-%H%M%S')
        with tempfile.NamedTemporaryFile(dir=folder,mode='w',encoding='utf8') as f:
            json.dump(dict(data=blob,sha256=hashlib.sha256(blob.encode()).hexdigest()),f,ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
            os.link(f.name,folder/('desktop-'+stamp+'-'+str(time.time_ns())+'.json'))
    def s25_recover(self,file):
        import hashlib
        try:
            data={};settings=suited({});desktop=preferences({})
            if file:
                if file.stat().st_size>262144 or file.is_symlink():raise ValueError()
                rec=json.loads(file.read_bytes());blob=rec['data']
                if hashlib.sha256(blob.encode()).hexdigest()!=rec['sha256']:raise ValueError()
                data=json.loads(blob)
                if data['schema']!=1:raise ValueError()
                settings=suited(data['options']);desktop=preferences({**self.cfg,**data['desktop']})
            self.s25_change(**settings)
            for k in ('accent','bar','motion','quietMode','idleMinutes','pinned','center','showSeconds','size','small','search','labels','align'):
                if k in desktop and k in self.cfg:self.cfg[k]=desktop[k]
            for ext,ident in data.get('types',{}).items():
                if ext in ('doc','docx','xls','xlsx','ppt','pptx','pdf','jpg','png','webp','mp4','mkv','txt') and ident and '/' not in ident:
                    a=self.s25_app(ident)
                    if a:a.set_as_default_for_type(Gio.content_type_guess('t.'+ext,None)[0])
            self.save(True);self.watch_idle();self.s25_input();self.s25_energy();self.s25_night();self.s25_watch();self.s25_notify()
            if self.cfg.get('quietMode',False)!=self._quiet_mode:self.toggle_quiet()
            self.clock()
            if self.settings:self.goto('rescue')
            notice('桌面偏好已更新','显示布局和自启动在下次登录生效')
        except Exception:notice('恢复未完成','请检查备份格式和文件权限')
    def s25_rescue(self):
        self.s25_get('guide')
        self.recover63()
        b=self.s25_group('备份和还原')
        self.s25_row(b,'disk','桌面偏好与文件关联',None,self.s25_button('创建备份',self.s25_savepoint))
        entries=[]
        for path in (SUITE_FILE.parent/'backups').glob('desktop-*.json'):
            try:
                if path.is_symlink() or not path.is_file():continue
                entries.append((path.stat().st_mtime_ns,path))
            except OSError:continue
        recent=sorted(entries,reverse=True)[:6]
        for stamp,path in recent:
            seconds,ns=divmod(stamp,10**9)
            when=time.strftime('%Y-%m-%d   %H:%M:%S',time.localtime(seconds))
            if sum(t//10**9==seconds for t,_ in recent)>1:
                when+='.%03d'%(ns//10**6)
            self.s25_row(b,'clock',when,None,self.s25_button('恢复',lambda f=path:self.hub_confirm('恢复桌面设置','用选中的备份替换当前桌面偏好及文件关联。',lambda:self.s25_recover(f),'恢复')))
        self.s25_row(b,'lan','路由器配置',None,self.s25_button('网络还原点',lambda:self.network_part('point')))
        b=self.s25_group('检查和修复')
        def inspect():
            import hashlib
            base=Path('/opt/s800-desktop-v11')
            db=json.loads((base/'manifest.json').read_bytes());bad=[]
            for key in ('payload/shell.py','payload/labwc','payload/rc.xml','payload/xfdesktop-m6','payload/start','update_apply.py','powerd.py'):
                if hashlib.sha256((base/key).read_bytes()).hexdigest()!=db[key]:bad.append(key)
            return len(bad)
        self.s25_row(b,'info','桌面核心文件',None,self.s25_button('检查',lambda:self.s25_job('文件检查',inspect,lambda n:notice('桌面检查','发现异常，请从系统更新恢复' if n else '7 个组件校验通过'))))
        def repair():
            self.s25_input();self.s25_energy();self.s25_notify();self.reload_apps();self.clock()
            notice('已重新加载','应用列表、键盘鼠标、电源和通知规则')
        self.s25_row(b,'restore','修复桌面',None,self.s25_button('重新加载',repair))
        self.s25_row(b,'restore','重置桌面偏好',None,self.s25_button('重置',lambda:self.hub_confirm('重置桌面偏好','先备份当前偏好，再重置桌面选项。文件关联、应用和路由器配置会保留。',lambda:self.s25_savepoint() and self.s25_recover(None),'备份并重置')))

"""Shell-only presentation. Retain existing app identities, session and permissions."""
def s38_office_pages(runtime):
    """Low priority single pass over installed code. Never start WPS or open user files."""
    try:
        from stat import S_ISREG
        end=time.monotonic()+114
        disabled=HOME/'.config/m6-graphics/no-pulse'
        base=Path('/opt/s800-office/runtime')
        ready=runtime/'s800-idle37'
        if disabled.exists() or not base.is_dir():return
        for _ in range(66):
            if ready.is_file() and ready.stat().st_size:break
            time.sleep(1)
        else:return
        ranges=[['opt/kingsoft/wps-office/office6/libkshell.so', [[16777216, 24117248]]], ['opt/kingsoft/wps-office/office6/addons/qing/libqingbangong.so', [[0, 27787264], [28311552, 9437184], [38273024, 1048576], [40370176, 1048576], [41943040, 1048576], [43515904, 2097152]]], ['opt/kingsoft/wps-office/office6/libkso.so', [[0, 29360128], [30408704, 2097152], [33030144, 524288], [35127296, 3145728], [50331648, 1048576], [52428800, 4718592]]], ['opt/kingsoft/wps-office/office6/addons/kstartpage/libkstartpage.so', [[0, 19398656]]], ['opt/kingsoft/wps-office/office6/addons/khyperion/libkhyperion.so', [[0, 2097152], [2621440, 1572864], [4718592, 14680064]]], ['opt/kingsoft/wps-office/office6/libkprometheus.so', [[0, 13631488]]], ['opt/kingsoft/wps-office/office6/libksolite.so', [[0, 4194304], [5242880, 8912896]]], ['opt/kingsoft/wps-office/office6/libQt5WidgetsKso.so.5.12.12', [[0, 7340032]]], ['opt/kingsoft/wps-office/office6/libQt5CoreKso.so.5.12.12', [[0, 6291456]]], ['opt/kingsoft/wps-office/office6/libQt5GuiKso.so.5.12.12', [[0, 6291456]]], ['opt/kingsoft/wps-office/office6/libkqingaccountsdk.so', [[0, 6291456]]], ['opt/kingsoft/wps-office/office6/addons/yunkitapi/libyunkitapi.so', [[0, 3670016], [4718592, 1048576]]], ['opt/kingsoft/wps-office/office6/libkaccountsdk.so', [[0, 4194304]]], ['opt/kingsoft/wps-office/office6/libkipcutils.so', [[0, 3145728]]], ['opt/kingsoft/wps-office/office6/libqingipc.so', [[0, 2621440], [3145728, 2097152]]], ['opt/kingsoft/wps-office/office6/libcrypto.so.1.1', [[0, 2621440]]], ['opt/kingsoft/wps-office/office6/addons/wpsbox/libwpsbox.so', [[0, 3145728], [4718592, 1572864]]], ['opt/kingsoft/wps-office/office6/libkbaseconfigcenter.so', [[0, 2621440]]], ['opt/kingsoft/wps-office/office6/libstdc++.so.6.0.32', [[0, 2621440]]], ['opt/kingsoft/wps-office/office6/addons/kwpscloudmodule/libkwpscloudmodule.so', [[0, 3670016]]], ['opt/kingsoft/wps-office/office6/libkdesign.so', [[0, 3145728]]], ['opt/kingsoft/wps-office/office6/addons/kprivilegeresource/libkprivilegeresource.so', [[0, 2621440]]], ['opt/kingsoft/wps-office/office6/addons/ksoftbus/libksoftbus.so', [[0, 2097152]]], ['opt/kingsoft/wps-office/office6/libQt5NetworkKso.so.5.12.12', [[0, 2097152]]], ['opt/kingsoft/wps-office/office6/addons/kdcsdk/libkdcsdk.so', [[0, 2097152]]], ['opt/kingsoft/wps-office/office6/libicuuc.so.69.1', [[0, 2097152]]], ['opt/kingsoft/wps-office/office6/libkrt.so', [[0, 2097152]]], ['opt/kingsoft/wps-office/office6/libQt5XcbQpaKso.so.5.12.12', [[0, 2097152]]], ['opt/kingsoft/wps-office/office6/libicui18n.so.69.1', [[0, 1572864], [2097152, 1572864]]], ['opt/kingsoft/wps-office/office6/mui/default/public_res.rcc', [[0, 1572864], [5242880, 1048576]]], ['opt/kingsoft/wps-office/office6/libauth.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/kpluginmanager/libkpluginmanager.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/kpromeworkarea/libkpromeworkarea.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/kbasewebapi/libkbasewebapi.so', [[0, 1572864], [2097152, 524288]]], ['opt/kingsoft/wps-office/office6/libsqlite3.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/khoneycomb/libkhoneycomb.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/kcef/libjscefservice.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/libksouil.so', [[0, 1048576], [1572864, 1572864]]], ['opt/kingsoft/wps-office/office6/wpsoffice', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/knewshare/libknewshare.so', [[0, 1048576], [1572864, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/kdomainservice/libkdomainservice.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/kpluginconfigcenter/libkpluginconfigcenter.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/krecentfile/libkrecentfile.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/libkbase.so', [[0, 1048576], [1572864, 524288]]], ['opt/kingsoft/wps-office/office6/mui/default/prometheus_wpsoffice_res.rcc', [[0, 1048576], [1572864, 524288]]], ['opt/kingsoft/wps-office/office6/mui/default/ico.rcc', [[0, 1048576], [1572864, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kentcloudconfig/libkentcloudconfig.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/ksoftbuscore/libksoftbuscore.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/libskia.so', [[0, 1048576], [4194304, 524288], [5242880, 1048576]]], ['opt/kingsoft/wps-office/office6/libksojscore.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/wpscloudsvr', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/kplugindistributer/libkplugindistributer.so', [[0, 1572864]]], ['opt/kingsoft/wps-office/office6/libkccservice.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/messagepush/libmessagepush.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/mui/default/prometheus_common_res.rcc', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/kcef/libjscefserviceipc.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/kcef/libjsapibrowser.so', [[0, 1048576], [2097152, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kappmgr/libkappmgr.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/libcurl.so.4.8.0', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/promecefpluginhost', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/libthrift.so.0.20.0', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/mui/default/prometheus_shared_res.rcc', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/libssl.so.1.1', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/knetwork/libknetwork.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/mui/zh_CN/public_res.rcc', [[0, 524288], [5242880, 524288], [6291456, 1572864]]], ['opt/kingsoft/wps-office/office6/libQt5DBusKso.so.5.12.12', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/cef/icudtl.dat', [[0, 524288], [6291456, 524288], [8388608, 524288], [9961472, 524288]]], ['opt/kingsoft/wps-office/office6/addons/cef/libvulkan.so.1', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/res/themes/prometheuswpsoffice.kuip', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/kcreatefilepanel/libkcreatefilepanel.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/libQt5SvgKso.so.5.12.12', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kmessagecentersrv/libkmessagecentersrv.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libicudata.so.69.1', [[0, 524288], [3145728, 1048576], [28311552, 524288]]], ['opt/kingsoft/wps-office/office6/libQt5PrintSupportKso.so.5.12.12', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libnss3.so', [[0, 524288], [1048576, 524288]]], ['opt/kingsoft/wps-office/office6/libwpscloudsvrimp.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kstartpage/mui/default/icons_svg.data', [[0, 524288], [2621440, 1048576], [4194304, 524288]]], ['opt/kingsoft/wps-office/office6/mui/zh_CN/kso.qm', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libtbb.so.12.17', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kpluginrunner/libkpluginrunner.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libkdownload.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/ktipsmanager/libktipsmanager.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/khyperion/mui/default/icons_svg.data', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/qt/plugins/platformthemes/libqgtk3.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/imageformats/libqtiff.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/libQt5XmlKso.so.5.12.12', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kaccessbase/libkaccessbase.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kccsdk/libkccsdk.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/platforms/libqskia.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/addons/cef/libEGL.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libksolog.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/cef/locales/zh-CN.pak', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libnssutil3.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/qing/mui/default/icons_svg.data', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/libsmime3.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kextensionmgr/libkextensionmgr.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kprivilegerespack/mui/default/kprivilegeresource.data', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/khyperion/mui/zh_CN/icons_svg.data', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/khyperion/mui/default/theme/khyperion.kuip', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/imageformats/libqjpeg.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/imageformats/libqwdp.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/imageformats/libqwebp.so', [[0, 1048576]]], ['opt/kingsoft/wps-office/office6/libtcmalloc_minimal.so.4.6.3', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/mui/zh_CN/resource/splash/ent_background_2023_default_linux.png', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/platforminputcontexts/libfcitxplatforminputcontextplugin.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/cef/chrome_200_percent.pak', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/cef/resources.pak', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/cef/chrome_100_percent.pak', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kprivilegerespack/mui/zh_CN/kprivilegeresource.data', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/platforminputcontexts/libibusplatforminputcontextplugin.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libgcc_s.so.1', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/mui/zh_CN/qing.qm', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/mui/zh_CN/wpsoffice.qm', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/mui/zh_CN/prometheus_wpsoffice_res.rcc', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/liblibsafec.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/res/themes/uicontrol.kuip', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/ksolaunch', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kwpscloudskin/libkwpscloudskin.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kstartpage/mui/zh_CN/kstartpage.qm', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/platforms/libqxcb.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/mui/default/kdesign.rcc', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/kwpscloudskin/mui/default/theme/wpscloud.kuip', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/qt/plugins/iconengines/libqsvgicon.so', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/libqrencode.so.4.1.1', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/cfgs/product.dat', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/khyperion/mui/zh_CN/khyperion.qm', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgtk-3.so.0.2417.32', [[0, 7864320], [8388608, 524288]]], ['usr/lib/aarch64-linux-gnu/systemd/libsystemd-shared-257.so', [[0, 4718592]]], ['usr/lib/aarch64-linux-gnu/libcrypto.so.3', [[0, 1572864], [2097152, 524288], [3670016, 524288], [5242880, 1572864]]], ['usr/lib/aarch64-linux-gnu/libgio-2.0.so.0.8400.4', [[0, 2621440]]], ['usr/lib/aarch64-linux-gnu/libc.so.6', [[0, 2097152]]], ['usr/lib/aarch64-linux-gnu/libgnutls.so.30.40.3', [[0, 2621440]]], ['usr/lib/aarch64-linux-gnu/libglib-2.0.so.0.8400.4', [[0, 1572864]]], ['usr/lib/aarch64-linux-gnu/libcairo.so.2.11804.4', [[0, 1572864]]], ['usr/lib/aarch64-linux-gnu/libgdk-3.so.0.2417.32', [[0, 1572864]]], ['usr/lib/aarch64-linux-gnu/libX11.so.6.4.0', [[0, 1572864]]], ['usr/lib/aarch64-linux-gnu/libepoxy.so.0.0.0', [[0, 1572864]]], ['usr/lib/aarch64-linux-gnu/libfreetype.so.6.20.2', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libGL.so.1.7.0', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libGLdispatch.so.0.0.0', [[0, 524288], [1048576, 524288]]], ['usr/lib/aarch64-linux-gnu/libp11-kit.so.0.4.1', [[0, 524288], [1048576, 1048576]]], ['usr/lib/locale/locale-archive', [[0, 1048576], [2621440, 1048576]]], ['usr/lib/aarch64-linux-gnu/libpixman-1.so.0.44.0', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libm.so.6', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libsystemd.so.0.40.0', [[0, 1572864]]], ['usr/lib/aarch64-linux-gnu/libasound.so.2.0.0', [[0, 524288], [1048576, 524288]]], ['usr/lib/aarch64-linux-gnu/libzstd.so.1.5.7', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libgobject-2.0.so.0.8400.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libharfbuzz.so.0.61020.0', [[0, 1572864]]], ['usr/lib/aarch64-linux-gnu/libkrb5.so.3.3', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libpango-1.0.so.0.5600.3', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libmount.so.1.1.0', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libcups.so.2', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libblkid.so.1.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libdbus-1.so.3.38.5', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libjpeg.so.62.3.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libpcre2-8.so.0.14.0', [[0, 1048576]]], ['usr/lib/aarch64-linux-gnu/libxkbcommon.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgallium-25.0.7-2+deb13u1.so', [[0, 524288], [34603008, 524288]]], ['usr/lib/aarch64-linux-gnu/libgmp.so.10.5.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libhogweed.so.6.10', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgssapi_krb5.so.2.2', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libfontconfig.so.1.12.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libudev.so.1.7.10', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libnettle.so.8.10', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libunistring.so.5.2.0', [[0, 524288], [1572864, 524288]]], ['usr/lib/aarch64-linux-gnu/libnspr4.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libatk-bridge-2.0.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libselinux.so.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libatspi.so.0.0.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libpng16.so.16.48.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxml2.so.2.9.14', [[0, 524288], [1572864, 524288]]], ['usr/lib/aarch64-linux-gnu/libz3.so.4', [[0, 524288], [26738688, 524288]]], ['usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libGLX_mesa.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libseccomp.so.2.6.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgraphite2.so.3.2.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libcrypt.so.1.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libidn2.so.0.4.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libaudit.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb.so.1.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libGLX.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libk5crypto.so.3.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgdk_pixbuf-2.0.so.0.4200.12', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libexpat.so.1.13.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libbrotlicommon.so.1.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libtinfo.so.6.5', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libatk-1.0.so.0.25611.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libfribidi.so.0.4.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libtasn1.so.6.6.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-glx.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libz.so.1.3.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libdrm.so.2.124.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libICE.so.6.3.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXext.so.6.4.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libelf-0.192.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libpangoft2-1.0.so.0.5600.3', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libcloudproviders.so.0.3.6', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-xkb.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libavahi-client.so.3.2.9', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/perl-base/auto/POSIX/POSIX.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/liblzma.so.5.8.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libedit.so.2.0.75', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libbsd.so.0.12.2', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libwayland-cursor.so.0.23.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libuuid.so.1.3.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libdatrie.so.1.4.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libbz2.so.1.0.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXcursor.so.1.0.2', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgbm.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libffi.so.8.1.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libbrotlidec.so.1.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-randr.so.0.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXfixes.so.3.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-sync.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libpangocairo-1.0.so.0.5600.3', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXinerama.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libdl.so.2', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-xfixes.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libacl.so.1.1.2302', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgmodule-2.0.so.0.8400.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libcap.so.2.75', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXcomposite.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libkrb5support.so.0.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXdmcp.so.6.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libcap-ng.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libavahi-common.so.3.5.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libgthread-2.0.so.0.8400.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libsensors.so.5.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libdrm_amdgpu.so.1.124.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libresolv.so.2', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-shm.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libplds4.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libplc4.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXrender.so.1.3.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXdamage.so.1.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libthai.so.0.3.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libcairo-gobject.so.2.11804.4', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libkeyutils.so.1.10', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libX11-xcb.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/librt.so.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libwayland-egl.so.1.23.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-dri3.so.0.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-present.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libwayland-client.so.0.23.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXau.so.6.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxshmfence.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libpam.so.0.85.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxcb-render.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXxf86vm.so.1.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libmd.so.0.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libpthread.so.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXrandr.so.2.2.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libxkbcommon-x11.so.0.0.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libSM.so.6.0.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libXi.so.6.1.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libcom_err.so.2.1', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/libatomic.so.1.2.0', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/perl/5.40.1/auto/Time/HiRes/HiRes.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/perl-base/auto/Fcntl/Fcntl.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/perl-base/auto/Socket/Socket.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/perl-base/auto/IO/IO.so', [[0, 524288]]], ['usr/lib/aarch64-linux-gnu/perl-base/auto/File/Glob/Glob.so', [[0, 524288]]], ['usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', [[0, 1048576]]], ['usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', [[0, 1048576]]], ['usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf', [[0, 524288]]], ['usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf', [[0, 524288]]], ['usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf', [[0, 524288]]], ['usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf', [[0, 524288]]], ['usr/share/fonts/truetype/dejavu/DejaVuSansMono-Oblique.ttf', [[0, 524288]]], ['usr/share/fonts/truetype/dejavu/DejaVuSansMono-BoldOblique.ttf', [[0, 524288]]], ['opt/kingsoft/wps-office/office6/addons/cef/libcef.so', [[0, 131596288], [132120576, 4194304], [138412032, 524288], [139460608, 1048576], [141033472, 1572864], [143130624, 1572864], [167772160, 524288], [174063616, 9961472]]], ['opt/kingsoft/wps-office/office6/addons/cef/libvk_swiftshader.so', [[0, 2621440], [3145728, 524288], [4194304, 10485760], [15204352, 1572864]]], ['opt/kingsoft/wps-office/office6/addons/cef/libGLESv2.so', [[0, 6291456]]]]
        done=0
        due=0
        for rel,chunks in ranges:
            path=base/rel
            try:
                if path.resolve()!=path:continue
                with path.open('rb',buffering=0) as f:
                    st=os.fstat(f.fileno())
                    if not S_ISREG(st.st_mode) or st.st_uid or st.st_mode&0o022:continue
                    for start,length in chunks:
                        stop=min(start+length,st.st_size)
                        for pos in range(start,stop,524288):
                            size=min(stop-pos,524288)
                            if time.monotonic()>=end or done+size>536<<20:return
                            if done>=due:
                                if disabled.exists():return
                                if int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())>=60000:return
                                if int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])<3670016:return
                                while float(Path('/proc/pressure/io').read_text().split('avg10=')[1].split()[0])>6:
                                    if time.monotonic()>=end:return
                                    time.sleep(.65)
                                due=done+3145728
                            os.posix_fadvise(f.fileno(),pos,size,os.POSIX_FADV_WILLNEED)
                            done+=size
                            time.sleep(size/20971520)
            except OSError:continue
        update_file(runtime/'s800-office-cache38',str(done>>20))
    except (OSError,AttributeError,ValueError,IndexError):pass

def s37_warm():
    # Cooperate with the page cache. Don't launch background apps, touch user
    # documents, or hold any file pages resident. Only one pass per boot.
    import stat
    base='/opt/s800-office/runtime/opt/'
    buddy='/opt/workbuddy/runtime/opt/WorkBuddy/'
    files=[('/opt/s800-desktop-v11/look/bin/thunar',2),('/usr/lib/libthunarx-3.so.0',1),
           ('/usr/lib/libreoffice/program/libvcllo.so',8),
           ('/usr/lib/libreoffice/program/libswlo.so',10),
           ('/usr/lib/firefox/libxul.so',16),
           (base+'wechat/wechat',16),(base+'QQ/qq',16),
           (base+'kingsoft/wps-office/office6/libkshell.so',16),
           (base+'kingsoft/wps-office/office6/libwpscore.so',12),
           (buddy+'workbuddy',24),(buddy+'resources/app.asar',20),
           (base+'QQ/resources/app/wrapper.node',12)]
    try:
        os.nice(12)
        runtime=Path(os.environ['XDG_RUNTIME_DIR'])
        stamp=runtime/'s800-cache-37'
        boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        if stamp.exists() and stamp.read_text()[:64]==boot:return
        if int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])<2097152:return
        update_file(stamp,boot)
        for path,mb in files:
            try:
                with open(path,'rb',buffering=0) as f:
                    st=os.fstat(f.fileno())
                    if st.st_uid or st.st_mode & 0o022 or not stat.S_ISREG(st.st_mode):continue
                    for offset in range(0,min(st.st_size,mb<<20),2<<20):
                        os.posix_fadvise(f.fileno(),offset,2<<20,os.POSIX_FADV_WILLNEED)
                        time.sleep(.036)
            except OSError:continue
        s38_office_pages(runtime)
    except (AttributeError,OSError,KeyError,ValueError,IndexError):return


def s37_group(key,name):
    text=(key+' '+name).lower()
    if re.search('wechat|weixin|qq|微信|会议|钉钉|飞书|腾讯|邮件|mail|通讯|聊天',text):return '沟通'
    if re.search('writer|office|wps|word|pdf|工作|办公|表格|演示|文档|文稿|笔记|workbuddy|codex|calc|impress|便笺',text):return '办公'
    if re.search('相机|照片|播放器|音乐|相册|视频|音频|录音|图像|绘图|vlc|photo|audio|video|music|camera',text):return '影音'
    if key in START_SETTINGS or re.search('设置|管理器|控制|回收站|任务|系统|此电脑|更新|路由|个性化|网络|设备|蓝牙',text):return '系统'
    return '工具'


def s37_theme(source,dark,accent):
    # Change only CSS colour values. Leave selectors, icons, user accents
    # and alpha intact. Preserve white text on action buttons and artwork.
    if dark:
        def tint(m):
            raw=m.group(0)
            if raw.lower()==accent.lower() or raw.startswith('rgba(0,0,0,'):return raw
            if raw[0]=='#':
                hexval=raw[1:]
                if len(hexval)==3:hexval=''.join(x+x for x in hexval)
                rgb=[int(hexval[i:i+2],16) for i in (0,2,4)]
            else:rgb=list(map(int,m.groups()))
            r,g,b=rgb
            if max(rgb)-min(rgb)>98:return raw
            l=(r*3+g*6+b)/10
            if l>=252:c=(36,40,51)
            elif l>=236:c=(31,35,45) if max(rgb)-min(rgb)<9 else (46,59,80)
            elif l>=205:c=(64,73,91)
            elif l>=165:c=(103,119,144)
            elif l>=105:c=(166,181,201)
            elif l>=68:c=(190,202,221)
            else:c=(235,241,250)
            return ('#%02x%02x%02x'%c if raw[0]=='#' else 'rgba(%d,%d,%d,'%c)
        def block(m):
            return re.sub(r'#(?:[\da-fA-F]{6}|[\da-fA-F]{3})\b|rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,',tint,m.group())
        source=re.sub(r'\{[^{}]*\}',block,source)
        source+="""
        .bar, .card, .taskmenu, .traygrid { background-color:#202431; border-color:#42495b; }
        .m6label, .appsearch, .control entry, .control spinbutton { color:#eef2fa; }
        .muted, .hint, .caption { color:#b6c3d8; }
        .bgpick.selected .m6label, .gallery-select .m6label, .wallpick.selected .m6label { color:#b5d9ff; }
        .m6button:hover, .optionbtn:hover, .results row:hover { background-color:#354158; }
        .m6button.selected, .results row:selected, .nav.selected { background-color:#354c70; }
        .primary .m6label, .primary:hover .m6label, .swatch label, .quickkey.connected label,
        .calendar .today, .closebtn:hover label { color:white; }
        .appsearch, .control entry { background-color:#171b25; border-color:#4f5971; }
        .card,.taskmenu,.traygrid { box-shadow:0 9px 24px rgba(0,0,0,.29); }
        """
    return source+"""
    .card, .taskmenu, .traygrid { border-radius:14px; }
    .optionbtn, .optionbg, .notifyrow { border-radius:10px; }
    .listbtn, .quickkey, .results row, .trayitem, .bar .m6button { border-radius:8px; }
    .listbtn { padding:7px 11px; }
    .m6button:active, .bar .m6button:active { transition:none; background-color:alpha(@ACCENT@,.22); }
    .m6button:focus, .appsearch:focus { border-color:@ACCENT@; }
    .m6button.category37 { padding:5px 10px; border-radius:8px; }
    .category37.selected { box-shadow:inset 0 -2px @ACCENT@; }
    .section, .prefhead { font-weight:600; }
    .trayhead37 { margin:3px 8px 8px 8px; font-size:13px; }
    """.replace('@ACCENT@',accent)


class Experience37:
    def night37(self):
        mode=self.cfg.get('appearance')
        return mode=='dark' or (mode=='auto' and not 7<=time.localtime().tm_hour<19)

    def theme37(self,key,personal=True):
        if key not in ('light','dark','auto'):return
        if not personal:self.hide()
        self.cfg['appearance']=key
        self.save()
        self.apply_style()
        if personal:self.goto('personal')

    def appearance37(self,body):
        pack(body,label('桌面外观','prefhead'))
        group=pack(body,box(gap=8))
        for key,title in [('light','浅色'),('dark','深色'),('auto','跟随时间')]:
            b=pack(group,btn(title,lambda k=key:self.theme37(k),'category37'))
            mark(b,'selected',self.cfg.get('appearance','light')==key)

    def sections37(self,controls):
        self.section=pack(controls,box(gap=4),True)
        self.groups37={}
        for name in ('全部','办公','沟通','影音','工具','系统'):
            b=pack(self.section,btn(name,lambda k=name:self.group37(k),'category37'))
            self.groups37[name]=b
            mark(b,'selected',name=='全部')
        self.section.show_all()

    def group37(self,name):
        for k,b in self.groups37.items():mark(b,'selected',k==name)
        for item in self.all_rows:item.weight=0 if name=='全部' or item.kind37==name else 3
        self.all_list.invalidate_filter()
        first=next((item for item in self.all_rows if item.weight<3),None)
        if first:self.all_list.select_row(first)
        else:self.all_list.unselect_all()
        self.all_scroll.cancel_step()
        self.all_scroll.get_vadjustment().set_value(0)

    def matches37(self,q,scope):
        index=(q,scope)
        if index in self.fast37:return self.fast37[index]
        parts=q.split()
        matches=[]
        for key,fold,lookup,kind in self.search_catalog:
            if scope not in ('all',kind):continue
            rank=app_rank(q,parts,key,fold,lookup)
            if rank<3:matches.append((rank,key))
        matches.sort(key=lambda pair:pair[0])
        if len(q)<=64:
            if len(self.fast37)>=48:self.fast37.pop(next(iter(self.fast37)))
            self.fast37[index]=matches
        return matches

    def grouped37(self,entries):
        # Keep the same latest 20 notifications and individual actions.
        groups={}
        for n,record in sorted(entries.items(),reverse=True)[:20]:
            groups.setdefault(record[1],[]).append((n,record))
        for name,items in groups.items():
            if len(items)>1:
                pack(self.notification_box,label(name[:18]+'  ·  '+str(len(items))+' 条','section'))
            yield from items

    def popup37(self,kind,version,x):
        if not hasattr(self,'versions37'):self.versions37={}
        old=self.popup_cache.get(kind)
        compatible=old and self.versions37.get(kind)==version
        if compatible:
            if x is not None:
                width=self.menuWidth37
                left=max(10,min(self.monitor_size()[0]-width-14,round(x)-width//2))
                LS.set_margin(old,EDGE.LEFT,left)
            if self.overlay!=old:self.pop(kind,None)
            return True
        if old:
            if self.overlay==old:self.hide()
            self.popup_cache.pop(kind).destroy()
        self.versions37[kind]=version
        return False


LIFE63=Path('/opt/s800-life')
def profile63():
    try:return json.loads((LIFE63/'profile.json').read_bytes())
    except (ValueError,OSError):return dict(first=False,name='本地账户',password=False)
def rpc63(op,**fields):
    if TEST:raise ValueError('独立桌面不操作正式设备')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as c:
        c.settimeout(16);c.connect(str(LIFE63/'control.sock'))
        c.sendall(json.dumps(dict(op=op,**fields)).encode()+b'\n')
        ans=json.loads(c.makefile('rb').readline(8192))
        if 'error' in ans:raise ValueError(ans['error'])
        return ans['ok']
def keypad78(w,e):
    if e.state & (Gdk.ModifierType.CONTROL_MASK|Gdk.ModifierType.MOD1_MASK|Gdk.ModifierType.SUPER_MASK|Gdk.ModifierType.SHIFT_MASK):
        return False
    key=Gdk.keyval_name(e.keyval)
    digits=('KP_Insert','KP_End','KP_Down','KP_Next','KP_Left','KP_Begin','KP_Right','KP_Home','KP_Up','KP_Prior')
    if key in digits:value=str(digits.index(key))
    elif key in ('KP_Page_Down','KP_Page_Up'):value='3' if key=='KP_Page_Down' else '9'
    elif key and key.startswith('KP_') and key[3:] in tuple('0123456789'):value=key[3:]
    else:return False
    if not w.get_editable():return False
    w.delete_selection()
    w.set_position(w.insert_text(value,w.get_position()))
    return True
def password63(parent,hint):
    w=pack(parent,Gtk.Entry())
    w.set_placeholder_text(hint);w.set_visibility(False)
    if '路由管理密码' in hint:w.set_max_length(64)
    w.connect('key-press-event',keypad78)
    w.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    w.get_accessible().set_name(hint)
    return w
# The setup sheet covers the global XWayland IM panel. Use an independent
# local IBus engine for name suggestions. Only lookup keys are sent, never
# the name, pasted text or either password. Keep D-Bus and decoding off GTK.
def setup_lookup64(jobs,deliver):
    import queue
    ctx=GLib.MainContext.new()
    ctx.push_thread_default()
    conn=path=sub=None
    bus='org.freedesktop.IBus.Libpinyin'
    table=[]
    def send(obj,iface,op,sig=None,*args):
        return conn.call_sync(bus,obj,'org.freedesktop.IBus.'+iface,op,
            GLib.Variant(sig,args) if sig else None,None,
            Gio.DBusCallFlags.NO_AUTO_START,1200,None)
    def engine(op,sig=None,*args):
        return send(path,'Engine',op,sig,*args)
    def collect(c,owner,p,iface,kind,params):
        if kind=='UpdateLookupTable':
            # Reading the entire GVariant can decode thousands of entries.
            rows=params.get_child_value(0).get_variant().get_child_value(7)
            table[:]=[rows.get_child_value(i).get_variant().get_child_value(2).get_string()
                       for i in range(min(60,rows.n_children()))]
        elif kind=='HideLookupTable':
            table.clear()
    try:
        conn=Gio.DBusConnection.new_for_address_sync(os.environ['IBUS_ADDRESS'],
            Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT|Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,None,None)
        conn.set_exit_on_close(False)
        path=send('/org/freedesktop/IBus/Factory','Factory','CreateEngine','(s)','libpinyin').unpack()[0]
        sub=conn.signal_subscribe(bus,'org.freedesktop.IBus.Engine',None,path,None,Gio.DBusSignalFlags.NONE,collect)
        engine('SetCapabilities','(u)',15)
        engine('Enable')
        engine('FocusIn')
        current=''
        while True:
            req=jobs.get()
            while req is not None:
                try:req=jobs.get_nowait()
                except queue.Empty:break
            if req is None:return
            serial,word=req
            if not word.startswith(current):
                engine('Reset')
                current=''
                table.clear()
            for k in word[len(current):]:
                engine('ProcessKeyEvent','(uuu)',ord(k),0,0)
                while ctx.iteration(False):pass
                current+=k
                if not jobs.empty():break
            if current==word:
                GLib.idle_add(deliver,serial,tuple(table))
    except (GLib.Error,OSError,KeyError,ValueError,TypeError,IndexError):
        GLib.idle_add(deliver,-1,())
    finally:
        if conn:
            if sub:conn.signal_unsubscribe(sub)
            if path:
                try:send(path,'Service','Destroy')
                except GLib.Error:pass
            conn.close(None,None,None)
        ctx.pop_thread_default()

class SetupName64:
    def __init__(self,parent):
        import queue,threading
        self.dead=self.failed=False
        self.zh=True
        self.serial=self.start=self.page=0
        self.raw=''
        self.words=()
        self.queued=None
        self.after=[]
        self.jobs=queue.Queue()
        row=pack(parent,box(gap=8))
        name=self.entry=pack(row,Gtk.Entry(),True)
        name.set_property('im-module','gtk-im-context-simple')
        name.set_placeholder_text('用户名')
        name.set_max_length(24)
        name.get_accessible().set_name('本地账户名称')
        self.mode=pack(row,btn('',self.toggle,'ime64'))
        self.mode.get_accessible().set_name('切换中文拼音和英文')
        self.hint=label('','error63',limit=37)
        this=self.candidates=box('compose64',v=True)
        this.set_no_show_all(True)
        this.set_size_request(-1,40)
        self.strip=pack(this,box('strip64',gap=3))


        self.choices=[]
        for j in range(5):
            b=pack(self.strip,btn(label('','',.5,5),lambda i=j:self.select(i),'candidate64'),True)
            b.set_can_focus(False)
            self.choices.append(b)
        self.pages=[]
        for sign,title in [(-1,'‹'),(1,'›')]:
            b=pack(self.strip,btn(title,lambda i=sign:self.turn(i),'candidate64'))
            b.set_can_focus(False)
            b.get_accessible().set_name('上一页' if sign<0 else '下一页')
            self.pages.append(b)
        self.strip.set_no_show_all(True)
        name.connect('key-press-event',self.key)
        name.connect('button-press-event',self.literal)
        name.connect('destroy',self.stop)
        self.render()
        threading.Thread(target=setup_lookup64,args=(self.jobs,self.answer),daemon=True).start()
    def stop(self,*_):
        self.dead=True
        self.jobs.put(None)
    def render(self):
        self.mode.get_child().set_text('中' if self.zh else '英')





        if self.words:
            for i,b in enumerate(self.choices):
                j=self.page+i
                b.set_sensitive(j<len(self.words))
                b.get_child().set_text(str(i+1)+' '+self.words[j] if j<len(self.words) else '')
            self.pages[0].set_sensitive(self.page>0)
            self.pages[1].set_sensitive(self.page+5<len(self.words))
            for b in self.choices+self.pages:b.show_all()
        self.strip.set_visible(bool(self.words))
        self.candidates.set_visible(bool(self.words))


    def change(self,s):
        w=self.entry
        if not self.raw:
            w.delete_selection()
            self.start=w.get_position()
        old=w.get_text()
        end=self.start+len(self.raw)
        if len(old)-len(self.raw)+len(s)>24:
            self.hint.set_text('名称最多 24 个字，请先选字或删除多余字符')
            return
        w.set_text(old[:self.start]+s+old[end:])
        w.set_position(self.start+len(s))
        self.raw=s
        self.serial+=1
        self.words=()
        self.page=0
        self.queued=None
        self.render()
        if s:self.jobs.put((self.serial,s))
    def literal(self,*_):
        if _ and self.queued is not None:return True
        self.raw=''
        self.serial+=1
        self.words=()
        self.queued=None
        self.render()
        return False
    def toggle(self):
        if self.failed or self.queued is not None:return
        self.zh=not self.zh
        self.literal()
        self.entry.grab_focus_without_selecting()
    def answer(self,serial,words):
        if self.dead:return False
        if serial<0:
            self.zh=False
            self.failed=True
            self.literal()
            self.mode.set_sensitive(False)
            self.hint.set_text('拼音不可用，已切换到英文')
            self.replay()
        elif serial==self.serial:
            self.words=words
            choice=self.queued
            self.queued=None
            self.render()
            if choice is not None and words:self.select(choice)

            if choice is not None:self.replay()
        return False
    def turn(self,step):
        page=self.page+step*5
        if 0<=page<len(self.words):
            self.page=page
            self.render()
    def select(self,i):
        if not self.words:
            self.queued=i
            self.render()
            return
        if self.page+i>=len(self.words):return
        w=self.entry
        text=w.get_text()
        word=self.words[self.page+i]
        new=text[:self.start]+word+text[self.start+len(self.raw):]
        if len(new)>24:
            self.hint.set_text('名称最多 24 个字')
            return
        w.set_text(new)
        w.set_position(self.start+len(word))
        self.literal()
    def replay(self):
        todo,self.after=self.after,[]
        if self.dead:return
        for ev in todo:
            if not self.key(self.entry,ev):
                ch=Gdk.keyval_to_unicode(ev.keyval)
                if ch and chr(ch).isprintable():
                    pos=self.entry.get_position()
                    self.entry.set_position(self.entry.insert_text(chr(ch),pos))
    def key(self,w,e):
        k=e.keyval
        if self.queued is None and Gdk.keyval_name(k) and Gdk.keyval_name(k).startswith('KP_'):
            if self.raw:self.literal()
            if keypad78(w,e):return True
        if not self.zh:return False
        if e.state & (Gdk.ModifierType.CONTROL_MASK|Gdk.ModifierType.MOD1_MASK|Gdk.ModifierType.SUPER_MASK):
            if self.queued is not None:return True
            if self.raw:self.literal()
            return False
        if k in (Gdk.KEY_Shift_L,Gdk.KEY_Shift_R):return False
        if self.queued is not None:
            if k==Gdk.KEY_Escape:
                self.after.clear()
                self.change('')
            elif len(self.after)<48:
                self.after.append(e.copy())
                self.render()
            return True
        if 97<=k<=122 or (self.raw and k==39):
            self.change(self.raw+chr(k))
            return True
        if not self.raw:return False
        if k in (Gdk.KEY_KP_Enter,Gdk.KEY_Return):
            self.literal()
        elif k==Gdk.KEY_Escape:self.change('')
        elif k==Gdk.KEY_BackSpace:self.change(self.raw[:-1])
        elif k==32 or 49<=k<=53:self.select(0 if k==32 else k-49)
        elif k in (Gdk.KEY_Page_Up,Gdk.KEY_minus):self.turn(-1)
        elif k in (Gdk.KEY_Page_Down,Gdk.KEY_equal):self.turn(1)
        elif k in (Gdk.KEY_Tab,Gdk.KEY_ISO_Left_Tab):
            self.literal()
            return False
        else:
            self.literal()
            return False
        return True

class Delivery63:
    wizard63=None
    def first63(self,step=0):
        if not profile63()['first'] or self.wizard63 or TEST:return
        self.hide()
        win=self.wizard63=layer('setup',LS.Layer.OVERLAY,(EDGE.TOP,EDGE.BOTTOM,EDGE.LEFT,EDGE.RIGHT),-1,True)
        win.set_name('s63')
        win.connect('delete-event',lambda *_:True)
        sheet=Gtk.CssProvider()
        sheet.load_from_data(b'''
#s63 { background-color:#101733; background-image:url("file:///opt/s800-desktop-v11/look/wallpapers/TsingWin-Tide.png");background-position:center;background-size:cover;}
#s63 .welcome63 { background-color:rgba(250,252,255,.98); border-radius:22px; padding:36px 42px; box-shadow:0 15px 45px rgba(8,20,52,.20); }
#s63 label { color:#182444;font-size:15px; }
#s63 .eyebrow63 { color:#5852ac; font-size:14px;font-weight:700;letter-spacing:1px; }
#s63 .title63 { font-size:30px;font-weight:700;letter-spacing:1px; }
#s63 .muted { color:#5b677f; font-size:14px; }
#s63 .line63 { color:#354266; background-color:#ecf0fa;border-radius:10px; padding:16px; }
#s63 entry { min-height:38px; border:1px solid #cbd3e7; border-radius:9px; color:#13244a;background:#ffffff; padding:0 12px; }
#s63 entry:focus { border-color:#604fd1; }
#s63 button { min-height:38px; border-radius:9px;padding:1px 20px;background:#e8ecf6;border:0; }
#s63 button:hover {background:#dbe2f3;}
#s63 button.primary { background:#5146bf; color:white; }
#s63 button.primary:hover { background:#4134ac; }
#s63 button.primary label {color:white;}
#s63 button.ime64 { background:#edeaff; padding:0 12px; min-width:25px; }
#s63 button.ime64 label { color:#5041aa; font-size:14px; }
#s63 .compose64 { background:#f0f2fc; border-radius:9px; padding:3px 9px; }
#s63 .compose64 button { min-height:34px; min-width:25px; padding:0 5px; background:transparent; }
#s63 .compose64 button:first-child, #s63 .compose64 button:hover { background:#dad7fc; }
#s63 .compose64 button:disabled label { color:#959aa8; }
#s63 .compose64 button label {font-size:15px;}
#s63 .error63 {color:#ac2743;font-size:14px;}
''')
        Gtk.StyleContext.add_provider_for_screen(win.get_screen(),sheet,Gtk.STYLE_PROVIDER_PRIORITY_USER+1)
        def release(*_):
            Gtk.StyleContext.remove_provider_for_screen(win.get_screen(),sheet)
            if self.wizard63 is win:self.wizard63=None
        win.connect('destroy',release)
        root=box(v=True);win.add(root)
        card=pack(root,box('welcome63',v=True,gap=15))
        card.set_halign(A.CENTER);card.set_valign(A.CENTER);root.set_valign(A.CENTER)
        card.set_size_request(510,-1)
        badge=pack(card,box(gap=12))
        pack(badge,label('TsingWin·MINIAI','eyebrow63'),True)

        stage=pack(card,box(v=True,gap=12))
        def show(n):
            win.name64=None
            clear(stage)
            pack(stage,label(('欢迎使用 MINIAI','连接网络','创建本地账户','设置路由管理密码')[n],'title63'))
            bar=box(gap=9)
            if n==0:

                claim=profile63().get('router_setup',False)
                steps=([('keys','设置路由管理密码')] if claim else [])+[('lan','连接网络'),('user','创建本地账户')]
                for im,title in steps:
                    b=pack(stage,box('line63',gap=13));pack(b,icon(im,25));pack(b,label(title))
                end(bar,btn('开始设置',lambda:show(3 if claim else 1),'primary'))
            elif n==3:
                pack(stage,label('用于路由管理和 SSH（root），与本地登录密码分开。','muted'))
                p=password63(stage,'路由管理密码（8 至 64 位）')
                q=password63(stage,'再次输入路由管理密码')
                error=pack(stage,label('','error63'))
                error.set_no_show_all(True)
                def warn(message):
                    error.set_text(message)
                    error.set_visible(bool(message))
                for field in (p,q):
                    field.set_property('im-module','gtk-im-context-simple')
                    field.connect('changed',lambda *_:warn(''))
                p.connect('activate',lambda *_:q.grab_focus())
                def back():
                    p.set_text('');q.set_text('');show(0)
                def claim_now(*_):
                    if not stage.get_sensitive():return
                    value=p.get_text()
                    if not re.fullmatch(r'[!-~]{8,64}',value):
                        warn('请输入 8 至 64 位英文、数字或符号');p.grab_focus();return
                    if q.get_text()!=value:
                        warn('两次密码不一致');q.grab_focus();return
                    stage.set_sensitive(False)
                    payload={'secret':value}
                    def submit():
                        try:return self.submit63('router_setup',payload)
                        finally:payload.clear()
                    def after(result):
                        if not win.get_visible():return
                        stage.set_sensitive(True)
                        p.set_text('');q.set_text('')
                        if result[0] or not profile63().get('router_setup',True):show(1)
                        else:warn(result[1]);p.grab_focus()
                    self.s25_job('设置路由管理密码',submit,after)
                pack(bar,self.s25_button('上一步',back))
                end(bar,btn('确认并继续',claim_now,'primary'))
                q.connect('activate',claim_now)
            elif n==1:
                msg=pack(stage,label('正在检查本机网络…','line63'))
                alive=[True]
                msg.connect('destroy',lambda *_:alive.clear())
                def probe():
                    if not alive or not msg.get_parent():return False
                    def work():
                        try:net=rpc63('link80')
                        except Exception:
                            try:net=rpc63('check')['net']
                            except Exception:net={}
                        GLib.idle_add(done,net)
                    threading.Thread(target=work,daemon=True).start()
                    return False
                def done(net):
                    if not alive or not msg.get_parent():return False
                    if net.get('wired_addr'):text='以太网已连接  ·  '+net['wired_addr']
                    elif net.get('addr'):text='Wi-Fi 已连接' if 'wired' in net else '网络已连接'
                    elif net.get('wired') or net.get('link'):text='网线已接入，正在获取 IP 地址…'
                    elif net:text='未连接网络，可离线继续'
                    else:text='正在检查网络…'
                    msg.set_text(text)
                    GLib.timeout_add(3000 if net.get('addr') else 1200,probe)
                    return False
                probe()
                def wifi():
                    clear(stage)
                    self.wifi47(stage,lambda:show(1))

                pack(bar,self.s25_button('上一步',lambda:show(0)))
                end(bar,btn('继续',lambda:show(2),'primary'));end(bar,self.s25_button('选择 Wi-Fi',wifi))
            else:

                input64=SetupName64(stage);name=input64.entry;win.name64=input64
                p=password63(stage,'密码（可选）')
                stage.remove(p)
                overlay=pack(stage,Gtk.Overlay())
                overlay.add(p)
                overlay.add_overlay(input64.candidates)
                def leave_name(*_):
                    if not input64.dead and input64.raw and input64.queued is None:input64.literal()
                    return False
                p.connect('focus-in-event',leave_name)
                q=password63(stage,'再次输入密码')
                q.connect('focus-in-event',leave_name)
                for secret in (p,q):secret.set_property('im-module','gtk-im-context-simple')
                err=pack(stage,input64.hint)
                err.set_no_show_all(True)
                err.connect('notify::label',lambda w,*_:w.set_visible(bool(w.get_text())))
                for field in (name,p,q):field.connect('changed',lambda *_:err.set_text(''))
                def finish(*_):
                    if input64.raw:
                        err.set_text('请先按空格选字，或按回车保留拼音')
                        name.grab_focus_without_selecting()
                        return
                    if p.get_text()!=q.get_text():err.set_text('两次密码不一致');return
                    if not name.get_text().strip():err.set_text('请输入用户名');return
                    data=dict(name=name.get_text(),new=p.get_text())
                    stage.set_sensitive(False)
                    def done(v):
                        if not win.get_visible():return
                        stage.set_sensitive(True)
                        if not v[0]:err.set_text(v[1]);return
                        win.destroy()
                    self.s25_job('创建账户',lambda:self.submit63('setup',data),done)
                pack(bar,self.s25_button('上一步',lambda:show(1)))
                end(bar,btn('进入桌面',finish,'primary'));q.connect('activate',finish)
            pack(stage,bar)
            stage.show_all()
            if n==2:name.grab_focus()
            if n==3:p.grab_focus()
        show(3 if step and profile63().get('router_setup') else step);win.show_all()
    def submit63(self,verb,data):
        try:return True,rpc63(verb,**data)
        except ValueError as e:return False,str(e)
        except Exception:return False,'服务暂未就绪，请稍后再试'
    def dialog63(self,op):
        if self.present_modal():return
        user=profile63()
        title,msg,go={
            'factory':('恢复桌面出厂设置','删除本机桌面账户、个人文件、登录信息和应用设置。个人目录中的应用也会删除。保留路由配置。完成后进入首次开机向导。','清空并重置'),
            'keep':('保留个人文件重置','保留桌面、下载、文档、图片、音乐、视频等常用目录中的普通文件。其余个人资料、隐藏文件、快捷方式和应用数据将删除。登录密码和网络保留。','保留文件并重置'),
            'account':('本地账户','新密码留空将关闭登录密码。开机和 Win + L 锁屏共用此密码。','保存'),
            'repair':('重启桌面','将关闭所有窗口，保留个人数据和设置。请先保存工作。','重启桌面'),
            'network':('重新加载网络','重新加载当前网络设置及域名解析服务，连接可能短暂中断。','立即修复')}[op]
        d=Gtk.Dialog(title=title,transient_for=self.settings,modal=True,destroy_with_parent=True)
        d.set_decorated(False)
        b=pack(d.get_content_area(),box('hubdialog',v=True,gap=11));b.set_size_request(424,-1)
        pack(b,label(title,'hubtitle'))
        desc=pack(b,label(msg,'muted'));desc.set_line_wrap(True);desc.set_max_width_chars(36);desc.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        data={}
        if op=='account':
            data['name']=pack(b,Gtk.Entry());data['name'].set_text(user['name']);data['name'].set_max_length(24);data['name'].connect('key-press-event',keypad78)
        if user['password']:data['old']=password63(b,'当前登录密码')
        if op=='account':
            data['new']=password63(b,'新密码（可选，留空关闭登录密码）')
            repeat=password63(b,'再次输入新密码')
        destructive=op in ('factory','keep')
        if destructive:
            ack=pack(b,Gtk.CheckButton(label='已保存工作并备份资料，同意关闭所有应用'))
            word='MINIAI' if op=='factory' else 'RESET'
            typed=pack(b,Gtk.Entry());typed.set_placeholder_text('请输入“'+word+'”以确认')
        err=pack(b,label('','muted'));buttons=pack(b,box(gap=9))
        def perform(*_):
            payload={k:w.get_text() for k,w in data.items()}
            if op=='account' and payload['new']!=repeat.get_text():err.set_text('两次密码不一致');return
            if destructive and (not ack.get_active() or typed.get_text().strip().upper()!=word):err.set_text('请勾选备份确认并输入“'+word+'”');return
            b.set_sensitive(False);payload['confirmed']=op
            def done(v):
                ok,text=v
                if not ok:
                    if d.get_visible():b.set_sensitive(True);err.set_text(text)
                    return
                d.destroy();notice(title,text)
                if op=='account' and self.settings:
                    self.user63.set_text(profile63()['name'])
                    self.goto('accounts')
            self.s25_job(title,lambda:self.submit63(op,payload),done)
        end(buttons,btn(go,perform,'primary'))
        cancel=end(buttons,self.s25_button('取消',d.destroy))
        d.show_all();cancel.grab_focus()
    def s25_accounts(self):
        u=profile63()
        self.hub_intro('user',u['name'],None)
        b=self.s25_group('登录选项')
        self.s25_row(b,'user','名称和密码','密码登录' if u['password'] else '自动登录，无密码',self.s25_button('更改',lambda:self.dialog63('account')))
        self.s25_row(b,'clock','Win + L','需要密码才能返回' if u['password'] else '按键或点击即可返回',self.s25_button('立即锁屏' if u['password'] else '锁屏',self.standby))
        b=self.s25_group('安全与恢复')
        self.s25_row(b,'restore','重置此电脑',None,self.s25_button('恢复选项',lambda:self.goto('rescue')))
    def recover63(self):
        self.hub_intro('restore','系统恢复','重置前请将重要文件备份到其他设备')
        b=self.s25_group('重置此电脑')
        self.s25_row(b,'files','保留个人文件',None,self.s25_button('重置选项',lambda:self.dialog63('keep')))
        self.s25_row(b,'restore','恢复桌面出厂设置','清空个人内容，保留路由配置',self.s25_button('开始重置',lambda:self.dialog63('factory')))
        b=self.s25_group('故障排除')
        self.s25_row(b,'taskmgr','桌面自动恢复',None,self.s25_button('重启桌面',lambda:self.dialog63('repair')))
        l=self.s25_row(b,'lan','网络诊断','未检查')
        template=self.s25_row(b,'disk','恢复模板','未检查')
        def result(v):
            net=v['net'];keys={'link':'连接','addr':'地址','route':'路由','dns':'DNS'}
            missing=[title for k,title in keys.items() if not net[k]]
            l.set_text('请检查 '+'、'.join(missing) if missing else '正常')
            template.set_text('校验正常' if v['template'] else '异常，请联系维护人员')
        parent=l.get_parent().get_parent()
        def check():
            l.set_text('正在检查…')
            self.s25_job('网络诊断',lambda:rpc63('check'),result,b)
        end(parent,self.s25_button('运行检查',check))
        self.s25_row(b,'lan','重新加载网络',None,self.s25_button('修复网络',lambda:self.dialog63('network')))
    def updates63(self):
        b=self.s25_group('维护')
        self.s25_row(b,'restore','系统恢复',None,self.s25_button('打开',lambda:self.goto('rescue')))
        self.s25_row(b,'monitor','设备管理',None,self.s25_button('设备状态',lambda:self.goto('devices')))

class Desktop(Gtk.Application,Experience37,Delivery63,Apps54,Suite25,ComputerView,PowerPanel,DesktopActions,PointerPage,WallpaperPage,WindowExperience,DesktopPlus,SystemHub,UpdatePage,TaskCards):
    def __init__(self):
        super().__init__(application_id='local.m6.Desktop',flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.cfg=params()
        self.overlay=None
        self.opened=''
        self.settings=None
        self.versions={}
        self.tasks={}
        self.links={}
        self.waiting=set()
        self.groups={}
        self.apps=OrderedDict(APPS)
        self.visible_ids=[]
        self.active_key=None
        self.buddy_focus=WorkBuddyFocus()
        self.desktop_windows=[]
        self.popup_stamp=0
        self._redraw=0
        self._active_idle=0
        self.drag_pin=None
        self._task_order=[]
        self.opening={}
        self._search_serial=0
        self._pending_files=None
        self._loading_search=None
        self._enter_after_search=None
        self._start_page=0
        self.dismissed_notices=set()
        self.notice_token=0
        self.notice_listener=0
        self.tray=None
        self.wb_key=None
        self.hold()
    def do_startup(self):
        Gtk.Application.do_startup(self)
        if not LS.is_supported() or os.getuid()==0:raise RuntimeError("需要用户 Wayland 会话")
        # A replacement panel can inherit an older environment from its supervisor.
        try:
            pref=pointerkit().readrec()
            if pref:os.environ.update(XCURSOR_THEME=pref['theme'],XCURSOR_SIZE=str(pref['spec']['size']))
        except Exception:logging.exception('Pointer preference unavailable')
        self.css=Gtk.CssProvider()
        self.apply_style(True)
        self.bar=layer('panel',LS.Layer.TOP,(EDGE.BOTTOM,EDGE.LEFT,EDGE.RIGHT),self.cfg['bar'])
        self.add_window(self.bar)
        self.screen=Xfw.Screen.get_default()
        self.screen.connect('window-opened',self.on_window)
        self.screen.connect('window-closed',self.on_close)
        self.screen.connect('active-window-changed',self.queue_active)
        for w in self.screen.get_windows():self.on_window(self.screen,w)
        self.screen.connect('window-opened',self.editor_opened)
        for name in ['start','search','quick','date','personal','settings','windows','desktop',
                     'graphics','taskbar','startsettings','network','defaults','keys','about','display','soundout','computer','pointer','devices','runtime','updates',
                     *SUITE_SEARCH,'clipdesk','recorddesk','input','reload','quit','menu','refresh','run','power','powercheck','standby','hide']+[f'slot{i}' for i in range(1,10)]+[f'new{i}' for i in range(1,10)]:
            a=Gio.SimpleAction.new(name,None)
            a.connect('activate',lambda _,p,n=name:self.command(n))
            self.add_action(a)
        packages=Gio.SimpleAction.new('manage-package',GLib.VariantType.new('s'))
        packages.connect('activate',self.manage73)
        self.add_action(packages)
        self.vol=60; self.muted=False;self.linked=False;self.sink=''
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
        self.connect_keys()
        self.watch_idle()
        self.connect_files()
        self.sync_sound()
        self.watch_sound()
        self.connect_guard()
        bind_ui()
        GLib.timeout_add_seconds(2,self.check_link)
        GLib.timeout_add_seconds(15,self.keep_alive)
        self.ready_path=RUN/'m6-shell.ready'
        self.ready_path.write_text(str(os.getpid())+'\n')
        self.apps_monitor=Gio.AppInfoMonitor.get()
        self.apps_monitor.connect("changed",lambda *_:self.reload_apps())
        later(120,self.prime)
        if not TEST:
            import threading as warmthread
            later(5000,lambda:warmthread.Thread(target=s37_warm,daemon=True).start())
        self.setup_tray()
        self.desktop_extras_init()
        later(420,self.s25_init)
        later(620,self.first63)
        later(330,self.power_probe,True)
        # A clean machine needs no print daemon until a printer is added.
        if OFFICE_READY and not TEST and Path('/etc/cups/printers.conf').is_file() and os.access(OFFICE_BIN.parent/'printer',os.X_OK):
            later(2100,run,str(OFFICE_BIN.parent/'printer'),'--ensure')
        for sig in (signal.SIGTERM,signal.SIGINT):
            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT,sig,self.exit_shell)
    def do_activate(self):
        pass
    def apply_style(self,install=False):
        accent=self.cfg['accent']
        src=(UI/'shell.css').read_text().replace('@ACCENT@',accent)
        src+='\n.metric,.gpuvideo { background:#fff; border-radius:10px; border:1px solid #dbe4ef; }\n.metric { padding:8px 13px; }\n.metricname { font-weight:600;color:#293e58; font-size:10pt; }\n.metricval { font-weight:600;font-size:13pt;color:#142c4c; }\n.metriccap { color:#52677f; font-size:9pt; }\n.gpumachine {padding:1px 2px 7px;}\n.gpuvideo {padding:8px 15px;margin-top:2px;}\n.hwyes,.hwno {padding:5px 10px;border-radius:15px;font-size:9pt;font-weight:500;}\n.hwyes {background:#dbf3e9;color:#096543;}\n.hwno {background:#e5e8f0;color:#47576d;}\n.gpuoption {padding:7px 16px;}\n.gpuhint {margin-top:4px;}\n'
        src+='\n'+S800_CSS.replace('@ACCENT@',accent)
        if not self.cfg['motion']:src+='\n.m6button, .m6button *, .bar .m6button:active { transition: none; }'
        self.dark37=self.night37()
        src=s37_theme(src,self.dark37,accent)
        Gtk.Settings.get_default().set_property('gtk-application-prefer-dark-theme',self.dark37)
        self.css.load_from_data(src.encode())
        Gtk.Settings.get_default().set_property('gtk-enable-animations',self.cfg['motion'])
        if install:Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,T+2)
        self.sync_settings_theme84()
    def exit_shell(self):
        self.s25_stop()
        if self._idle_monitor:
            self._idle_monitor.close()
            self._idle_monitor=None
        if getattr(self,'wall_job',0):
            GLib.source_remove(self.wall_job)
            self.commit_wall()
        self.buddy_focus.change(self,False)
        self.hide()
        for handle in getattr(self,'file_watches',[]):Gio.bus_unwatch_name(handle)
        self.file_watches=[]
        if getattr(self,'key_registration',None):
            self.get_dbus_connection().unregister_object(self.key_registration)
            self.key_registration=None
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
            later(90,self.warm_start)
    def prime(self):
        self.load_apps()
        if self.start_cache is not None:self.invalidate_start()
        self.warm_start()
        for k in ('sound','monitor','gear','brush','lan','files','notes','router','taskmgr','terminal','power','doc','plus','check'):
            pix(k,20)
    def reload_apps(self):
        if getattr(self,'_rel_timer',0):GLib.source_remove(self._rel_timer)
        def work():
            self._rel_timer=0
            self.load_apps();self.invalidate_start()
            if (self.settings and self.pref_mode=='software' and self.tab54=='已安装'
                and not getattr(self,'detail54','') and not self.busy54 and not self.pref_search.get_text()):
                self.goto('software')
            if not self._invalidate_on_hide:self.warm_start()
        self._rel_timer=later(1100,work)
    def load_apps(self):
        global ICON_INDEX82
        ICON_INDEX82=icons82()
        inventory=state54()
        self.apps=OrderedDict((k,v) for k,v in APPS.items() if installed54(key54(k),inventory))
        others=[]
        for info in Gio.AppInfo.get_all():
            key=info.get_id()
            if (not key or not installed54(key54(key),inventory) or key in APPIDS or not info.should_show() or
                key in ('panel-desktop-handler.desktop','footclient.desktop','foot-server.desktop','xfce4-notifyd-config.desktop')):continue
            n=info.get_display_name()
            if not n or n in [e[0] for e in self.apps.values()]:continue
            k='app:'+key
            extra={'org.freedesktop.IBus.Setup.desktop':'ibus',
                   'thunar-settings.desktop':'filesettings','thunar-bulk-rename.desktop':'bulk'}
            words=(info.get_executable() or '')+' '+(info.get_description() or '')
            if isinstance(info,GioUnix.DesktopAppInfo) and info.has_key('X-S800-Office'):
                words+=' '+' '.join(info.get_keywords() or ())
                wm=info.get_startup_wm_class()
                if wm:WINS.setdefault(wm.lower(),k)
            others.append((k,(n,extra.get(key) or info.get_icon() or 'grid',info,words)))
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
        self.wb_button=pack(self.right,btn(icon('workbuddy',21),self.open_buddy,'wbtray','WorkBuddy'))
        self.wb_button.show_all()
        self.wb_button.set_no_show_all(True)
        self.wb_button.connect('button-press-event',self.buddy_button)
        self.tray_btn=pack(self.right,btn(icon('up',16),self.tray_view,'trayopen','显示隐藏的图标'))
        self.tray_btn.show_all()
        self.tray_btn.set_no_show_all(True)
        self.update_tray()
        self.language=pack(self.right,btn(self.input_mode,self.input_toggle,'lang','切换中英文'))
        self.language.set_has_tooltip(False)
        self.language.get_accessible().set_name('切换中英文，右键打开输入法设置')
        self.language.connect('button-press-event',self.on_input_click)
        self.soundpair=box(gap=9)
        self.netimg=pack(self.soundpair,Gtk.Image())
        self.draw_network84()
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
        # These buttons only show or hide a flyout. Activate on mouse-down
        # like the edge targets, retaining GTK release semantics for touch,
        # drags, app launches, accessibility and all destructive actions.
        for trigger in (self.go,self.sbutton,self.leftmark,self.volume_key,self.timebtn):
            trigger.connect('button-press-event',self.flyout_press)
        base.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.bar.connect('button-press-event',self.bar_event) if not getattr(self,'first_bar',False) else None
        self.first_bar=True
        self.bar.show_all()
        self.date_label.set_visible(self.cfg['showDate'])
        self.strip.set_visible(self.cfg['showDesktop'])
        self.clock()
        self.render_tasks()
    def flyout_press(self,widget,event):
        if event.button!=1 or event.get_pointer_emulated():return False
        if event.type==Gdk.EventType.BUTTON_PRESS:widget.clicked()
        return True
    def on_start_click(self,w,e):
        if e.button==3:self.command('menu');return True
        return False
    def bar_event(self,w,e):
        # Extend buttons to the physical screen edge without painting a
        # full-height selection. Normal clicks still go to the GTK button.
        if e.type!=Gdk.EventType.BUTTON_PRESS:return False
        x,y=e.get_root_coords()
        if Gtk.get_event_widget(e) is None:return False
        available=[self.go,self.sbutton,self.leftmark,self.wb_button,self.tray_btn,self.language,self.volume_key,self.timebtn,self.strip]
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
            if b==self.wb_button:return self.buddy_button(b,e)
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
        self.mapped84(w)
        if w not in self.links:
            self.links[w]=[w.connect(sig,self.schedule_tasks) for sig in ('class-changed','type-changed')]
            self.links[w].append(w.connect('state-changed',self.queue_active))
            try:self.links[w].append(w.connect('icon-changed',self.schedule_tasks))
            except (TypeError,ValueError):pass
            self.links[w].append(w.connect('name-changed',self.update_title))
            if (w.get_name() or '').startswith('（未响应）'):self.waiting.add(w)
        self.schedule_tasks()
    def on_close(self,screen,w):
        self.forget_folder84(w)
        self.waiting.discard(w)
        if getattr(self,'_editor_wait',None) and self._editor_wait[0]==w:self.editor_done()
        self.clear_cards()
        for cb in self.links.pop(w,[]):
            if w.handler_is_connected(cb):w.disconnect(cb)
        if w in self.desktop_windows:self.desktop_windows.remove(w)
        if self.opened.startswith('group:') or self.opened=='windows':self.hide()
        self.schedule_tasks()
    def update_title(self,w,*_):
        self.mapped84(w)
        name=w.get_name() or ''
        busy=name.startswith('（未响应）')
        if busy!=(w in self.waiting):
            (self.waiting.add if busy else self.waiting.discard)(w)
            self.queue_active()
        hint=getattr(self,'_editor_wait',None)
        if hint and hint[0]==w and hint[2] and not name.startswith('（正在准备）'):
            self.editor_done(hint[1])
        elif not hint and name.startswith('（正在准备）'):
            self.editor_opened(self.screen,w)
        k=wfkey(w)
        if k in self.tasks and len(self.groups.get(k,[]))==1:
            self.tasks[k][0].get_accessible().set_name(task_title(w))
    def schedule_tasks(self,*_):
        # Merge the current batch of Wayland events before GTK paints.
        if not self._redraw:
            self._redraw=GLib.idle_add(self.render_tasks,priority=GLib.PRIORITY_HIGH_IDLE)
    def queue_active(self,*_):
        # The compositor reports deactivation, activation and a screen event
        # together. Commit one complete state before GTK's next layout.
        if not self._active_idle and not self._redraw:
            def commit():
                self._active_idle=0
                if not self._redraw:self.update_active()
                return False
            self._active_idle=GLib.idle_add(commit,priority=GLib.PRIORITY_HIGH_IDLE)
    def update_active(self,*_):
        active=self.screen.get_active_window()
        if getattr(self,'_editor_wait',None) and self._editor_wait[0]!=active:self.editor_done()
        self.active_key=wfkey(active) if active else None
        if self.active_key=='files':self.restore_files39()
        self.buddy_focus.change(self,self.cfg['buddyFocus'] and self.active_key=='workbuddy')
        for k,(button,flag) in self.tasks.items():
            running=self.groups.get(k,[])
            state=(k==self.active_key,any(x.is_urgent() for x in running),len(running),
                   bool(self.waiting and any(x in self.waiting for x in running)))
            if getattr(button,'_task_state',None)==state:continue
            button._task_state=state
            active,urgent,count,waiting=state
            mark(button,'active',active)
            mark(button,'attention',urgent)
            mark(flag,'on',active)
            mark(flag,'off',not count)
            mark(flag,'grouped',count>1)
            mark(flag,'waiting',waiting)
    def render_tasks(self):
        self._redraw=0
        if not hasattr(self,'pins'):return
        self.groups={}
        for w in reversed(list(self.screen.get_windows())):
            if w.is_skip_tasklist():continue
            k=wfkey(w)
            self.groups.setdefault(k,[]).append(w)
        pinned=[k for k in self.cfg['pinned'] if k in self.apps]
        for launched in self.groups:
            if self.opening.pop(launched,None) is not None:self.finish_cursor(launched)
        keys=list(dict.fromkeys(pinned+list(self.groups)+list(self.opening)))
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
        tray_pixels=(31 if self.tray_btn.get_visible() else 0)+(36 if self.wb_button.get_visible() else 0)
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
                sym=artwork82(first,k,sym,26 if self.cfg['bar']==48 else 28)
                title=app[0] if app else task_title(first)
                v=box('pin',v=True)
                picture=pack(v,icon(sym,26 if self.cfg['bar']==48 else 28),True)
                f=pack(v,box('flag'))
                f.set_halign(A.CENTER)
                b=pack(self.pins,btn(v,lambda key=k:self.switch_clicked(key),'task',title))
                self.watch_card(b,k)
                self.draggable(b,k,'task')
                b.connect('button-press-event',self.task_press,k)
                b.picture82=picture
                self.tasks[k]=(b,f)
                self.pins.reorder_child(b,index)
            self.pins.show_all()
        for k,(b,f) in self.tasks.items():
            wins=self.groups.get(k,[])
            if wins:
                app=self.apps.get(k)
                original=app[1] if app else wins[0].get_icon(27,1)
                px=26 if self.cfg['bar']==48 else 28
                sym=artwork82(wins[0],k,original,px)
                if isinstance(sym,GdkPixbuf.Pixbuf):b.picture82.set_from_pixbuf(sym)
                elif sym=='grid':b.picture82.set_from_pixbuf(pix('grid',px))
            title=self.apps.get(k,(k,))[0]
            if len(wins)==1:title=task_title(wins[0])
            elif len(wins)>1:title=title+' · '+str(len(wins))+' 个窗口'
            mark(b,'opening',k in self.opening)
            mark(f,'starting',k in self.opening)
            accessible=b.get_accessible()
            if accessible.get_name()!=title:accessible.set_name(title)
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
                if max(abs(dx),abs(dy))>3:d['motion']=True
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
        if current and 'switch' in current:GLib.idle_add(self.finish_switch,current)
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
    @staticmethod
    def is_buddy(props):
        return any('workbuddy' in str(props.get(k,'')).lower() for k in ('Id','Title','IconName'))
    def other_icons(self):
        return [(key,prop) for key,prop in (self.tray.visible() if self.tray else [])
                if key!=self.wb_key and not key.lower().endswith('/ibus_ui_gtk3')]
    def buddy_button(self,button,event):
        if event.button!=3 or not self.wb_key:return False
        if self.opened=='tray-menu' and self.tray_active==self.wb_key:self.hide()
        else:self.tray_menu(self.wb_key)
        return True
    def open_buddy(self):
        self.hide()
        windows=self.groups.get('workbuddy',[])
        if windows:
            self.focus(windows[0])
        elif self.wb_key and self.tray:
            key=self.wb_key
            self.tray.activate(key,lambda ok:self.tray_menu(key) if not ok and self.wb_key==key else None)
    def update_tray(self):
        all_items=self.tray.visible() if self.tray else []
        direct=next(((key,p) for key,p in all_items if self.is_buddy(p)),(None,{}))
        old=(self.tray_btn.get_visible(),self.wb_button.get_visible())
        self.wb_key,props=direct
        self.wb_button.set_visible(bool(self.wb_key))
        mark(self.wb_button,'attention',props.get('Status')=='NeedsAttention')
        items=self.other_icons()
        self.tray_btn.set_visible(bool(items))
        self.tray_btn.set_tooltip_text('显示隐藏的图标（'+str(len(items))+'）')
        mark(self.tray_btn,'attention',any(a.get('Status')=='NeedsAttention' for k,a in items))
        if old!=(bool(items),bool(self.wb_key)):self.schedule_tasks()
        if self.opened=='tray':self.tray_view(True)
        elif self.opened=='tray-menu' and not any(k==getattr(self,'tray_active',None) for k,p in all_items):
            self.hide()
    def tray_image(self,props,size):
        ident=' '.join(str(props.get(k,'')) for k in ('Id','Title','IconName')).lower()
        if any(k in ident for k in ('wechat','weixin','微信')):
            return icon('/opt/miniai-store/native-icons/s800-wechat.png',size)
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
        items=self.other_icons()
        if not items:self.hide();return
        # Don't retain stale SNI actions or a previous taskbar layout.
        if self.popup37('tray',(self.monitor_size(),tuple((key,dict(props)) for key,props in items),self.tray_btn,self.tray_btn.get_allocation().x),None):return
        body=box('traygrid',v=True)
        pack(body,label('后台应用  ·  '+str(len(items)),'trayhead37'))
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
        if parents or key!=self.wb_key:pack(head,btn(icon('left',15),previous,'sidebtn','返回'))
        pack(head,self.tray_image(props,20))
        pack(head,label(title,'strong',limit=12),True)
        pack(body,Gtk.Separator())
        area=pack(body,box(v=True,gap=2))
        pack(area,label('正在打开菜单…','muted',.5))
        body.show_all()
        self.pop('tray-menu',body,'anchor',anchor=self.wb_button if key==self.wb_key else self.tray_btn)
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
        dimensions=(self.monitor_size(),self.night37(),self.cfg['bar'])
        if self.popup37('taskbar-menu',dimensions,x):return
        body=box('taskmenu',v=True,gap=1)
        body.set_size_request(218,-1)
        pack(body,btn(row('taskmgr','任务管理器',size=20),lambda:self.launch('taskmgr'),'listbtn'))
        pack(body,Gtk.Separator())
        pack(body,btn(row('bell','通知中心',size=20),lambda:self.command('date'),'listbtn'))
        pack(body,btn(row('brush','切换为浅色' if self.night37() else '切换为深色',size=20),lambda:self.theme37('light' if self.night37() else 'dark',False),'listbtn'))
        pack(body,btn(row('brush','个性化',size=20),lambda:self.command('personal'),'listbtn'))
        pack(body,btn(row('settings','任务栏设置',size=20),lambda:self.command('taskbar'),'listbtn'))
        body.show_all()
        self.menuWidth37=body.get_preferred_width()[1] or 218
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
            b=btn(icon(artwork82(first,k,sym),28),lambda key=k:(self.hide(),self.task_click(key)),'sidebtn')
            b.get_accessible().set_name(name)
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
        if key in ('files','firefox','notes','terminal'):
            actions.append(('plus','新建窗口',lambda:self.launch(key,True)))
        actions.append(None)
        pinned=key in self.cfg['startPins']
        if pinned and self.cfg['startPins'][0]!=key:
            actions.append(('up','移到最前面',lambda:self.start_pin(key,True)))
        actions.append(('start','从“开始”取消固定' if pinned else '固定到“开始”',lambda:self.start_pin(key)))
        actions.append(('pin','从任务栏取消固定' if key in self.cfg['pinned'] else '固定到任务栏',
                        lambda:self.pin(key,stay=True)))
        if key=='firefox':
            actions.extend([None,('settings','默认浏览器设置',lambda:self.command('defaults'))])
        self.menu54(key,actions)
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
            short={'files':'文件管理','sogou':('搜狗拼音' if Path('/opt/sogou/daemon.py').is_file() else '系统拼音'),'taskbar':'任务栏','startsettings':'开始菜单'}.get(k,name)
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
        self.clear_cards()
        self.switch_early(w,e,key)
        if e.button==3:self.show_group(key,True);return True
        if e.button==2 and key in self.apps:self.launch(key,True);return True
        return False
    def focus(self,win,toggle=False):
        stamp=event_time()
        self.hide()
        if win not in self.screen.get_windows():return False
        try:
            if toggle and win.is_active() and not win.is_minimized():
                win.set_minimized(True)
            else:
                if win.is_minimized():win.set_minimized(False)
                seats=self.screen.get_seats()
                win.activate(seats[0] if seats else None,stamp)
            self.bar.get_display().flush()
            return True
        except GLib.Error:
            notice('窗口操作暂不可用')
            return False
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
        if self.s25_get('zone')!='Asia/Shanghai':
            from zoneinfo import ZoneInfo
            try:t=datetime.datetime.now(ZoneInfo(self.s25_get('zone')))
            except Exception:pass
        self.time_label.set_text(t.strftime('%H:%M' if self.s25_get('h24') else '%I:%M %p'))
        self.date_label.set_text(f"{t.year}/{t.month}/{t.day}")
        self.timebtn.set_tooltip_text(f"{t.month}月{t.day}日  星期{'一二三四五六日'[t.weekday()]}")
    def _time(self):
        self.clock()
        if self.night37()!=getattr(self,'dark37',False):self.apply_style()
        later(int((60-time.time()%60)*1000)+80,self._time)
    def check_link(self):
        if getattr(self,'_reading84',False):return True
        self._reading84=True
        def read():
            try:return net84_probe()
            except Exception:return None
        def done(value):
            self._reading84=False
            if value is not None and value!=getattr(self,'_net84',None):
                self._net84=value
                self.linked=value[0] or value[1]=='up'
                self.draw_network84()
                self.refresh_audio()
        self.async_io(read,done)
        return True
    def draw_network84(self):
        wired,station,strength=getattr(self,'_net84',(False,'',''))
        glyph,tip,caption=net84_describe((wired,station,strength))
        if glyph:
            self.netimg.set_from_icon_name(glyph,Gtk.IconSize.MENU)
            self.netimg.set_pixel_size(19)
        else:
            self.netimg.set_pixel_size(-1)
            self.netimg.set_from_pixbuf(pix(S8_CONNECTED if wired else 'offline',19))
        self.netimg.get_accessible().set_name(tip)
        self._link_tip84=tip
        self.quick_wifi84()
    def quick_wifi84(self):
        if not getattr(self,'_wifi_button84',None):return
        glyph,tip,caption=net84_describe(getattr(self,'_net84',(False,'','')))
        self._wifi_button84.set_tooltip_text(tip)
        self._wifi_button84.get_accessible().set_name(caption+'，查看可用网络')
        self._wifi_label84.set_text(caption)
        self._wifi_icon84.set_from_icon_name(glyph or 'network-wireless-offline-symbolic',Gtk.IconSize.LARGE_TOOLBAR)
    def forget_quick84(self,button):
        if getattr(self,'_wifi_button84',None) is button:
            self._wifi_button84=self._wifi_icon84=self._wifi_label84=None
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
        self.soundimg.symbol39=name
        self.soundimg.set_from_pixbuf((contrast39 if self.night37() else pix)(name,19))
        self.volume_key.set_tooltip_text(self._link_tip84+'  ·  '+('已静音' if self.muted else str(self.vol)+'%'))
        if self.opened=='quick' and getattr(self,'slide',None):
            self.mute_icon.symbol39=name
            self.mute_icon.set_from_pixbuf((contrast39 if self.night37() else pix)(name,21))
            if abs(self.slide.get_value()-self.vol)>.9:self.slide.set_value(self.vol)
            self.vlabel.set_text(str(self.vol))
    def async_io(self,work,done):
        import threading
        def f():
            try:result=work()
            except Exception:return
            GLib.idle_add(lambda:(done(result),False)[1])
        with app_cpus():threading.Thread(target=f,daemon=True).start()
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
    @staticmethod
    def matches84(win,key):
        # Check live windows instead of relying on the asynchronously built
        # taskbar groups. A double-click can arrive before the first map.
        if isinstance(key,tuple) and key[0] in ('folder','locate'):
            if not {'thunar','org.xfce.thunar'}.intersection(
                    x.lower() for x in (win.get_class_ids() or [])):return False
            path=Path(key[1]).parent if key[0]=='locate' else Path(key[1])
            names=(path.name,'个人文件夹','Home') if path==HOME else (path.name,)
            if key[1]=='trash:///':names=('回收站','Trash')
            if key[0]=='folder' and path==HOME/'下载' and (HOME/'Downloads').is_symlink():
                try:
                    if (HOME/'Downloads').samefile(path):names=('下载','Downloads')
                except OSError:pass
            title=(win.get_name() or '').strip()
            return any(title==name+suffix for name in names
                       for suffix in ('  ·  文件资源管理器',' - Thunar',' - 文件管理器'))
        classes={
            'sound':('org.pulseaudio.pavucontrol','pavucontrol'),
            'taskmgr':('xfce4-taskmanager','org.xfce.taskmanager'),
            'share':('s800-share','cn.tsingwin.networkfolder','share.py'),
            'printer':('system-config-printer','system-config-printer.py','org.fedoraproject.config.printer'),
            'bulk':('thunar','org.xfce.thunar'),
            'fileprefs':('thunar','org.xfce.thunar'),
            'camera':('s800-camera',),
            'mic':('s800-level',),
            'ibus':('ibus-setup','ibus-setup.py','org.freedesktop.ibus.setup'),
        }[key]
        if not set(classes).intersection(s.lower() for s in (win.get_class_ids() or [])):return False
        if key=='bulk':return (win.get_name() or '').lower().startswith(('批量重命名','bulk rename','rename multiple files'))
        if key=='fileprefs':return (win.get_name() or '').lower() in ('thunar 首选项','thunar preferences','thunar 偏好设置','文件管理器首选项')
        return True
    def forget_folder84(self,win):
        folders=getattr(self,'_folders84',{})
        for key,owner in tuple(folders.items()):
            if owner==win:folders.pop(key,None)
    def mapped84(self,win):
        folders=getattr(self,'_folders84',{})
        for key,owner in tuple(folders.items()):
            if owner==win and not self.matches84(win,key):folders.pop(key,None)
        pending=getattr(self,'_tools84',None)
        if pending:
            for k in tuple(pending):
                if self.matches84(win,k):
                    _,created=pending.pop(k)
                    if isinstance(k,tuple) and time.monotonic()-created<12:
                        self._folders84[k]=win
    def folder84(self,path,locate=False):
        # Only reuse a window opened by this Settings shortcut. A different
        # folder with the same basename, or File > New Window, is independent.
        if not hasattr(self,'_folders84'):self._folders84={}
        self.utility84(('locate' if locate else 'folder',str(path)),'thunar',str(path))
    def storage84(self,key):
        if key=='computer':
            # Avoid queueing one idle callback per click. The panel owns this window.
            for win in self.screen.get_windows():
                if 'm6-computer' in (win.get_class_ids() or ()) and win.get_name()=='此电脑':
                    if self.focus(win):return
            if not getattr(self,'_opening_pc87',False):
                self._opening_pc87=True
                try:self.show_computer()
                finally:self._opening_pc87=False
            return
        if key not in ('trash','downloads'):return
        path='trash:///' if key=='trash' else HOME/'下载'
        target=('folder',str(path))
        if not hasattr(self,'_folders84'):self._folders84={}
        # Only storage shortcuts may adopt a pre-existing Thunar window.
        # Keep locate, ordinary folders and explicit New Window independent.
        for win in self.screen.get_windows():
            if self.matches84(win,target) and self.focus(win):
                self._folders84[target]=win
                getattr(self,'_tools84',{}).pop(target,None)
                return
        self.folder84(path)
    def utility84(self,key,*argv):
        pending=getattr(self,'_tools84',None)
        if pending is None:pending=self._tools84={}
        for win in self.screen.get_windows():
            if isinstance(key,tuple) and self._folders84.get(key)!=win:continue
            if not self.matches84(win,key):continue
            if self.focus(win):
                pending.pop(key,None)
                return
        if key in pending:
            proc,opened=pending[key]
            # Detached programs such as thunar can hand off to a daemon.
            # Drop failed launches; normal close must never disable re-opening.
            age=time.monotonic()-opened
            status=proc.poll() if proc is not None else 0
            if (status is None and age<30) or (status==0 and age<2):return
            pending.pop(key,None)
        if isinstance(key,tuple) and key[0]=='locate':
            pending[key]=(None,time.monotonic())
            show_item55(key[1])
            return
        launched=run(*argv)
        if launched is not None:
            pending[key]=(launched,time.monotonic())
    def from_settings84(self,desktop_id):
        tools={'thunar-settings.desktop':('fileprefs','thunar-settings'),
               'thunar-bulk-rename.desktop':('bulk','thunar','-B'),
               'system-config-printer.desktop':('printer','/opt/s800-office/printer'),
               's800-share.desktop':('share','/opt/s800-office/share.py'),
               'xfce4-taskmanager.desktop':('taskmgr','xfce4-taskmanager'),
               'org.pulseaudio.pavucontrol.desktop':('sound','pavucontrol','-t','3')}
        if desktop_id in tools:
            self.utility84(*tools[desktop_id])
            return True
        return False
    def present_tool(self,classes,titles=None):
        for win in self.screen.get_windows():
            if not any(x in classes for x in (win.get_class_ids() or [])):continue
            if titles is not None and win.get_name() not in titles:continue
            return self.focus(win)
        return False
    def present_modal(self):
        if self.settings is None:return False
        for w in Gtk.Window.list_toplevels():
            if w.get_visible() and w.get_modal() and w.get_transient_for() is self.settings:
                w.deiconify()
                w.present()
                return True
        return False
    def open_input_tool(self):
        if not TEST and not Path('/opt/sogou/daemon.py').is_file():
            self.utility84('ibus','ibus-setup')
            return
        if self.present_tool(('m6-sogou','local.m6.InputChooser','chooser.py'),('搜狗输入法',)):return
        proc=getattr(self,'_input_tool',None)
        if proc is not None and proc.poll() is None:
            # An existing primary may still be mapping, or have just closed.
            # The application also arbitrates cross-process activation.
            return
        path=Path('/opt/sogou/chooser.py')
        if TEST:
            if not PRIVATE_IM_TEST or not (RUN.parent.parent/'chooser.py').is_file():
                (HOME/'actions').open('a').write('sogou\n')
                return
            path=RUN.parent.parent/'chooser.py'
        self._input_tool=run(path)
    def launch(self,key,new=False):
        if key not in self.apps:
            self.hide();return
        name,ico,action,words=self.apps[key]
        self.hide()
        if isinstance(action,str):
            GLib.idle_add(self.command,action,priority=GLib.PRIORITY_HIGH_IDLE)
            return
        if key=='workbuddy' and not new and self.wb_key:
            self.open_buddy();return
        if key=='sogou':
            self.open_input_tool();return
        if key in ('sound','taskmgr') and isinstance(action,(list,tuple)):
            self.utility84(key,*action)
            return
        if key.startswith('app:') and self.from_settings84(key[4:]):return
        if TEST and key in ['workbuddy','firefox','router','capture']:
            (HOME/'actions').open('a').write(key+'\n')
            return
        if not new and key in ('workbuddy','firefox') and self.groups.get(key):
            self.focus(self.groups[key][0])
            return
        if not new and key in SINGLE_WINDOWS and isinstance(action,GioUnix.DesktopAppInfo) and action.has_key('X-S800-Office'):
            group=self.groups.get(key,[])
            if len(group)==1 and wfkey(group[0])==key and self.focus(group[0]):return
        # Writer, Spreadsheets and Presentation are tabs of one WPS window.
        feedback='app:wps-office.desktop' if OFFICE_READY and key.startswith('app:wps-office-') else key
        if not self.launch_feedback(feedback,new):return
        if key.startswith(('app:wps-office','app:libreoffice-','app:wechat.','app:qq.','app:firefox','app:org.xfce.mousepad')) or key in ('workbuddy','editor'):
            self.launch_hint38()
        if isinstance(action,Gio.AppInfo):
            try:
                # Office and workstation wrappers opt out of startup notification.
                # Dispatch the synchronous Gio call on a full-mask worker. With
                # launch_uris_async, Gio may fork much later on the pinned UI thread.
                if (isinstance(action,GioUnix.DesktopAppInfo) and action.has_key('X-S800-Office')
                        and action.get_executable() in ('/opt/s800-office/office','/opt/s800-workstation/app')
                        and not action.get_boolean('StartupNotify') and not action.get_boolean('DBusActivatable')):
                    def submit():
                        try:return action.launch([],None)
                        except (GLib.Error,OSError):return False
                    def submitted(ok):
                        if not ok:
                            self.launch_failed(feedback);notice('无法启动',name)
                    self.async_io(submit,submitted)
                else:
                    with app_cpus():action.launch([],Gdk.Display.get_default().get_app_launch_context())
            except GLib.Error:
                self.launch_failed(feedback);notice('无法启动',name)
        else:
            cmd=list(action)
            if key=='notes' and new:cmd.extend(['--opening-mode=window'])
            if key=='firefox' and new:cmd.append('--new-window')
            if key=='capture':later(240,run,*cmd)
            elif not self.open_folder(cmd) and run(*cmd) is None:self.launch_failed(key)
    def command(self,action):
        if self.wizard63 and action not in ('powercheck','quit'):return
        if action in SUITE_SEARCH or action in ('clipdesk','recorddesk'):
            if self.opened in ('welcome','standby') or getattr(self,'dispatching',False):return
            if action=='recorddesk':self.s25_record();return
            self.hide()
            self.show_settings('toolkit' if action=='clipdesk' else action)
            if action=='clipdesk':self.s25_clip_view()
            return
        if action=='powercheck':self.power_probe();return
        if action!='quit' and (self.opened=='welcome' or getattr(self,'dispatching',False)):return
        if self.opened=='standby' and action!='quit':self.hide();return
        if action=='standby':self.standby();return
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
        if action in START_SETTINGS-{'sound'}:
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
        self.clear_cards()
        self.cancel_power()
        self.popup_stamp+=1
        self.close_start_actions(focus=False)
        self.cancel_drag()
        if not self.overlay:return
        if getattr(self,'_entry84',None) is not None:
            self._entry84=None
            self.send_point84((0,0,0,0))
        if self.opened=='date':self.leave_notifications()
        self.opened=''
        self.cancel_search()
        overlay,self.overlay=self.overlay,None
        self.release_guard()
        if overlay in self.popup_cache.values():overlay.hide()
        else:overlay.destroy()
        mark(self.go,'active',False)
        mark(self.sbutton,'active',False)
        if getattr(self,'_invalidate_on_hide',False):
            self.invalidate_start()
            later(90,self.warm_start)
    def pop(self,kind,content,pos='center',focus=None,anchor=None):
        self.hide()
        self.opened=kind
        if kind in ('start','search'):cache_key='start'
        elif kind in ('quick','date','taskbar-menu','tray'):cache_key=kind
        else:cache_key=None
        if cache_key and cache_key in self.popup_cache:
            w=self.overlay=self.popup_cache[cache_key]
            self.reveal(w,kind,focus)
            return
        w=self.overlay=self.build_flyout(content,pos,anchor)
        if cache_key:self.popup_cache[cache_key]=w
        self.reveal(w,kind,focus)
    def build_flyout(self,content,pos,anchor=None):
        w=layer('flyout',LS.Layer.OVERLAY,(EDGE.BOTTOM,),0,True)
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
        card=pack(frame,FlyoutBackground())
        pack(card,content,True)
        w.add(frame)
        # The compositor can report focus-out during pointer movement.
        # Only a real outside click, Escape or a command should dismiss a flyout.
        w.connect('key-press-event',self.key)
        return w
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
    def point84(self,*args):
        # Layer shell has no global GTK window origin. We already know the
        # output, margins, taskbar and keyboard position for these two fields.
        # No text, input keys or pointers leave the widget.
        entry=getattr(self,'_entry84',None)
        if not entry or not entry.get_mapped() or not entry.has_focus():return False
        win=entry.get_toplevel()
        if win is not self.overlay or self.opened not in ('search','start','run'):return False
        if not entry.get_visibility() or entry.get_input_purpose() in (Gtk.InputPurpose.PASSWORD,Gtk.InputPurpose.PIN):return False
        display=win.get_display()
        monitor=display.get_monitor_at_window(win.get_window())
        if not monitor:return False
        bounds=monitor.get_geometry()
        x=LS.get_margin(win,EDGE.LEFT) if LS.get_anchor(win,EDGE.LEFT) else (bounds.width-win.get_allocated_width())//2
        y=bounds.height-self.cfg['bar']-win.get_allocated_height()-LS.get_margin(win,EDGE.BOTTOM)
        offsets=entry.translate_coordinates(win,0,0)
        if not offsets:return False
        dx,dy=offsets[-2:]
        layout=entry.get_layout()
        ox,oy=entry.get_layout_offsets()
        idx=entry.text_index_to_layout_index(len(entry.get_text()[:entry.get_position()].encode('utf8')))
        rect=layout.get_cursor_pos(idx)[0]
        px=x+bounds.x+dx+ox+rect.x//Pango.SCALE
        # The menu is an overlay above all X11 windows. Leave space for
        # the two candidate rows just above it. On short displays there is
        # no headroom, so use the adjoining free side at caret height.
        top=y+bounds.y
        py=top+dy+oy+rect.y//Pango.SCALE
        if y>=85:
            py=top-85
        elif x+win.get_allocated_width()+410<=bounds.width:
            px=bounds.x+x+win.get_allocated_width()+2
        elif x>=410:
            px=bounds.x+x-409
        else:
            py=bounds.y
        self.send_point84((max(0,px),max(0,py),1,16))
        return False
    def send_point84(self,rect):
        bus=self.get_dbus_connection()
        if bus and not bus.is_closed():
            try:bus.emit_signal(None,'/local/m6/Desktop','local.m6.Desktop','Caret84',GLib.Variant('(iiii)',rect))
            except GLib.Error:pass
    def entry84(self,entry):
        self._entry84=entry
        if not getattr(entry,'_position84',False):
            entry._position84=True
            for event in ('focus-in-event','size-allocate','notify::cursor-position','notify::scroll-offset'):
                entry.connect_after(event,self.point84)
            entry.connect_after('key-press-event',self.point84)
        GLib.idle_add(self.point84)
        later(100,self.point84)
    def reveal(self,w,kind,focus):
        self.ensure_guard()
        if getattr(w,'_shown_once',False):w.show()
        else:
            w.show_all()
            w._shown_once=True
        if focus:
            focus.grab_focus()
            if kind in ('start','search','run'):self.entry84(focus)
        mark(self.go,'active',kind=='start')
        mark(self.sbutton,'active',kind=='search')
        # Flush requests without a blocking round trip.
        w.get_display().flush()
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
    def warm_start(self):
        # Measure the hidden widget tree without ever mapping a surface or taking focus.
        if self.opened in ('start','search') or 'start' in self.popup_cache:return
        self.prepare_start()
        w=self.build_flyout(self.start_cache,'center' if self.cfg['position']=='center' else 'start')
        self.popup_cache['start']=w
        frame=w.get_child()
        frame.show_all()
        w.realize()
        frame.get_preferred_size()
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
        self.sections37(controls)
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
        self.list_stack=pack(resultpage,Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE),True)
        def result_page(key):
            scroll=EasedScroll()
            scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
            listing=style(Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE),'results')
            listing.connect('row-activated',lambda _,r:self.launch_row(r))
            listing.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
            listing.connect('button-press-event',self.result_context)
            scroll.add(listing)
            self.list_stack.add_named(scroll,key)
            return scroll,listing
        self.all_scroll,self.all_list=result_page('all')
        self.match_scroll,self.match_list=result_page('match')
        self.empty_label=placeholder=label('没有找到匹配的项目','muted',.5)
        placeholder.set_valign(A.START)
        placeholder.set_margin_top(22)
        placeholder.show()
        self.match_list.set_placeholder(placeholder)
        self.prepare_app_rows()
        stack.add_named(resultpage,'results')
        footer=pack(content,box('footer',gap=8))
        pack(footer,btn(row('user',PRODUCT,size=21),lambda:self.launch('home'),'userbtn','个人文件夹'))
        pack(footer,box(),True)
        for im,action,tip in [('brush','personal','个性化'),('settings','settings','设置'),('power','power','电源')]:
            pack(footer,btn(icon(im,20),lambda a=action:self.launch(a) if a=='home' else self.command(a),'sidebtn',tip))
        content.show_all()
    def reset_search(self,show_all=False):
        self.search_scope='all'
        self.cancel_search()
        if self.active_query!=('','all'):self.active_query=None
        if self.search.get_text():
            self._resetting_search=True
            try:self.search.set_text('')
            finally:self._resetting_search=False
        if show_all:self.results('')
        else:self.start_stack.set_visible_child_name("pinned")
        if self.opened in ('start','search'):self.search.grab_focus()
    def open_start(self,kind):
        self.prepare_start()
        if self._start_page:self._start_page=0;self.fill_start()
        if self.cfg['showRecent']:self.fill_places()
        self.reset_search(kind=='search')
        self.search_hint.show()
        self.pop(kind,self.start_cache,self.cfg['position'] if self.cfg['position']=='center' else 'start',self.search)
    def search_changed(self,entry):
        if entry!=getattr(self,'search',None) or getattr(self,'_resetting_search',False):return
        q=entry.get_text().strip()
        if q:self.results(q)
        else:
            self.cancel_search()
            self.active_query=None
            self.search_scope='all'
            self.start_stack.set_visible_child_name('pinned')
    def cancel_search(self):
        self._search_serial+=1
        self._loading_search=None
        self._enter_after_search=None
        if self._pending_files:
            GLib.source_remove(self._pending_files[0])
            self._pending_files=None
    def prepare_app_rows(self):
        # The all-applications view never changes order while this inventory
        # is current. Keep a separate, small list for a live query. Sorting
        # all GTK rows invalidated the styling of even invisible children.
        clear(self.all_list)
        clear(self.match_list)
        self.result_apps=self.apps
        self.file_rows=[]
        self.active_query=None
        self.fast37={}
        self.search_catalog=[]
        self.search_content={}
        for key,(name,image,cmd,keywords) in self.apps.items():
            fold=fold_text(name)
            aliases={'wechat':'weixin wx 微信','qq':'tengxunqq 腾讯qq','workbuddy':'wb 工作助手','files':'ziyuan guanliqi wenjian wj 文件夹 资源管理器','settings':'shezhi sz 设置','firefox':'liulanqi 浏览器 火狐 上网 网页','wpsoffice':'wps 金山办公','writer':'word docx 文档 文字','calc':'excel xlsx 表格','impress':'ppt pptx 幻灯片'}
            lookup=' '.join((fold,key.casefold(),keywords.casefold(),aliases.get(key.removeprefix('app:').removesuffix('.desktop').removeprefix('libreoffice-'),'')))
            kind='setting' if key in START_SETTINGS else 'folder' if key in FOLDER_KEYS else 'app'
            category={'app':'应用','setting':'设置','folder':'文件夹'}[kind]
            if key=='firefox':category='浏览器'
            self.search_catalog.append((key,fold,lookup,kind))
            self.search_content[key]=(name,category,icon(image,25))
        self.search_catalog.sort(key=lambda row:row[1])
        self.all_rows=[]
        self.match_rows=[]
        for key,_,_,_ in self.search_catalog:
            item=self.new_result(self.all_list)
            name,category,glyph=self.search_content[key]
            item.appkey=key
            item.kind37=s37_group(key,name)
            line=box('row',gap=11)
            pack(line,glyph)
            pack(line,label(name,limit=29),True)
            end(line,label(category,'muted'))
            item.add(line)
            self.all_rows.append(item)
        self.all_list.set_filter_func(lambda item:item.weight<3)
        self.all_list.show_all()
        self.group37('全部')
        self.match_list.set_filter_func(lambda item:item.weight<3)
        self.grow_matches(min(12,len(self.all_rows)))
        self.rank_apps('','all')
    def new_result(self,listing):
        item=Gtk.ListBoxRow()
        item.appkey=None
        item.weight=0
        item.connect('popup-menu',lambda w:self.start_context(w,None,w.appkey))
        listing.add(item)
        return item
    def grow_matches(self,count):
        while len(self.match_rows)<count:
            item=self.new_result(self.match_list)
            line=box('row',gap=11)
            item.glyph=pack(line,Gtk.Image())
            item.title=pack(line,label('',limit=29),True)
            item.category=end(line,label('','muted'))
            item.add(line)
            item.show_all()
            self.match_rows.append(item)
    def bind_result(self,item,key):
        if item.appkey==key:return
        name,category,image=self.search_content[key]
        item.appkey=key
        item.title.set_text(name)
        item.category.set_text(category)
        if image.get_storage_type()==Gtk.ImageType.GICON:
            item.glyph.set_from_gicon(*image.get_gicon())
            item.glyph.set_pixel_size(25)
        else:item.glyph.set_from_pixbuf(image.get_pixbuf())
        item.get_accessible().set_name(name)
    def rank_apps(self,q,scope):
        self.results_scroll=self.match_scroll if q else self.all_scroll
        self.results_list=self.match_list if q else self.all_list
        self.result_rows=self.match_rows if q else self.all_rows
        if q:
            matches=self.matches37(q,scope)
            self.grow_matches(len(matches))
            refresh=False
            for index,item in enumerate(self.match_rows):
                if (item.weight<3)!=(index<len(matches)):refresh=True
                if index<len(matches):
                    item.weight,key=matches[index]
                    self.bind_result(item,key)
                else:item.weight=3
            if refresh:self.match_list.invalidate_filter()
        self.list_stack.set_visible_child(self.results_scroll)
    def filter_search(self,scope):
        self.search_scope=scope
        self.results(self.search.get_text())
        self.search.grab_focus()
    def results(self,text):
        q=fold_text(text)
        if self.result_apps is not self.apps:self.prepare_app_rows()
        scope=self.search_scope if q else 'all'
        if self.active_query!=(q,scope):
            self.cancel_search()
            serial=self._search_serial
            if not q:self.group37('全部')
            self.section.set_visible(not q)
            self.tabs.set_visible(bool(q))
            for k,b in self.tab_buttons.items():mark(b,'selected',k==scope)
            self.empty_label.set_text('没有找到匹配的项目')
            for item in self.file_rows:item.destroy()
            self.file_rows=[]
            self.rank_apps(q,scope)
            self.active_query=(q,scope)
            if q and self.cfg['localFiles'] and scope in ('all','file','folder'):
                def cancelled():return self._search_serial!=serial
                def search():
                    if cancelled():return
                    self._pending_files=None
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
                # A specific file search starts promptly. While typing an app
                # name, collapse successive requests before any directory I/O.
                delay=22 if scope!='all' else 75 if self.match_rows and self.match_rows[0].weight<3 else 40
                self._pending_files=(later(delay,search),search)
        first=next((row for row in self.result_rows if row.weight<3),None)
        if first:self.results_list.select_row(first)
        else:self.results_list.unselect_all()
        self.results_scroll.cancel_step()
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
            pack(line,icon(place_glyph('folder','files') if folder else file_icon(path,False),28))
            txt=pack(line,box(v=True,gap=1),True)
            pack(txt,label(path.name,limit=30))
            pack(txt,label('  ›  '.join(path.parent.relative_to(HOME).parts),'muted',limit=36))
            end(line,label('文件夹' if folder else '文件','muted'))
            r.add(line)
            r.get_accessible().set_name(path.name)
            self.results_list.add(r);r.show_all()
            self.file_rows.append(r)
            if len(self.file_rows)>=(6 if scope=='all' else 12):break
        if not had_choice and self.file_rows:
            self.results_list.select_row(self.file_rows[0])
        if not had_choice and not self.file_rows:
            self.empty_label.set_text('未找到匹配项')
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
        show_item55(path)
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
                if self._pending_files:
                    timer,begin=self._pending_files
                    GLib.source_remove(timer)
                    begin()
                return
            self.launch_row(choice)
    def fill_places(self):
        if not self.start_cache:return
        widget=self.places
        count=4 if self.start_compact else 6
        self._place_seq=getattr(self,'_place_seq',0)+1
        version=self._place_seq
        if not self.cfg['showRecent']:
            self.place_widgets([],count);return
        if self.rec_signature is None:self.place_widgets([],count)
        # GTK owns RecentManager and its metadata. Keep file system calls off the
        # input path. Discard results if the user has left or changed preferences.
        def gather():
            if self._place_seq!=version or widget!=self.places or not self.start_cache:return
            paths=[]
            try:
                for record in sorted(Gtk.RecentManager.get_default().get_items(),key=lambda item:item.get_modified(),reverse=True)[:45]:
                    if record.get_private_hint() or not record.is_local():continue
                    name=Gio.File.new_for_uri(record.get_uri()).get_path()
                    if name:paths.append(Path(name))
            except (GLib.Error,ValueError,OSError):pass
            def check():
                recent=[]
                for path in paths:
                    if path not in recent and eligible_path(HOME,path) and path.is_file():recent.append(path)
                    if len(recent)>=count:break
                return recent
            def display(recent):
                if (self._place_seq==version and self.start_cache and self.places==widget
                        and self.cfg['showRecent']):self.place_widgets(recent,count)
            self.async_io(check,display)
        later(85,gather)
    def place_widgets(self,recent,count):
        common=list(PLACES[:count-len(recent)]) if self.cfg['showPlaces'] else []
        items=recent+common
        if items==self.rec_signature:return
        self.rec_signature=items
        self.rec_title.set_text('推荐的项目' if recent or not common else '常用位置')
        clear(self.places)
        if not items:
            self.places.attach(btn('开始菜单设置',lambda:self.command('startsettings'),'place'),0,0,2,1)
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
                b=btn(row(place_glyph(k,img),name,None,26,'placelabel'),lambda key=k:self.launch(key),'place')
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
        if wins and not context and self.cfg['taskPreview']:
            self.open_cards(key)
            return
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
            im=artwork82(win,wfkey(win),self.apps.get(wfkey(win),('',None))[1] or win.get_icon(23,1) or 'grid',23)
            button=btn(row(im,task_title(win),size=24,limit=19),lambda w=win:self.focus(w),'listbtn',task_title(win))
            pack(h,button,True)
            mark(button,'selected',win.is_active())
            end(h,btn(icon('close',15),lambda w=win:self.close_win(w),'closebtn','关闭窗口'))
        if key and wins:
            recovery='app:cn.tsingwin.S800.WPSRecovery.desktop'
            help_wps=(key.startswith('app:wps-office') and recovery in self.apps)
            if any(win in self.waiting for win in wins):
                pack(body,label('应用暂时未响应，可以先使用其他窗口','muted'))
                if not help_wps and key!='taskmgr':
                    pack(body,btn(row('task','打开任务管理器'),lambda:self.launch('taskmgr'),'listbtn'))
            if help_wps:
                pack(body,btn(row('task','WPS 窗口恢复'),lambda:self.launch(recovery),'listbtn'))
        if key and app:
            if wins:pack(body,Gtk.Separator())
            pack(body,btn(row('plus','新建窗口' if key in ('files','firefox','notes','terminal') else '打开应用'),lambda:self.launch(key,True),'listbtn'))
            pack(body,btn(row('pin','从任务栏取消固定' if key in self.cfg['pinned'] else '固定到任务栏'),lambda:self.pin(key),'listbtn'))
            if key=='firefox':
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
            ('files','文件资源管理器',S8_FINDER,'Win+E'),('terminal','终端','terminal','Win+T'),
            ('router','路由管理','router',None),('sogou','输入法设置','sogou',None),
            ('open','运行','run','Win+R'),
            ('clock','锁屏','standby','Win+L'),('power','关机或注销','power','@right'),('desktop','显示桌面','desktop','Win+D')]:
            if k in ('files','standby'):pack(body,Gtk.Separator())
            pack(body,btn(row(im,text,hot,size=19),lambda a=k:self.command(a) if a in ('desktop','run','power','standby') else self.launch(a),'listbtn'))
        body.show_all()
        self.pop('menu',body,'anchor',anchor=self.go)
    def run_dialog(self):
        body=box('padded',v=True,gap=11)
        body.set_size_request(min(448,self.monitor_size()[0]-44),-1)
        head=pack(body,box(gap=1))
        pack(head,icon('terminal',24))
        pack(head,label('运行','section'),True)
        end(head,btn(icon('close',15),self.hide,'sidebtn','关闭'))
        entry=pack(body,style(Gtk.Entry(placeholder_text='应用、网址或文件路径'),'appsearch'))
        note=pack(body,label('','muted',limit=36))
        actions=pack(body,box(gap=8))
        actions.set_halign(A.END)
        def submit(*_):
            text=entry.get_text().strip()
            if not text:return
            aliases={'explorer':'files','explorer.exe':'files','notepad':'notes','notepad.exe':'notes',
                     'calc':'calc','calc.exe':'calc','cmd':'terminal','cmd.exe':'terminal','wt':'terminal',
                     'taskmgr':'taskmgr','control':'settings','ms-settings:':'settings','shell:mycomputerfolder':'computer',
                     'ms-settings:mousetouchpad':'pointer','ms-settings:easeofaccess-mousepointer':'pointer',
                     'ms-settings:taskbar':'taskbar','ms-settings:personalization-start':'startsettings',
                     'ms-settings:network':'network','ms-settings:defaultapps':'defaults',
                     'ms-settings:about':'about','ms-settings:display':'display',
                     'ms-settings:sound':'sound','ms-settings:personalization':'personal',
                     '浏览器':'firefox','火狐':'firefox','browser':'firefox','%userprofile%':'home'}
            key=aliases.get(text.casefold())
            if OFFICE_READY:
                if text.startswith('\\\\') or text.lower().startswith('smb://'):
                    if '@' in text.replace('\\','/').partition('//')[2].split('/')[0] or len(text)>2800:
                        note.set_text('请使用共享路径，账号密码在连接时输入。');return
                    self.hide()
                    run(str(OFFICE_BIN),'share',text)
                    return
                word=text.casefold().removesuffix('.exe')
                office_key={'wechat':'wechat','weixin':'wechat','qq':'qq','et':'wps-office-et','wpp':'wps-office-wpp',
                            'snippingtool':'s800-snip','winzip':'org.gnome.FileRoller','wps':'wps-office-wps'}.get(word)
                choice=('app:'+office_key+'.desktop' if office_key else OFFICE_TOP.get(word))
                if office_key=='s800-snip':key='capture'
                elif not key and choice in self.apps:key=choice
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
                    self.hide();show_item55(path);return
            except (ValueError,OSError):pass
            note.set_text('找不到该项目，请检查名称或路径。')
            entry.grab_focus();entry.select_region(0,-1)
        entry.connect('activate',submit)
        pack(actions,btn('确定',submit,'primary'))
        pack(actions,btn('取消',self.hide,'secondary'))
        self.pop('run',body,'start',entry)
    def wifi47(self,setup=None,leave=None):
        body=box('quickbody',v=True)
        body.set_size_request(368,-1)
        inner=pack(body,box('quickinner',v=True,gap=10))
        bar=pack(inner,box(gap=8))
        back=pack(bar,btn(icon('left',16),leave or self.quick,'sidebtn','返回'))
        pack(bar,label('Wi-Fi','h2'),True)
        reload_btn=end(bar,btn('刷新',lambda:scan(),'userbtn'))
        subtitle=pack(inner,label('正在查找附近的网络…','muted',limit=28))
        pane=pack(inner,EasedScroll(),True)
        pane.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        pane.set_size_request(312,min(290,max(148,self.monitor_size()[1]-315)))
        area=box(v=True,gap=6)
        pane.add(area)
        def settings():
            self.hide()
            self.show_settings('network')
            if getattr(self,'net_embed',None):self.net_embed.go('station')
        advanced=pack(pack(body,box('quickfoot')),btn(row('gear','网络和 Internet','@right',18),settings,'userbtn'),True)
        status={'trial':None,'busy':False,'closed':False}
        def alive():
            if setup is not None:return not status['closed'] and body.get_parent() is setup
            return self.opened=='wifi47' and not status['closed'] and self.overlay is own
        def lock(b):
            for w in (back,reload_btn,advanced):w.set_sensitive(not b)
        def cancel_async(tx):
            self.async_io(lambda:s25_rpc('cancel',id=tx),lambda _:None)
        def close(*_):
            status['closed']=True
            tx=status.pop('trial',None)
            if tx:cancel_async(tx)
        def message(text):
            l=pack(area,label(text,'muted'))
            l.set_line_wrap(True);l.set_max_width_chars(23);l.set_selectable(False)
        def finish(text):
            status['trial']=None
            status.pop('intent',None)
            lock(False);clear(area)
            subtitle.set_text('Wi-Fi')
            message(text)
            pack(area,btn('返回网络列表',scan,'listbtn'))
            area.show_all()
        def send(op,done,**kw):
            if status['busy'] or not alive():return
            status['busy']=True
            lock(True)
            def work():
                try:return (True,s25_rpc(op,**kw))
                except ValueError as e:return (False,str(e)[:160])
                except Exception:return (False,'网络服务暂时无响应')
            def receive(pair):
                status['busy']=False
                ok,data=pair
                if not alive():
                    if op=='apply' and ok and data.get('state') not in ('kept','reverted'):
                        cancel_async(data.get('id',kw['id']))
                    return
                if not ok:
                    tx=status.get('trial')
                    if tx:cancel_async(tx)
                    finish(data+'。未确认的更改会自动恢复。')
                    return
                done(data)
            self.async_io(work,receive)
        def decide(verb):
            tx=status.get('trial')
            if not tx:return
            if status['busy']:
                if 'intent' not in status:
                    status['intent']=verb
                    status['keep'].set_sensitive(False)
                    status['cancel'].set_sensitive(False)
                return
            status['trial']=None
            clear(area);subtitle.set_text('正在确认…' if verb=='confirm' else '正在恢复原配置…')
            send(verb,check,id=tx)
        def check(data):
            if data['state'] in ('kept','reverted'):
                finish('已保留网络设置。' if data['state']=='kept' else '已恢复原配置。'+data.get('reason',''))
                return
            first=not status.get('trial')
            if first:
                status['trial']=data['id']
                clear(area);subtitle.set_text('正在检查网络')
                message('正在验证无线连接，通过后会自动保存。' if status.get('auto') else '请确认常用应用可以联网。关闭此面板或超时会恢复原配置。')
                status['keep']=pack(area,btn('保留设置',lambda:decide('confirm'),'listbtn'))
                status['cancel']=pack(area,btn('立即恢复',lambda:decide('cancel'),'listbtn'))
                area.show_all()
                if status.get('auto'):status['keep'].hide()
            status['keep'].set_sensitive(data['state']=='ready' and data.get('left',0)>1)
            status['cancel'].set_sensitive(data['state']!='restoring')
            if data.get('left'):subtitle.set_text(str(data['left'])+' 秒后恢复  ·  '+('网络检查通过' if data['state']=='ready' else '正在检查网络'))
            if data['state']=='restoring':subtitle.set_text('正在恢复原配置…')
            tx=status['trial']
            want=status.pop('intent',None)
            if want and data['state']!='restoring' and (want=='cancel' or status['keep'].get_sensitive()):
                decide(want)
                return
            if m6_keep_ready(status.get('auto'),data):decide('confirm');return
            def poll():
                if alive() and tx==status.get('trial'):send('poll',check,id=tx)
            later(1000,poll)
        def choose(ap,action):
            clear(area)
            subtitle.set_text(ap['ssid'])
            connect=action=='connect'
            stopping=action=='stop'
            password=None
            if connect and ap['auth']!='none':
                password=pack(area,Gtk.Entry())
                password.set_visibility(False);password.set_placeholder_text('网络密码')
                password.set_input_purpose(Gtk.InputPurpose.PASSWORD)
                password.connect('activate',lambda *_:plan())
            status['auto']=m6_quick_station(status,dict(action=action,auth=ap.get('auth')))
            if status['auto']:
                message('连接成功后自动保存。检查失败或提前关闭面板将恢复原配置。')
            elif stopping:message('断开后将恢复连接前的热点设置。')
            else:
                message(('开放网络未加密。' if (connect and not password) or (action=='resume' and status['station'].get('auth')=='none') else '')+
                        ('连接将暂停本机热点。' if status['ap'].get('enabled') else '')+'检查通过后请保留设置。')
            def plan():
                if status['busy']:return
                key=password.get_text() if password else ''
                if password:password.set_text('')
                data=dict(action=action,ssid=ap['ssid'],band=ap.get('band',''),auth=ap.get('auth',''))
                clear(area);subtitle.set_text('正在检查设置…')
                def reviewed(v):
                    subtitle.set_text(ap['ssid'])
                    if not status['auto']:message('确认断开 Wi-Fi？' if stopping else '确认连接此网络？')
                    def apply():
                        if status['busy']:return
                        clear(area);subtitle.set_text('正在应用…')
                        send('apply',check,id=v['id'])
                    if status['auto']:later(350,lambda:apply() if alive() else None);return
                    pack(area,btn('确认断开' if stopping else '确认连接',apply,'listbtn'))
                    pack(area,btn('取消',show,'listbtn'))
                    area.show_all()
                send('plan',reviewed,page='station',data=data,rev=status['rev'],**{'pass':key})
            pack(area,btn('断开' if stopping else '连接',plan,'listbtn'))
            pack(area,btn('取消',show,'listbtn'))
            area.show_all()
            pane.get_vadjustment().set_value(0)
            if password:password.grab_focus()
        def show():
            clear(area);lock(False)
            st=status['station']
            self.check_link()
            connected=getattr(self,'_net84',(False,'',''))[1]=='up'
            subtitle.set_text(('已连接  ' if connected else '已启用  ')+st['saved'] if st['enabled'] and st['saved'] else '附近的网络')
            if st['saved']:
                pack(area,btn(row('network-wireless-connected-symbolic' if connected and st['enabled'] else 'network-wireless-offline-symbolic',st['saved'],'断开' if st['enabled'] else '重连',18,limit=15),
                             lambda:choose(dict(ssid=st['saved']),'stop' if st['enabled'] else 'resume'),'listbtn'))
            for ap in sorted(status['rows'],key=lambda v:-int(v['signal'])):
                if ap['ssid']==st['saved'] and st['enabled']:continue
                strength=int(ap['signal'])
                level='excellent' if strength>=-55 else 'good' if strength>=-67 else 'ok' if strength>=-77 else 'weak'
                line=box('row',gap=10)
                pack(line,Gtk.Image.new_from_icon_name('network-wireless-signal-'+level+'-symbolic',Gtk.IconSize.BUTTON))
                col=pack(line,box(v=True,gap=2),True)
                pack(col,label(ap['ssid'],limit=20))
                auth={'psk2':'WPA2','sae':'WPA3','sae-mixed':'WPA2 / WPA3','none':'开放'}.get(ap['auth'],'安全')
                pack(col,label(('5 GHz' if ap['band']=='5g' else '2.4 GHz')+'  ·  '+auth+'  ·  '+str(strength)+' dBm','small'))
                end(line,icon('right',14))
                pack(area,btn(line,lambda v=ap:choose(v,'connect'),'listbtn'))
            if not area.get_children():message('未发现可用网络，请刷新重试。')
            area.show_all();pane.get_vadjustment().set_value(0)
        def scan():
            if status['busy'] or status.get('trial'):return
            clear(area);subtitle.set_text('正在查找附近的网络…')
            def receive(rec):
                if rec.get('pending'):finish('其他网络更改正在检查，请稍后刷新。');return
                issue=rec.get('readonly') or rec.get('wifi_issue')
                if issue:finish(issue);return
                status.update(station=rec['cfg']['station'],ap=rec['cfg'].get('ap',{}),rev=rec['rev'])
                def display(rows):
                    status['rows']=rows
                    show()
                send('scan',display)
            send('read',receive)
        if setup is not None:
            advanced.get_parent().destroy()
            advanced=pack(body,btn('返回向导',leave,'userbtn'))
            pack(setup,body,True)
            body.connect('destroy',close)
            body.show_all()
            scan()
            return
        self.pop('wifi47',body,'end')
        own=self.overlay
        own.connect('destroy',close)
        scan()

    def quick(self):
        self.check_link()
        if 'quick' in self.popup_cache and self.linked==self._quick_link and self._quick_height==self.monitor_size()[1]:
            self.pop('quick',None,'end')
            self.refresh_audio()
            self.defer_status('quick')
            return
        old=self.popup_cache.pop('quick',None)
        if old:old.destroy()
        self._quick_link=self.linked
        self._quick_height=self.monitor_size()[1]
        body=box('quickbody',v=True)
        mark(body,'quickcompact',self.monitor_size()[1]<618)
        body.set_size_request(356,-1)
        grid=Gtk.Grid(row_spacing=15,column_spacing=11,column_homogeneous=True)
        main=pack(body,box('quickinner',v=True,gap=20))
        pack(main,grid)
        for i,(ic,text,key) in enumerate([('lan','Wi-Fi','wifi47'),
                ('screen','显示设置','display'),('keyboard','输入法','sogou'),
                ('camera','截图','capture'),('volume','声音输出','soundout'),('brush','个性化','personal')]):
            group=box(v=True,gap=6)
            if key=='wifi47':
                symbol=box(gap=12)
                self._wifi_icon84=pack(symbol,Gtk.Image())
                pack(symbol,Gtk.Image.new_from_icon_name('go-next-symbolic',Gtk.IconSize.MENU))
                symbol.set_halign(Gtk.Align.CENTER)
                b=btn(symbol,self.wifi47,'quickkey')
                self._wifi_button84=b
                b.connect('destroy',self.forget_quick84)
            else:b=btn(icon(ic,22),lambda k=key:self.sound_output() if k=='soundout' else self.launch(k),'quickkey',text)
            b.set_size_request(-1,50)
            if i==0:b.set_name('wifi-networks')
            pack(group,b)
            caption=pack(group,label(text,'small',.5))
            if key=='wifi47':
                self._wifi_label84=caption
                self.quick_wifi84()
            grid.attach(group,i%3,i//3,1,1)
        self.extra_keys(grid)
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
        pack(footer,btn(row('lan','网络和 Internet',size=18),lambda:self.launch('network'),'userbtn'))
        end(footer,btn(icon('gear',19),lambda:self.command('settings'),'sidebtn','打开设置'))
        self.pop('quick',body,'end')
        self.slide=slider
        self.defer_status('quick')
    def defer_status(self,kind):
        # No new worker or subprocess competing with the first menu frame.
        stamp=self.popup_stamp
        def update():
            if stamp!=self.popup_stamp or self.opened!=kind:return
            if kind=='quick' and self._volume_pending is None:self.sync_sound()
            self.sync_extra()
        later(28,update)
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
                return [(x['name'],s8_audio_title(x['name'],x.get('description'),'sinks'),x['name']==current)
                        for x in info if x.get('name') and x.get('name')!='auto_null']
            except (ValueError,TypeError,KeyError):return []
        def show(devices):
            if self.opened!='soundout' or body.get_toplevel()!=self.overlay:return
            clear(items)
            if not devices:
                pack(items,label('未发现声音输出设备','muted',.5))
            target=items
            if len(devices)>5:
                scroll=pack(items,EasedScroll())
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
        self.defer_status('date')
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
                name={'m6 桌面':'MINIAI 桌面','thunar':'文件管理器','mousepad':'记事本','xfdesktop':'桌面'}.get(name.lower(),name)
                subject=clean(data.get('summary'))
                detail=clean(data.get('body'))
                if not subject and not detail:continue
                entries[n]=(is_live,name,subject,detail,is_live and 'default' in (data.get('actions') or {}))
        clear(self.notification_box)
        self.clear_button.set_visible(bool(entries))
        self.notice_items=entries
        if getattr(self,'notice_count',None):
            self.notice_count.set_text(('通知   '+str(len(entries))) if entries else '通知')
        if not entries:
            empty='暂无通知' if active is not None or history is not None else '通知服务暂不可用'
            empty_row=pack(self.notification_box,box('noevents',gap=10))
            empty_row.set_halign(A.CENTER)
            pack(empty_row,icon('bell',20))
            pack(empty_row,label(empty,'muted'))
        for n,(is_live,name,subject,detail,opens) in self.grouped37(entries):
            card=pack(self.notification_box,box('notifyrow',v=True,gap=2))
            line=pack(card,box(gap=7))
            glyph={'MINIAI 桌面':'monitor','WorkBuddy':'workbuddy','Firefox':'firefox',
                   '文件管理器':'files','记事本':'notes'}.get(name,'bell')
            pack(line,icon(glyph,18))
            pack(line,label(name,'caption',limit=15),True)
            if is_live:pack(line,label('新通知','newnote'))
            end(line,btn(icon('close',13),lambda k=n:self.dismiss_notice(k),'noticex','关闭通知'))
            text=box(v=True,gap=2)
            if subject:pack(text,label(subject,'strong',limit=22))
            if detail:
                line=pack(text,label(detail,'muted',limit=27))
                line.set_line_wrap(True);line.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR);line.set_lines(2)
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
        self.notice_count=pack(toprow,label('通知','section'),True)
        self.notice_quiet=pack(toprow,btn('免打扰',self.toggle_quiet,'secondary'))
        self.clear_button=pack(toprow,btn('全部清除',self.dismiss_notice,'secondary','从本次桌面会话的通知中心清除'))
        self.clear_button.show_all()
        self.clear_button.set_no_show_all(True)
        self.clear_button.hide()
        self.notification_scroll=area=pack(body,EasedScroll())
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

    def setup_settings_screen84(self,win):
        # Keep the layer shell, lock screen, global key handling and desktop
        # on their original display. Only the Settings window needs a screen
        # which can report absolute GTK cursor positions to Sogou.
        if TEST or not Path('/opt/sogou/daemon.py').is_file():return
        name=os.environ.get('DISPLAY','')
        match=re.fullmatch(r':([0-9]+)(?:\.0)?',name)
        if not match or not (Path('/tmp/.X11-unix')/('X'+match[1])).is_socket():return
        display=getattr(self,'_settings_display84',None)
        if not display or display.is_closed():
            try:display=Gdk.Display.open(name)
            except (GLib.Error,RuntimeError):return
            if not display or not hasattr(display,'get_xdisplay'):return
            self._settings_display84=display
            Gtk.StyleContext.add_provider_for_screen(display.get_default_screen(),self.css,T+2)
        win.set_screen(display.get_default_screen())
        win.set_wmclass('m6-settings','m6-settings')
        self.sync_settings_theme84()
    def sync_settings_theme84(self):
        d=getattr(self,'_settings_display84',None)
        if d and not d.is_closed():
            settings=Gtk.Settings.get_for_screen(d.get_default_screen())
            settings.set_property('gtk-application-prefer-dark-theme',self.dark37)
            settings.set_property('gtk-enable-animations',self.cfg['motion'])
    def show_settings(self,mode,*,refresh=False):
        if self.present_modal():return
        if self.settings:
            if refresh or mode!=self.pref_mode or self.pref_search.get_text():self.goto(mode)
            self.settings.deiconify()
            self.settings.present()
            wins=self.groups.get('settings',[])
            if len(wins)==1:self.focus(wins[0])
            return
        win=self.settings=Gtk.ApplicationWindow(application=self,title='设置')
        self.setup_settings_screen84(win)
        win.set_icon(pix('settings',48))
        width,height=self.monitor_size()
        win.set_default_size(min(984,width-46),min(698,height-111))
        win.set_size_request(min(450,width-36),min(340,height-108))
        win.connect('destroy',self.settings_closed)
        win.connect('key-press-event',self.settings_key)
        layout=box('control',gap=0)
        self.settings_short=height<680
        mark(layout,'smallsettings',self.settings_short)
        mark(layout,'shortsidebar',height<785)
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
        pack(who,label('MINIAI-S900','strong'))
        self.user63=pack(who,label(profile63()['name'],'muted',limit=11))
        pack(side,btn(account,lambda:self.goto('accounts'),'accountbtn','管理本地账户'))
        self.pref_search=find=pack(side,style(Gtk.SearchEntry(),'findsetting'))
        find.set_placeholder_text('查找设置')
        find.set_width_chars(10)
        find.get_accessible().set_name('查找设置')
        self.setting_preedit=False
        find.connect('preedit-changed',lambda _,txt:setattr(self,'setting_preedit',bool(txt)))
        find.connect('changed',self.setting_find)
        find.connect('activate',lambda *_:self.choose_setting())
        find.connect('stop-search',lambda *_:find.set_text(''))
        nav_scroll=pack(side,EasedScroll(),True)
        nav_scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        pages=box(v=True,gap=3)
        nav_scroll.add(pages)
        self.nav={}
        self.nav_items=[('settings','screen','系统'),('network','lan','网络和 Internet'),*SUITE_NAV,
            ('devices',S8_DEVICES,'设备管理'),('personal','brush','个性化'),('pointer','mouse','鼠标指针'),('defaults','appmenu','默认应用'),
            ('runtime','disk','运行与存储'),
            ('graphics','graphics','图形与性能'),('startsettings','start','开始菜单'),
            ('taskbar','desktop','任务栏'),('keys','keyboard','快捷键'),('updates',S8_UPDATES,'系统更新'),('about','info','关于')]
        for key,im,title in self.nav_items:
            self.nav[key]=pack(pages,btn(row(im,title,size=20),lambda a=key:self.goto(a),'nav'))
        end(side,btn(row('taskmgr','任务管理器',size=18),lambda:self.launch('taskmgr'),'nav'))
        main=pack(layout,box(v=True),True)
        top=pack(main,box('titleband',gap=9))
        self.back_button=pack(top,btn(icon('back',18),self.pref_back,'backbutton','返回  Alt + ←'))
        self.pref_title=pack(top,label('','page-title'),True)
        scroll=self.content_scroll=pack(main,EasedScroll(),True)
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC,Gtk.PolicyType.AUTOMATIC)
        self.detail=box('detail',v=True,gap=7)
        self.detail.set_valign(A.START)
        scroll.add(self.detail)
        self.settings_layout(win,layout,side,top)
        self.goto(mode)
        win.show_all();win.present()
        self.nav['settings' if mode=='display' else mode].grab_focus()
    def settings_layout(self,win,layout,side,top):
        # Shrink the navigation, never the neighbour's working area. Keep the same
        # SearchEntry (including its IME state and callbacks) during a resize.
        entry=self.pref_search
        menu=btn(icon('open-menu-symbolic',18),self.settings_categories,'backbutton','设置分类')
        pack(top,menu)
        top.reorder_child(menu,0)
        menu.set_no_show_all(True)
        menu.get_child().show()
        self.category_menu=menu
        self.categories=None
        self.folded_nav=False
        def adapt(widget,width):
            if self.settings is not win:return False
            folded=width<870
            if folded==self.folded_nav:return False
            self.folded_nav=folded
            if self.categories:self.categories.popdown()
            mark(layout,'folded',folded)
            had_focus=entry.has_focus()
            first,last=entry.get_selection_bounds() or (entry.get_position(),)*2
            entry.get_parent().remove(entry)
            if folded:
                end(top,entry)
                side.hide()
                menu.show()
            else:
                pack(side,entry)
                side.reorder_child(entry,1)
                menu.hide()
                side.show()
            if had_focus:
                entry.grab_focus()
                entry.select_region(first,last)
            return False
        def allocated(widget,rect):
            if self.settings is win and (rect.width<870)!=self.folded_nav and not widget._adapt_wait:
                widget._adapt_wait=True
                def update():
                    widget._adapt_wait=False
                    if self.settings is win:adapt(widget,widget.get_allocated_width())
                    return False
                GLib.idle_add(update)
        layout._adapt_wait=False
        layout.connect('size-allocate',allocated)
    def settings_categories(self):
        if not self.folded_nav:return
        if self.categories:
            self.categories.popdown()
            return
        anchor=self.category_menu
        pop=self.categories=style(Gtk.Popover.new(anchor),'control','s8categories')
        pop.set_position(Gtk.PositionType.BOTTOM)
        def finished(w):
            if self.categories is w:self.categories=None
            w.destroy()
        pop.connect('closed',finished)
        def select(key):
            pop.popdown()
            if key=='taskmgr':self.launch(key)
            else:self.goto(key)
        scroll=EasedScroll()
        scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        scroll.set_size_request(211,min(506,max(182,self.settings.get_allocated_height()-124)))
        pop.add(scroll)
        body=box(v=True,gap=2)
        scroll.add(body)
        for key,symbol,text in self.nav_items+[('taskmgr','taskmgr','任务管理器')]:
            b=pack(body,btn(row(symbol,text,size=18),lambda k=key:select(k),'nav'))
            mark(b,'selected',key==self.pref_mode or (key=='settings' and self.pref_mode=='display'))
        pop.show_all()
        pop.popup()
    def settings_key(self,w,e):
        entry=self.pref_search
        if entry.has_focus() and self.setting_preedit:return False
        if e.state & Gdk.ModifierType.CONTROL_MASK and e.keyval in (Gdk.KEY_f,Gdk.KEY_F):
            entry.grab_focus();entry.select_region(0,-1);return True
        if e.state & Gdk.ModifierType.MOD1_MASK and e.keyval==Gdk.KEY_Left:
            self.pref_back();return True
        if e.keyval==Gdk.KEY_Escape:
            if entry.get_text():entry.set_text('')
            elif self.net_embed and self.net_embed.page!='overview':self.pref_back()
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
        if self.net_embed and self.net_embed.page!='overview':
            self.net_embed.go('overview');return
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
        mark(self.detail,'systempage',False)
        clear(self.detail)
        for b in self.nav.values():mark(b,'selected',False)
        self.find_controls=[]
        self.find_index=0
        selected=[('buddyFocus','workbuddy','优先响应 WorkBuddy 操作',
                   '前台响应 点击延迟 卡顿 流畅 qiantai xiangying',
                   lambda:self.goto('graphics',focus_response=True)),
                  ('windowEffects','play','窗口动效','切换 最大化 还原 最小化 平滑 dongxiao 动画',lambda:self.goto('graphics',focus_response='windowEffects')),
                  ('pulse','graphics','操作时短时提速','拖动 点击响应 性能 jiasu',lambda:self.goto('graphics',focus_response='pulse')),
                  ('idle','clock','锁屏','锁屏 屏保 免密码 休息 自动 suoping daiji winl',lambda:self.goto('personal',focus_response=True))]
        for k,im,title in self.nav_items:
            keys=SUITE_SEARCH[k] if k in SUITE_SEARCH else self.apps[k][3]
            if k=='network':keys='网线 有线网络 以太网 ethernet network wangluo'
            selected.append((k,im,title,keys,lambda target=k:self.goto(target)))
        for part,title,icon_name,keywords in [
            ('station','连接 Wi-Fi','lan','无线网卡 扫描 自动重连 wifi'),
            ('policies','家庭管理','lan','设备流量 家长控制 固定地址 MAC DHCP'),
            ('tunnel','VPN','router','WireGuard 私有网络'),
            ('utilities','网络工具','lan','修复 测速 SMB 文件共享 映射 代理'),
            ('overview','路由管理','router','网络概览 网速 网络管理'),
            ('ap','无线网络','lan','WiFi Wi-Fi 无线 热点 密码 频段'),
            ('lan','局域网','lan','LAN DHCP 网关 地址池'),
            ('wan','上网设置','internet','拨号 IP PPPoE WAN DNS'),
            ('check','网络诊断','lan','检查 网络故障'),
            ('clients','联网设备','computer','在线设备 限速 终端'),
            ('security','安全中心','router','防火墙 入站 端口转发'),
            ('advanced','高级网络设置','gear','IPv6 MTU 还原点')]:
            selected.append(('net_'+part,icon_name,title,keywords,lambda t=part:self.network_part(t)))
        for k in ('display','sound','sogou','taskmgr','files'):
            title,im,_,keys=self.apps[k]
            selected.append((k,im,title,keys,lambda target=k:self.launch(target)))
        for k,im,title,words,fn in sorted(selected,key=lambda s:not fold_text(s[2]).startswith(query)):
            if all(x in fold_text(title+' '+words) for x in query.split()):
                b=self.option(im,title,None,fn)
                self.find_controls.append((b,fn))
        if not self.find_controls:
            pack(self.detail,label('没有找到相关设置','muted'))
        self.detail.show_all()
        self.content_scroll.get_vadjustment().set_value(0)
        self.select_setting()
    net_embed=None
    _router_preview=None
    def settings_closed(self,*_):
        self._router_preview=None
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
    def browse(self):
        if self.present_modal():return
        dialog=Gtk.FileChooserDialog(title='选择桌面背景',transient_for=self.settings,modal=True,destroy_with_parent=True,action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons('取消',Gtk.ResponseType.CANCEL,'选择图片',Gtk.ResponseType.ACCEPT)
        dialog.set_current_folder(str(HOME/'图片'))
        filt=Gtk.FileFilter();filt.set_name('图片文件');filt.add_pixbuf_formats();dialog.add_filter(filt)
        def selected(d,response):
            path=d.get_filename() if response==Gtk.ResponseType.ACCEPT else None
            d.destroy()
            if path and self.settings:self.apply_wall(path)
        dialog.connect('response',selected)
        dialog.show()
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
    def graphics_page(self,focus=False):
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
        end(info,btn(icon('right',15),lambda:self.launch('display'),'sidebtn','显示设置'))
        end(info,badge)
        stats=pack(body,box(gap=9,homogeneous=True))
        stats.set_tooltip_text('最近 30 秒')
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
        end(state,btn('打开视频',lambda:self.launch('player'),'secondary'))
        pack(body,label('应用硬件加速','prefhead'))
        flagdir=HOME/'.config/m6-graphics'
        def switch_app(key,name,sym):
            file=flagdir/(key+'-cpu')
            available=(accel/'active').is_file() and not (accel/(key+'-cpu')).exists()
            row=pack(body,box('option','optionbg','gpuoption',gap=14))
            pack(row,icon(sym,23))
            column=pack(row,box(v=True,gap=2),True)
            pack(column,label(name,'optionname'))
            caption=pack(column,label('系统当前使用兼容模式','muted',0,36))
            w=end(row,Gtk.Switch())
            w.set_valign(A.CENTER)
            w.get_accessible().set_name(name)
            def sync(*_):
                enabled=available
                w.blocked=True
                w.set_sensitive(enabled)
                w.set_active(enabled and not file.exists())
                w.blocked=False
                caption.set_no_show_all(True)
                caption.set_visible(not enabled)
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
            return w
        switch_app('workbuddy','WorkBuddy 图形加速','workbuddy')
        pack(body,style(label('重启应用后生效','hint'),'gpuhint'))
        pack(body,label('前台响应','prefhead'))
        focus_switch=Gtk.Switch(active=self.cfg['buddyFocus'])
        focus_switch.get_accessible().set_name('优先响应 WorkBuddy 操作')
        def change_focus(control,_):
            self.cfg['buddyFocus']=control.get_active()
            self.save()
            self.buddy_focus.change(self,self.cfg['buddyFocus'] and self.active_key=='workbuddy')
        focus_switch.connect('notify::active',change_focus)
        self.option('workbuddy','优先响应 WorkBuddy 操作',None,ctrl=focus_switch)
        effects=self.effect_control('instant-windows','play','窗口动效',None)
        boost=self.effect_control('no-pulse','graphics','操作时短时提速',None)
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
                draw(1,value,(f'{cores} 核在线' if cores else '在线核心数未知')+temperature)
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
        return {'windowEffects':effects,'pulse':boost}.get(focus,focus_switch)

    def subtle(self,text):
        note=label(text,'hint')
        note.set_line_wrap(True);note.set_max_width_chars(51)
        note.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        return pack(self.detail,note)
    def free_text(self):
        try:
            total,_,free=shutil.disk_usage('/home' if TEST else HOME)
            return f'可用 {free/2**30:.1f} GiB，共 {total/2**30:.1f} GiB'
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
        pack(ident,label('MINIAI-S900','device-name'))
        pack(ident,label('TsingWin·MINIAI','muted'))
        model,cores=processor_specs()
        specs=[('产品型号','MINIAI-S900'),('主板型号','TsingWin·MINIAI-S900'),('处理器',model)]
        if cores:specs.append(('核心配置',cores))
        specs.extend([('内存',self.machine_ram()),('图形处理器','Mali-G610'),
                      ('存储空间',self.free_text()),('系统类型','64 位 ARM 系统')])
        try:
            seconds=int(float(Path('/proc/uptime').read_text().split()[0]))
            uptime=f'{seconds//86400} 天 {(seconds//3600)%24} 小时 {(seconds//60)%60} 分钟'
        except (OSError,ValueError,IndexError):uptime='暂不可用'
        osinfo=[('系统','TsingWin·MINIAI'),('内核',os.uname().release),
                ('桌面','MINIAI 桌面 '+S8_VERSION+'  ·  Wayland'),('运行时间',uptime)]
        copy=btn('复制规格',None,'secondary')
        copy.connect('clicked',lambda b:self.copy_value('\n'.join(k+'  '+v for k,v in specs+osinfo),b))
        copy.set_valign(A.CENTER)
        end(device,copy)
        pack(self.detail,label('设备规格','prefhead'))
        self.facts(specs)
        pack(self.detail,label('系统信息','prefhead'))
        self.facts(osinfo)
        self.option('graphics','图形与性能',None,lambda:self.goto('graphics'))
    def network_page(self):
        self.net_embed=s800_network_content(self)
    def network_part(self,part):
        self.goto('network')
        if self.net_embed and part!='overview':self.net_embed.go(part)
    @staticmethod
    def web_handlers():
        return {s:Gio.AppInfo.get_default_for_uri_scheme(s) for s in ('http','https')}
    def set_web(self,desktop_id):
        if desktop_id not in ('miniai-s800-firefox.desktop','firefox.desktop','miniai-google-chrome.desktop','google-chrome.desktop'):return
        target=self.s25_app(desktop_id)
        if not target or not target.supports_uris():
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
        self.option("appmenu","按文件类型选择",None,lambda:self.show_settings("filetypes"))
        handlers=self.web_handlers()
        names={'firefox.desktop':'Firefox','miniai-s800-firefox.desktop':'Firefox'}
        def title(app):
            return names.get(app.get_id(),app.get_display_name()) if app else '尚未选择'
        pack(self.detail,label('默认浏览器','prefhead'))

        shown=set()
        for ident in ('miniai-s800-firefox.desktop','firefox.desktop','miniai-google-chrome.desktop','google-chrome.desktop'):
            app=self.s25_app(ident)
            if not app or not app.supports_uris() or not app.should_show():continue
            name=title(app)
            if name in shown:continue
            shown.add(name)
            chosen=all(a and a.get_id()==ident for a in handlers.values())
            if chosen:button=style(label('当前默认','statusok'),'chosenapp')
            else:button=btn('设为默认',lambda browser=ident:self.set_web(browser),'secondary')
            self.option(app.get_icon() or 'internet',name,None,ctrl=button)
        if not shown:pack(self.detail,label('未找到可打开网页的浏览器','muted'))
        pack(self.detail,label('链接类型','prefhead'))
        self.facts([(name.upper(),title(app)) for name,app in handlers.items()])

        self.option('graphics','图形与性能',None,lambda:self.goto('graphics'))
    def start_settings(self):
        self.option('files','常用位置',None,ctrl=self.toggle('showPlaces'))
        self.option('clock','显示最近打开的文件',None,ctrl=self.toggle('showRecent'))
        self.option('search','搜索本地文件',None,ctrl=self.toggle('localFiles'))
        self.option('start','恢复默认固定项',None,ctrl=btn('恢复默认',lambda:self.set_cfg('startPins',list(START_DEFAULT)),'secondary'))



    def goto(self,mode,back=False,focus_response=False):
        if not self.settings or (mode not in self.nav and mode!='display'):return
        if mode=='updates' and self.pref_mode==mode and not back and not self.pref_search.get_text() and self.pref_title.get_text()=='系统更新':return
        group='settings' if mode=='display' else mode
        if self.pref_mode and self.pref_mode!=mode and not back:
            self.pref_history=(self.pref_history+[self.pref_mode])[-16:]
        if mode!='software':self.detail54='';self.tab54='已安装';self.last54=''
        self.pref_mode=mode
        self.resetting_find=True
        self.pref_search.set_text('')
        self.resetting_find=False
        self.find_controls=[]
        self.back_button.set_sensitive(bool(self.pref_history) or mode!='settings')
        for k,n in self.nav.items():mark(n,'selected',k==group)
        body=self.detail
        mark(body,'systempage',mode=='settings')
        body.set_spacing(5 if mode=='runtime' else 7)
        clear(body)
        self.content_scroll.cancel_step()
        self.content_scroll.get_hadjustment().set_value(0)
        self.content_scroll.get_vadjustment().set_value(0)
        self.pref_title.set_text('系统  ›  显示' if mode=='display' else next(t for k,i,t in self.nav_items if k==mode))
        if mode in SUITE_SEARCH:self.suite_page(mode)
        elif mode=='display':
            import runpy
            helper=Path('/usr/local/bin/r5s-display-settings')
            if PRIVATE_IM_TEST and (RUN.parent.parent/helper.name).is_file():
                helper=RUN.parent.parent/helper.name
            runpy.run_path(str(helper))['show_page'](self,globals())
        elif mode=='settings':
            info=pack(body,box('machine',gap=14))
            pack(info,icon('monitor',61))
            txt=pack(info,box(v=True,gap=4),True)
            pack(txt,label('MINIAI-S900','device-name'))
            pack(txt,label(processor_specs()[0]+'  ·  '+self.machine_ram()+' 内存','muted'))
            end(info,btn('设备信息',lambda:self.goto('about'),'secondary')).set_valign(A.CENTER)
            W,H,hz,scale=self.output_mode()
            res=f'{W} × {H}   ·   缩放 {scale:.0%}'
            if hz>0:res+=f'   ·   {hz:g} Hz'
            self.option('screen','显示',res,lambda:self.goto('display'))
            self.option('volume','声音',None,lambda:self.launch('sound'))
            self.option('internet','网络和 Internet',None,lambda:self.goto('network'))
            self.option('mouse','鼠标指针',None,lambda:self.goto('pointer'))
            self.option('ibus','语言和输入',None,lambda:self.launch('sogou'))
            self.option('keyboard','输入、屏幕和时间',None,lambda:self.goto('hardware'))
            self.option('power','锁屏与电源',None,lambda:self.goto('battery'))
            self.option('appmenu','应用和打印',None,lambda:self.goto('software'))
            self.option(S8_DEVICES,'设备管理',None,lambda:self.goto('devices'))
            self.option('disk','运行与存储',self.free_text(),lambda:self.goto('runtime'))
            self.option(S8_UPDATES,'系统更新','桌面版本 '+S8_VERSION,lambda:self.goto('updates'))
            self.option('brush','个性化',None,lambda:self.goto('personal'))
            self.option('info','关于',None,lambda:self.goto('about'))
        elif mode=='runtime':self.runtime_page()
        elif mode=='devices':self.devices_page()
        elif mode=='updates':self.updates_page()
        elif mode=='about':self.about_page()
        elif mode=='network':self.network_page()
        elif mode=='defaults':self.defaults_page()
        elif mode=='startsettings':self.start_settings()
        elif mode=='pointer':
            self.option('mouse','鼠标操作',None,lambda:self.goto('hardware'))
            self.pointer_page()
        elif mode=='graphics':response_switch=self.graphics_page(focus_response)
        elif mode=='personal':
            self.appearance37(body)
            self.wall_grid(body)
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
            self.option('mouse','鼠标指针',None,lambda:self.goto('pointer'))
            pack(body,label('桌面图标','prefhead'))
            size=str(self.read_desktop('/desktop-icons/icon-size','uint',48))
            sizes=[(32,'小图标'),(48,'中等图标'),(68,'大图标')]
            if size not in ('32','48','68'):sizes.append((size,'当前大小（'+size+'）'))
            self.option('view','图标大小',None,ctrl=self.combo(sizes,size,lambda s:self.write_desktop('/desktop-icons/icon-size','uint',s)))
            self.desktop_hover()
            self.arrange_options()
            pack(body,label('锁屏与电源','prefhead'))
            response_switch=self.idle_control()
            self.option('power','电源管理','关闭显示器与唤醒',lambda:self.goto('battery'))
            pack(body,label('桌面布局','prefhead'))
            self.option('start','开始菜单',None,lambda:self.goto('startsettings'))
            self.option('desktop','任务栏',None,lambda:self.goto('taskbar'))
        elif mode=='taskbar':
            self.option('desktop','任务栏对齐方式',None,ctrl=self.combo([('center','居中'),('left','靠左')],self.cfg['position'],lambda v:self.set_cfg('position',v)))
            self.option('tiles','任务栏高度',None,ctrl=self.combo([(48,'紧凑'),(52,'标准')],self.cfg['bar'],lambda v:self.set_cfg('bar',int(v))))
            state='hidden' if not self.cfg['search'] else 'icon' if self.cfg['searchIcon'] else 'box'
            def search_mode(v):
                self.cfg['search']=v!='hidden'
                self.set_cfg('searchIcon',v=='icon')
            self.option('search','搜索',None,ctrl=self.combo([('hidden','隐藏'),('icon','仅搜索图标'),('box','搜索框')],state,search_mode))
            self.option('desktop','任务视图',None,ctrl=self.toggle('taskView'))
            self.option('desktop','快速切换窗口',None,ctrl=self.toggle('quickSwitch'))
            self.option('desktop','窗口预览',None,ctrl=self.toggle('taskPreview'))
            self.option('monitor','显示桌面',None,ctrl=self.toggle('showDesktop'))
            self.option('clock','显示日期',None,ctrl=self.toggle('showDate'))
            self.option('play','任务栏动效',None,ctrl=self.toggle('motion'))
            self.option('pin','恢复默认固定项',None,ctrl=btn('恢复默认',lambda:self.set_cfg('pinned',list(PREFS['pinned'])),'secondary'))

        else:
            for command,hotkey in [('开始菜单','Win'),('打开搜索','Win + S'),('快捷设置','Win + A'),('文件资源管理器','Win + E'),('文件快速预览','选中文件后按空格'),('新建文件夹标签页','Ctrl + T'),('文件夹地址栏','Ctrl + L'),('运行','Win + R'),('切换任务栏应用','Win + 数字键'),('新开应用窗口','Win + Shift + 数字键'),
                ('立即锁屏','Win + L'),('显示或还原桌面','Win + D'),('窗口预览','Alt + Tab'),('任务视图','Win + Tab'),('向左或向右分屏','Win + ←  /  →'),
                ('分屏布局','Win + Z 或右键最大化按钮'),('三栏分屏','Win + Z，再按 7，再按 1、2 或 3'),('还原分屏窗口','Win + Shift + ↓'),
                ('最大化或还原','Win + ↑'),('最小化','Win + ↓'),('设置','Win + I'),('常用工具','Win + X'),('通知中心和日历','Win + N'),('任务管理器','Ctrl + Shift + Esc'),
                ('终端','Win + T'),('中英文切换','轻按 Shift 或 Ctrl + 空格'),('选区截图与标注' if OFFICE_READY else '截图','Alt + A 或 Win + Shift + S'),('整屏保存到图片文件夹','Print Screen')]:
                line=pack(body,box('keyline',gap=10))
                pack(line,label(command),True);end(line,label(hotkey,'muted'))
        body.show_all()
        if mode in ('graphics','personal') and focus_response:
            # Focus only when arriving from the matching search result.
            def reveal_response():
                if response_switch.get_mapped() and self.pref_mode==mode:
                    response_switch.grab_focus()
                    adj=self.content_scroll.get_vadjustment()
                    adj.set_value(max(0,adj.get_upper()-adj.get_page_size()))
                return GLib.SOURCE_REMOVE
            GLib.idle_add(reveal_response)

if __name__=='s800_update_view' and '--self-test' not in sys.argv:
    rc=sp.run(['/usr/bin/gdbus','call','--session','--dest','local.m6.Desktop',
        '--object-path','/local/m6/Desktop','--method','org.gtk.Actions.Activate',
        'updates','[]','{}'],stdout=sp.DEVNULL,timeout=8).returncode
    raise SystemExit(rc)

if __name__ == '__main__':
    os.umask(0o077)
    GLib.set_prgname('m6-settings')
    GLib.set_application_name('MINIAI 桌面')
    app=Desktop()
    sys.exit(app.run(sys.argv))
