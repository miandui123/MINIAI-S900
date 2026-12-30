#!/usr/bin/python3
"""Apply or undo the S800 desktop user's presentation preferences, never as root."""
import os, stat, json, sys, fcntl, tempfile, hashlib, subprocess as sp
from pathlib import Path
from urllib.parse import unquote
from base64 import b64encode,b64decode

HOME=Path.home()
BASE=Path(__file__).resolve().parent
RUN=Path(os.environ['XDG_RUNTIME_DIR'])
QA=HOME==BASE/'m6-ui-preview' and BASE.parent==Path('/tmp') and BASE.name.startswith('s800-qa.')
DATA=HOME/'.local/share/s800-ui-v1'
RECORD=DATA/'previous.json'
USAGE='profile.py plan|apply|verify|rollback'
STOCK_FIREFOX='51ab35d7713e93e4f6997ab3b452dff91e25692859b981f086718bcced2b2c9d'
STOCK_PC='0c1b96f425f7ea56225efaf79c76c54baef1be2dc2305a4e2924dd7f1079debe'
STOCK_THEME='b263e2c2c9e1d8e19a77442cdaf7da8a100b89dddc448580cfd00ce5c0659047'
PC='桌面/此电脑.desktop'
FF='桌面/Firefox 浏览器.desktop'
APP='.local/share/applications/m6-computer.desktop'
THEME='.config/gtk-3.0/gtk.css'
PLACES='.config/gtk-3.0/bookmarks'
NAMES=(APP,FF,PC,THEME,PLACES)
TOOLS='back:1,forward:1,open-parent:1,reload:1,location-bar:1,search:1,new-tab:1,view-switcher:1,menu:1,open-home:0,new-window:0,toggle-split-view:0,undo:0,redo:0,zoom-out:0,zoom-in:0,zoom-reset:0,view-as-icons:0,view-as-detailed-list:0,view-as-compact-list:0'
PREFS={
    'last-location-bar':('string','ThunarLocationButtons'),
    'last-menubar-visible':('bool','false'),
    'misc-always-show-tabs':('bool','true'),
    'misc-window-title-style':('string','THUNAR_WINDOW_TITLE_STYLE_FOLDER_NAME_WITHOUT_THUNAR_SUFFIX'),
    'last-toolbar-items':('string',TOOLS),
    'last-window-width':('int','1000'),
    'last-window-height':('int','640'),
    'last-separator-position':('int','192'),
}
XF=['xfconf-query','-c','thunar']
def run(*args):
    return sp.check_output(args,timeout=8).decode('utf8').strip()

def guard():
    if os.getuid()!=1000 or os.geteuid()!=1000 or HOME.resolve()!=HOME:raise RuntimeError('desktop user required')
    if QA:
        if RUN!=HOME/'run' or os.environ.get('WLR_BACKENDS')!='headless':raise RuntimeError('bad QA session')
        output='HEADLESS-1'
    else:
        if HOME!=Path('/home/m6') or RUN!=Path('/run/user/1000') or BASE!=Path('/opt/m6-shell/s800'):
            raise RuntimeError('unexpected home or installation path')
        output='HDMI-A-1'
    bus='bus-address' if QA else 'session-bus'
    if (RUN/bus).read_text().strip()!=os.environ['DBUS_SESSION_BUS_ADDRESS']:raise RuntimeError('session bus')
    if not run('wlr-randr').startswith(output+' '):raise RuntimeError('wrong display')
    if (HOME/'桌面').resolve()!=HOME/'桌面' or not (HOME/'桌面').is_dir():raise RuntimeError('desktop directory')
    if DATA.resolve()!=DATA:raise RuntimeError('unsafe backup path')
    if DATA.exists() and (DATA.stat().st_uid!=1000 or DATA.stat().st_mode&0o077):raise RuntimeError('unsafe backup mode')

def sha(data):return hashlib.sha256(data).hexdigest() if data is not None else None
def get(p):
    if p.resolve()!=p or p.is_symlink() or not p.is_relative_to(HOME):raise RuntimeError('unsafe destination '+str(p))
    if not p.exists():return None,None
    info=p.stat()
    if info.st_uid!=1000 or not stat.S_ISREG(info.st_mode) or info.st_size>1024*1024 or info.st_nlink!=1:
        raise RuntimeError('unexpected user file '+str(p))
    return p.read_bytes(),stat.S_IMODE(info.st_mode)
def save(p,data,mode=0o600):
    get(p)
    if data is None:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False,prefix='.s800-') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    tmp=Path(f.name)
    tmp.chmod(mode)
    tmp.replace(p)
    if get(p)!=(data,mode):raise RuntimeError('write failed: '+str(p))

def replacement(name,before,mode):
    if name in (FF,PC):
        if sha(before)!=(STOCK_FIREFOX if name==FF else STOCK_PC) or mode!=0o755:return None
        if name==FF:return before.replace('Name=浏览器\n'.encode(),b'Name=Firefox\n'),mode
        return (BASE/'m6-computer.desktop').read_bytes(),mode
    if name in (APP,):
        if before is not None:return None
        return (BASE/'m6-computer.desktop').read_bytes(),0o644
    if name==THEME:
        if sha(before)!=STOCK_THEME and not QA:return None
        marker=b'@import url("file:///opt/m6-shell/desktop.css");'
        new=(before or b'').replace(marker,marker+b'\n@import url("'+(BASE/'files.css').as_uri().encode()+b'");',1)
        if new==before or (BASE/'files.css').as_uri().encode() in (before or b''):return None
        return new,mode or 0o644
    if name==PLACES:
        original=before or b''
        known={unquote(line.split(' ',1)[0]).rstrip('/') for line in original.decode().splitlines()}
        extra=[]
        for label in ('下载','文档','图片','音乐','视频'):
            p=HOME/label
            if p.is_dir() and not p.is_symlink() and unquote(p.as_uri()) not in known:
                extra.append(p.as_uri()+' '+label+'\n')
        if not extra:return None
        return original+(b'\n' if original and not original.endswith(b'\n') else b'')+''.join(extra).encode(),mode or 0o600
    raise ValueError(name)

def config():
    props=run(*XF,'-l').splitlines()
    return {key:run(*XF,'-p','/'+key) for key in PREFS if '/'+key in props}
def prepare():
    files={}
    for name in NAMES:
        before,mode=get(HOME/name)
        new=replacement(name,before,mode)
        if new is not None and (before,mode)!=new:
            files[name]=dict(old=b64encode(before).decode() if before is not None else None,
                             mode=mode,after=sha(new[0]),newmode=new[1])
    current=config()
    return dict(version=1,files=files,properties=[k for k in PREFS if k not in current])

def values(name,rec):
    if name not in NAMES:raise ValueError(name)
    old=b64decode(rec['old'],validate=True) if rec['old'] is not None else None
    origin=(old,rec['mode'])
    new=replacement(name,*origin)
    if not new or (sha(new[0]),new[1])!=(rec['after'],rec['newmode']):
        raise RuntimeError('unrecognized snapshot or payload: '+name)
    return origin,new
def mark_trusted(name,data,mode,check=False):
    if name not in (FF,PC) or data is None:return
    p=HOME/name
    if get(p)!=(data,mode):raise RuntimeError('unexpected shortcut')
    if not check:
        run('desktop-file-validate',str(p))
        run('gio','set',str(p),'metadata::xfce-exe-checksum',sha(data))
    if sha(data) not in run('gio','info','-a','metadata::xfce-exe-checksum',str(p)):
        raise RuntimeError('launcher trust check failed: '+name)
def reconcile(rec,op):
    undo=op=='rollback'
    verify=op=='verify'
    conflicts=[]
    current=config()
    entries=list(rec['files'].items())
    if undo:entries.reverse()
    for name,row in entries:
        old,new=values(name,row)
        target=old if undo else new
        other=new if undo else old
        p=HOME/name
        now=get(p)
        if now!=target:
            if now!=other or verify:
                conflicts.append(name)
                continue
            save(p,*target)
        mark_trusted(name,*target,check=verify)
    for key in rec['properties']:
        kind,expected=PREFS[key]
        target=None if undo else expected
        other=expected if undo else None
        if current.get(key)!=target:
            if current.get(key)!=other or verify:
                conflicts.append(key)
                continue
            args=['-r'] if undo else ['-n','-t',kind,'-s',expected]
            run(*XF,'-p','/'+key,*args)
    if conflicts:raise RuntimeError('preserved edits: '+', '.join(conflicts))
    if not verify and not undo:reconcile(rec,'verify')

def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ('plan','apply','verify','rollback'):raise SystemExit(USAGE)
    op=sys.argv[1]
    os.umask(0o077)
    guard()
    lock=os.open(RUN/'s800-setup.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    raw,_=get(RECORD)
    if raw is None and op in ('verify','rollback'):raise RuntimeError('no profile change recorded')
    rec=json.loads(raw) if raw is not None else prepare()
    if rec.get('version')!=1:raise ValueError('version')
    print(op,'shortcuts/settings files',len(rec['files']),'new Thunar keys',len(rec['properties']))
    if op=='plan':
        print(' | '.join(rec['files']))
        return
    if raw is None:
        save(RECORD,json.dumps(rec,ensure_ascii=False,indent=2).encode())
    try:reconcile(rec,op)
    except BaseException:
        if op=='apply' and raw is None:
            reconcile(rec,'rollback')
            RECORD.unlink()
        raise
    if op=='rollback':RECORD.unlink()
    print('OK')
if __name__=='__main__':main()
