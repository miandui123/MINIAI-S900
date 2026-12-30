#!/usr/bin/python3
"""Native S800 Xcursor themes shared by the installation helper and the panel.
Generate only the requested 1x and 2x sizes. The shell never tracks the pointer.
"""
import hashlib
import json
import os
import re
import stat
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from array import array
from functools import lru_cache
from pathlib import Path

HERE=Path(__file__).resolve().parent
HOME=Path.home()
RUN=Path(os.environ.get('XDG_RUNTIME_DIR','/nonexistent'))
DATA=HOME/'.local/share/s800-ui-v11'
ICONS=HOME/'.local/share/icons'
RECORD=DATA/'pointer.json'
ENV=HOME/'.config/labwc/environment.d/90-s800-pointer.env'
SLOTS=('S800-Pointer-A','S800-Pointer-B')
SIZES=(20,24,28,32,40,48,64)
SCHEMES={'white':'#ffffff','black':'#101216','yellow':'#ffef00','color':'#19b9ff'}
DEFAULT={'style':'white','size':32,'color':'#19b9ff'}
SCHEMA='org.gnome.desktop.interface'
KEYS=('cursor-theme','cursor-size')
# Standard Wayland names plus the X11/GDK names for the same geometry.
NAMES={
    'default':'left_ptr arrow top_left_arrow left-arrow draft_small draft_large right_ptr',
    'pointer':'hand2 hand pointing_hand pointing-hand link 9d800788f1b08800ae810202380a0822 e29285e634086352946a0e7090d73106',
    'grab':'hand1 openhand open_hand open-hand 5aca4d189052212118709018842178c0',
    'grabbing':'closedhand closed_hand closed-hand dnd-move 208530c400c041818281048008011002',
    'text':'xterm ibeam text-cursor',
    'vertical-text':'vertical_text',
    'ew-resize':'e-resize w-resize right_side left_side sb_h_double_arrow size_hor h_double_arrow 028006030e0e7ebffc7f7070c0600140',
    'ns-resize':'n-resize s-resize top_side bottom_side sb_v_double_arrow size_ver v_double_arrow 00008160000006810000408080010102',
    'nwse-resize':'nw-resize se-resize top_left_corner bottom_right_corner bd_double_arrow size_fdiag c7088f0f3e6c8088236ef8e1e3e70000',
    'nesw-resize':'ne-resize sw-resize top_right_corner bottom_left_corner fd_double_arrow size_bdiag fcf1c3c7cd4491d801f1e1c78f100000',
    'col-resize':'split_h horizontal-resize',
    'row-resize':'split_v vertical-resize',
    'move':'all-scroll all-resize fleur size_all sizing dnd-copy-move',
    'crosshair':'cross cross_reverse tcross diamond_cross plus',
    'cell':'crosshair-cell',
    'zoom-in':'zoom_in',
    'zoom-out':'zoom_out',
    'not-allowed':'no-drop forbidden crossed_circle circle dnd-none dnd-no-drop no-drop-indicator 03b6e0fcb3499374a867c041f52298f0',
    'wait':'watch clock busy',
    'progress':'left_ptr_watch half-busy 08e8e1c95fe2fc01f976f1e063a24ccd 3ecb610c1bf2410f44200f48c40d3599',
    'copy':'dnd-copy copy_arrow 1081e37283d90000800003c07f3ef6bf',
    'alias':'dnd-link link_arrow shortcut 6407b0e94181790501fd1e167b474872',
    'context-menu':'dnd-ask context_menu',
    'help':'question_arrow whats_this left_ptr_help 5c6cd98b3f3ebcb1f9c7f1c204630408',
    'up-arrow':'center_ptr sb_up_arrow',
    'pencil':'pen',
    'X_cursor':'pirate',
}
ALIASES={alias:g for g,words in NAMES.items() for alias in words.split()}
TYPE=0xfffd0002
MAGIC=0x72756358

def check(ok,reason):
    if not ok:raise ValueError(reason)

def choice(style,size,color):
    check(isinstance(style,str) and style in (*SCHEMES,'classic'),'unknown pointer style')
    check(type(size)==int and size in SIZES and (style!='classic' or size==24),'invalid pointer size')
    check(isinstance(color,str) and re.fullmatch('#[a-fA-F0-9]{6}',color),'invalid pointer color')
    return dict(style=style,size=size,color=color.lower())

def paint(style,color,name):
    rgb=color if style=='color' else SCHEMES[style]
    fill=tuple(bytes.fromhex(rgb[1:]))
    r,g,b=fill
    def linear(v):
        v/=255.
        return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4
    lum=.2126*linear(r)+.7152*linear(g)+.0722*linear(b)
    dark=(9,12,16)
    edge=dark if lum>.19 else (255,255,255)
    if style=='white' and name in ('text','vertical-text','crosshair'):fill,edge=edge,fill
    badge=(230,45,54) if name=='not-allowed' else (0,124,237)
    if name=='not-allowed':fill=(255,255,255)
    if name in ('copy','alias','help','progress','wait') and style=='color':
        # Keep the symbols legible even with a cobalt custom pointer.
        badge=dark if lum>.19 else (231,244,255)
    return fill,edge,badge

@lru_cache(1)
def atlas():
    return zipfile.ZipFile(HERE/'pointer.atlas')

def mouse_icon(size):
    size=min((16,18,20,22,24,25,26,28,32,36,40,44,48,52,56,64,80,96),key=lambda s:abs(size-s))
    return size,atlas().read(f'button/{size}')

@lru_cache(28)
def masks(size,name):
    buf=atlas().read(f'{size}/{name}')
    actual,x,y,frames=struct.unpack_from('<4H',buf)
    check(size==actual and 0<=x<size and 0<=y<size and frames in (1,12)
          and len(buf)==8+4*frames*size*size,'invalid pointer atlas')
    return x,y,frames,buf[8:]

def compose(mask,colors,straight=False):
    """Convert mask coverage to little-endian premultiplied BGRA or straight RGBA."""
    check(sys.byteorder=='little' and array('I').itemsize==4,'unsupported byte order')
    source=array('I',mask)
    tracks=list(zip(*colors))
    def pixel(v):
        a=v>>24
        if not a:return 0
        f,e,t=v&255,(v>>8)&255,(v>>16)&255
        if straight:
            r,g,b=(min(255,(p*f+q*e+s*t+a//2)//a) for p,q,s in tracks)
            return (a<<24)|(b<<16)|(g<<8)|r
        r,g,b=(min(a,(p*f+q*e+s*t+127)//255) for p,q,s in tracks)
        return (a<<24)|(r<<16)|(g<<8)|b
    table={v:pixel(v) for v in set(source)}
    return array('I',map(table.__getitem__,source)).tobytes()

@lru_cache(72)
def preview(style,size,color,name):
    name=ALIASES.get(name,name)
    if style=='classic':
        source=Path('/usr/share/icons/Adwaita/cursors')/name
        check(name in NAMES and source.is_file(),'original cursor unavailable')
        raw=source.read_bytes()
        count=struct.unpack_from('<I',raw,12)[0]
        entries=[struct.unpack_from('<3I',raw,16+12*i) for i in range(count)]
        _,_,offset=min((row for row in entries if row[0]==TYPE),key=lambda entry:abs(entry[1]-size))
        header,_,_,_,w,h=struct.unpack_from('<6I',raw,offset)
        check(w==h and 0<w<=192,'unknown original cursor geometry')
        beg=offset+header
        result=bytearray()
        for b,g,r,a in struct.iter_unpack('4B',raw[beg:beg+w*h*4]):
            result.extend((min(255,r*255//max(a,1)),min(255,g*255//max(a,1)),min(255,b*255//max(a,1)),a))
        return w,bytes(result)
    _,_,_,mask=masks(size,name)
    return size,compose(mask[:4*size*size],paint(style,color,name),True)

def xcursor(spec,name):
    check(name in NAMES and spec['style'] in SCHEMES,'unknown pointer')
    images=[]
    colors=paint(spec['style'],spec['color'],name)
    for size in (spec['size'],spec['size']*2):
        x,y,count,mask=masks(size,name)
        converted=compose(mask,colors)
        stride=4*size*size
        header=struct.pack('<9I',36,TYPE,size,1,size,size,x,y,68 if count>1 else 0)
        for index in range(count):
            images.append((size,header+converted[index*stride:(index+1)*stride]))
    result=bytearray(struct.pack('<4I',MAGIC,16,0x10000,len(images)))
    offset=16+12*len(images)
    for size,raw in images:
        result.extend(struct.pack('<3I',TYPE,size,offset))
        offset+=len(raw)
    return bytes(result)+b''.join(raw for _,raw in images)


def clean(path,kind=stat.S_ISREG):
    check(path.resolve()==path and not path.is_symlink(),'unexpected link: '+str(path))
    if path.exists():
        st=path.lstat()
        check(st.st_uid==1000 and kind(st.st_mode),'wrong file owner or type: '+str(path))

def secure_dir(path):
    clean(path,stat.S_ISDIR)
    path.mkdir(mode=0o700,parents=True,exist_ok=True)
    clean(path,stat.S_ISDIR)

def save(path,buf):
    clean(path)
    if buf is None:
        if path.exists():path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as fp:
        try:
            fp.write(buf)
            fp.flush()
            os.fsync(fp.fileno())
            fp.close()
            os.replace(fp.name,path)
        finally:
            Path(fp.name).unlink(missing_ok=True)

def readrec():
    clean(RECORD)
    if not RECORD.exists():return None
    check(RECORD.stat().st_size<=4096,'invalid pointer settings length')
    rec=json.loads(RECORD.read_bytes())
    original=rec['original']
    check(rec['version']==1 and isinstance(original,list) and len(original)==2 and
          original[0] in (None,'Adwaita') and original[1] in (None,24),'invalid previous preference')
    choice(**rec['spec'])
    slots=rec['slots']
    check(isinstance(slots,dict) and set(slots)<=set(SLOTS) and
          all(re.fullmatch('[0-9a-f]{64}',s) for s in slots.values()),'invalid stored theme')
    check((rec['theme']=='Adwaita' if rec['spec']['style']=='classic' else rec['theme'] in slots),
          'unknown active pointer theme')
    return rec

def current():
    rec=readrec()
    return rec['spec'] if rec else DEFAULT.copy()

def theme_hash(folder):
    clean(folder,stat.S_ISDIR)
    check({p.name for p in folder.iterdir()}=={'cursors','index.theme'},'unrecognized theme files')
    index=folder/'index.theme'
    clean(index)
    check(index.stat().st_size<1024,'unrecognized theme metadata')
    digest=hashlib.sha256(index.read_bytes())
    cursors=folder/'cursors'
    clean(cursors,stat.S_ISDIR)
    check({p.name for p in cursors.iterdir()}==set(NAMES)|set(ALIASES),'theme contents have changed')
    for name in sorted(NAMES):
        path=cursors/name
        clean(path)
        check(path.stat().st_size<2**21,'cursor file too large')
        digest.update(name.encode()+b'\0'+hashlib.sha256(path.read_bytes()).digest())
    for name,target in ALIASES.items():
        path=cursors/name
        check(path.is_symlink() and path.lstat().st_uid==1000 and os.readlink(path)==target,'changed alias '+name)
    return digest.hexdigest()

def make_theme(folder,theme,spec):
    folder.mkdir(mode=0o700)
    icons=folder/'cursors'
    icons.mkdir(mode=0o700)
    (folder/'index.theme').write_text(f'[Icon Theme]\nName={theme}\nInherits=Adwaita\n','ascii')
    for name in NAMES:(icons/name).write_bytes(xcursor(spec,name))
    for alias,name in ALIASES.items():(icons/alias).symlink_to(name)
    return theme_hash(folder)

def env_text(theme,size):
    check(theme in (*SLOTS,'Adwaita','default') and size in SIZES,'invalid native theme')
    return f'XCURSOR_THEME={theme}\nXCURSOR_SIZE={size}\n'.encode()

def require_session():
    check(os.getuid()==os.geteuid()==1000,'desktop access required')
    qa=(HERE==HOME.parent and HERE.parent==Path('/tmp') and
        re.fullmatch(r's800-qa\.[A-Za-z0-9]{8}',HERE.name) and HOME.name=='m6-ui-preview' and
        os.environ.get('WLR_BACKENDS')=='headless' and RUN==HOME/'run')
    live=(HERE==Path('/opt/s800-desktop-v11') and HOME==Path('/home/m6') and
          RUN==Path('/run/user/1000') and not os.environ.get('WLR_BACKENDS')=='headless')
    check(qa or live,'unrecognized desktop')
    check(os.environ.get('WAYLAND_DISPLAY')=='wayland-0' and (RUN/'wayland-0').is_socket(),'no display')
    addr=(RUN/('bus-address' if qa else 'session-bus')).read_text().strip()
    check(addr and os.environ.get('DBUS_SESSION_BUS_ADDRESS')==addr,'different desktop bus')
    pid=os.environ.get('LABWC_PID','')
    check(re.fullmatch('[1-9][0-9]*',pid),'missing compositor')
    proc=Path('/proc')/pid
    check(proc.stat().st_uid==1000 and (proc/'comm').read_text().strip()=='labwc' and
          ('XDG_RUNTIME_DIR='+str(RUN)).encode() in (proc/'environ').read_bytes().split(b'\0'),'wrong compositor')
    info=subprocess.check_output(['/usr/bin/wlr-randr'],timeout=3)
    check(info.startswith(b'HEADLESS-1 ' if qa else b'HDMI-A-1 '),'unexpected display output')

def settings():
    from gi.repository import Gio
    g=Gio.Settings.new(SCHEMA)
    check(all(g.is_writable(k) for k in KEYS),'pointer preferences are locked')
    return g

def values(g):
    return [g.get_string(KEYS[0]),g.get_int(KEYS[1])]

def overrides(g):
    items=[g.get_user_value(key) for key in KEYS]
    return [v.unpack() if v is not None else None for v in items]

def update_gsettings(g,items):
    from gi.repository import Gio
    g.delay()
    try:
        for key,write,val in zip(KEYS,(g.set_string,g.set_int),items):
            if val is None:g.reset(key)
            else:check(write(key,val),'cannot save '+key)
        g.apply()
        Gio.Settings.sync()
        check(overrides(g)==items,'cursor preference did not persist')
    except Exception:
        g.revert()
        raise

def reconfigure():
    subprocess.run(['/usr/bin/labwc','--reconfigure'],check=True,timeout=3)

def inspect(g,rec):
    clean(ENV)
    for path in (ICONS,DATA,ENV.parent):clean(path,stat.S_ISDIR)
    for name in SLOTS:
        path=ICONS/name
        clean(path,stat.S_ISDIR)
        if rec and name in rec['slots']:
            check(path.is_dir() and theme_hash(path)==rec['slots'][name],'changed theme '+name)
        else:check(not path.exists(),'unmanaged theme '+name)
    if rec:
        wanted=[rec['theme'],rec['spec']['size']]
        check(ENV.is_file() and ENV.read_bytes()==env_text(*wanted),'unexpected pointer environment')
        check(values(g)==wanted,'system pointer setting has changed')
    else:
        check(not ENV.exists(),'unmanaged cursor preference')
        check(values(g)==['Adwaita',24],'personal pointer preference already set')

def activate(g,rec,spec,cancelled=None):
    """Swap an inactive slot, then switch both compositor and application settings.
    Roll back errors before releasing the lock. Keep at most two complete themes.
    """
    if rec and spec==rec['spec']:
        return rec
    if not rec and spec is None:return None
    for path in (ICONS,DATA,ENV.parent):secure_dir(path)
    old_env=ENV.read_bytes() if rec else None
    old_values=overrides(g)
    old_json=RECORD.read_bytes() if rec else None
    original=rec['original'] if rec else old_values
    slots=rec['slots'].copy() if rec else {}
    swapped=[]
    with tempfile.TemporaryDirectory(prefix='.s800-pointer-',dir=ICONS) as tmp:
        stage=Path(tmp)
        if spec is None:
            theme,size='default',24
            desired=original
            new=None
        else:
            theme='Adwaita'
            if spec['style']!='classic':
                theme=SLOTS[1] if rec and rec['theme']==SLOTS[0] else SLOTS[0]
                slots[theme]=make_theme(stage/'next',theme,spec)
            size=spec['size']
            desired=[theme,size]
            new=dict(version=1,spec=spec,theme=theme,slots=slots,original=original)
        if cancelled and cancelled():return rec
        try:
            for key in (list(slots) if new is None else [theme] if theme in SLOTS else []):
                dest=ICONS/key
                prev=stage/key
                if dest.exists():os.replace(dest,prev)
                swapped.append((dest,prev))
                if new is not None:os.replace(stage/'next',dest)
            save(ENV,env_text(theme,size))
            update_gsettings(g,desired)
            reconfigure()
            if new is None:
                # The compositor keeps overrides in memory when an env file disappears.
                # Reload defaults first. Remove only this package's file afterwards.
                time.sleep(.25)
                save(ENV,None)
            save(RECORD,(json.dumps(new,sort_keys=True)+'\n').encode() if new else None)
            inspect(g,readrec())
            return new
        except Exception:
            for dest,prev in reversed(swapped):
                if dest.exists():os.replace(dest,stage/('discard-'+dest.name))
                if prev.exists():os.replace(prev,dest)
            save(RECORD,old_json)
            save(ENV,old_env or env_text('default',24))
            try:
                update_gsettings(g,old_values)
            finally:
                reconfigure()
                if not old_env:
                    time.sleep(.25)
                    save(ENV,None)
            raise

def execute(args,cancelled=None):
    import fcntl
    require_session()
    lock=RUN/'s800-pointer.lock'
    clean(lock)
    fd=os.open(lock,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        g=settings()
        rec=readrec()
        inspect(g,rec)
        if args==['apply']:
            rec=activate(g,rec,rec['spec'] if rec else DEFAULT)
        elif args==['verify']:check(rec,'pointer preference not installed')
        elif args==['original']:check(rec is None,'managed pointer still installed')
        elif args==['rollback']:rec=activate(g,rec,None)
        elif len(args)==4 and args[0]=='set':
            rec=activate(g,rec,choice(args[1],int(args[2]),args[3]),cancelled)
        elif args!=['plan']:raise ValueError('invalid pointer operation')
        return dict(spec=rec['spec'] if rec else None,theme=values(g)[0],size=values(g)[1])
    finally:os.close(fd)

if __name__=='__main__':
    os.umask(0o077)
    try:print(json.dumps(execute(sys.argv[1:])))
    except Exception as ex:
        print('S800 pointer:',str(ex),file=sys.stderr)
        sys.exit(1)
