#!/usr/bin/python3
"""Back up and install only the M6 desktop configuration. Run as the desktop user."""
import os,sys,shutil,json,re,hashlib,tempfile,subprocess as sp,stat
from pathlib import Path
os.umask(0o077)
home=Path.home()
ui=Path('/opt/m6-shell')
preview=home.name=='m6-ui-preview'
if os.getuid()!=1000 or home not in (Path('/home/m6'),Path('/home/m6/.cache/m6-ui-preview')):raise SystemExit(10)
assert (Path(os.environ['XDG_RUNTIME_DIR'])/os.environ['WAYLAND_DISPLAY']).is_socket()
conf=home/'.config'
desk=home/'桌面'
assert desk.is_dir() and not desk.is_symlink()
data=home/'.local/share'
backup=data/'m6-shell-backup-v1'
manifest=backup/'saved.json'
backup.mkdir(mode=0o700,parents=True,exist_ok=True)
assert not backup.is_symlink() and backup.resolve().is_relative_to(home)
saved=json.loads(manifest.read_text()) if manifest.exists() else {'files':{},'properties':{}}
def sha(data):return hashlib.sha256(data).hexdigest()
def atom(f,buf,mode=0o600):
    f.parent.mkdir(exist_ok=True,parents=True)
    assert f.parent.resolve().is_relative_to(home)
    with tempfile.NamedTemporaryFile(dir=f.parent,prefix='.m6-',delete=False) as t:t.write(buf)
    os.chmod(t.name,mode)
    os.replace(t.name,f)
def record():
    atom(manifest,json.dumps(saved,ensure_ascii=False,indent=2).encode())
def install(file,buf,mode=0o644,optional=False,link=False,variable=False):
    rel=str(file.relative_to(home))
    if not file.parent.resolve().is_relative_to(home):raise ValueError('unexpected location')
    if file.is_symlink() or link and file.exists():
        if link and file.is_symlink() and os.readlink(file)==str(buf):return
        raise ValueError('existing symlink or theme: '+rel)
    if rel not in saved['files']:
        if file.exists() and optional and file.read_bytes()!=buf:
            print('preserved existing',file.name);return
        orig=None
        if file.exists():
            assert file.is_file()
            orig=stat.S_IMODE(file.stat().st_mode)
            atom(backup/'prior'/rel,file.read_bytes())
        saved['files'][rel]={'old':orig}
    s=saved['files'][rel]
    s.update(kind='link' if link else 'file',digest=str(buf) if link else sha(buf),variable=variable)
    record()
    if link:file.parent.mkdir(exist_ok=True,parents=True);file.symlink_to(buf)
    else:atom(file,buf,mode)
def readprop(k):
    p=sp.run(['xfconf-query','-c','xfce4-desktop','-p',k],capture_output=True,text=True)
    return p.stdout.strip() if p.returncode==0 else None
def writeprop(k,typ,val):
    args=['xfconf-query','-c','xfce4-desktop','-p',k]
    sp.run(args+(['-r'] if val is None else ['-n','-t',typ,'-s',val]),check=True)
def install_prop(k,typ,val):
    if k not in saved['properties']:
        saved['properties'][k]={'type':typ,'old':readprop(k),'applied':val}
        record()
    writeprop(k,typ,val)
def wmconfig():
    for name in ('menu.xml','rc.xml'):
        install(conf/'labwc'/name,(ui/name).read_bytes())
def stage():
    for f in (ui/'thumbnail/share/dbus-1/services').glob('*.service'):
        install(data/'dbus-1/services'/f.name,f.read_bytes(),optional=True)
    install(data/'themes/M6-Light',ui/'M6-Light',link=True)
    for name in ('m6-settings.desktop','local.m6.Desktop.desktop'):
        content=(ui/'m6-settings.desktop').read_bytes()
        if name.startswith('local.'):content+=b'NoDisplay=true\n'
        install(data/'applications'/name,content,optional=True)
    wmconfig()
    install(conf/'labwc/autostart',(ui/'autostart').read_bytes(),0o755)
    theme=conf/'gtk-3.0/gtk.css'
    includes='@import url("file:///opt/m6-shell/desktop.css");\n'
    original=theme.read_text() if theme.is_file() else ''
    if includes not in original:install(theme,(includes+original).encode())
    for f in (ui/'m6-settings.desktop',ui/'m6-computer.desktop'):sp.run(['desktop-file-validate',str(f)],check=True)
    sp.run(['gdbus','call','--session','--dest','org.freedesktop.DBus','--object-path','/org/freedesktop/DBus','--method','org.freedesktop.DBus.ReloadConfig'],check=True,stdout=sp.DEVNULL)
approved={
 '文件管理.desktop':"6377bdf827a5a3f54c530891e264dee48ea0f00accbb461ad208e4e5e40fcf6d",
 '路由管理.desktop':"631f735f1201a0e0531c954e57198bd9593b720239262af357fe6bb55ae3ec74",
 '记事本.desktop':"2f59c0070ae58d917ebf7b1aa3097f6aec894fc5d159354b16f37e9d7ccfa998",
 'Firefox 浏览器.desktop':"51ab35d7713e93e4f6997ab3b452dff91e25692859b981f086718bcced2b2c9d"}
def trust(f,expected):
    if f.is_symlink() or not f.is_file() or sha(f.read_bytes())!=expected:return
    sp.run(['gio','set',str(f),'metadata::xfce-exe-checksum',expected],check=True)
def icons():
    for name,symbol in [('文件管理','files'),('路由管理','router'),('记事本','notes')]:
        f=desk/(name+'.desktop')
        if f.is_file() and not f.is_symlink() and sha(f.read_bytes())==approved[f.name]:
            content=re.sub(r'^Icon=[^\n]*','Icon='+str(ui/'icons'/(symbol+'.svg')),f.read_text(),count=1,flags=re.M)
            install(f,content.encode(),stat.S_IMODE(f.stat().st_mode))
            trust(f,sha(content.encode()))
    f=desk/'Firefox 浏览器.desktop'
    trust(f,approved[f.name])
    for name,src in [('此电脑','m6-computer.desktop'),('设置','m6-settings.desktop')]:
        install(desk/(name+'.desktop'),(ui/src).read_bytes(),0o755,optional=True)
        trust(desk/(name+'.desktop'),sha((ui/src).read_bytes()))
    for monitor in (['HEADLESS-1'] if preview else ['HDMI-A-1','HEADLESS-1']):
        path='/backdrop/screen0/monitor'+monitor+'/workspace0/'
        install_prop(path+'image-style','int','5')
        install_prop(path+'last-image','string',str(ui/'backgrounds/bloom.jpg'))
    install_prop('/desktop-icons/file-icons/show-home','bool','false')
    install_prop('/desktop-icons/file-icons/show-trash','bool','true')
    config=conf/'xfce4/desktop/icons.screen0.yaml'
    if config.is_file():
        # Relocate only the stock launchers and the two virtual icons. Do not
        # overwrite another item's position or change a secondary layout.
        names=[str(desk/'此电脑.desktop'),'trash:///',str(desk/'文件管理.desktop'),str(desk/'Firefox 浏览器.desktop'),str(desk/'WorkBuddy.desktop'),str(desk/'记事本.desktop'),str(desk/'路由管理.desktop'),str(desk/'设置.desktop')]
        text=config.read_text()
        pat=r'^    (".*?"):\n      row: (\d+)\n      col: (\d+)\n'
        first,sep,more=text.partition('\n- level:')
        block,split,rest=more.partition('\n- level:')
        if '  icons:\n' in block and not split:
            block=block.rstrip('\n')+'\n'
            header,items=block.split('  icons:\n',1)
            matches=list(re.finditer(pat,items,flags=re.M))
            try:positions=[(json.loads(m[1]),int(m[2]),int(m[3])) for m in matches]
            except ValueError:return
            known=set(names+[str(home),'/'])
            occupied={(r,c) for f,r,c in positions if f not in known and (not f.startswith('/') or Path(f).exists())}
            if any((n,0) in occupied for n in range(len(names))):return
            remain=re.sub(pat,lambda m:'' if json.loads(m[1]) in names else m[0],items,flags=re.M)
            new=''.join('    '+json.dumps(name)+':\n      row: '+str(i)+'\n      col: 0\n' for i,name in enumerate(names))
            data=first+sep+header+'  icons:\n'+new+remain+split+rest
            install(config,data.encode(),0o600,variable=True)
def restore():
    if not manifest.exists():return
    for rel,s in saved['files'].items():
        f=home/rel
        assert f.parent.resolve().is_relative_to(home)
        if s['kind']=='link':
            if f.is_symlink() and os.readlink(f)==s['digest']:f.unlink()
            continue
        if f.is_symlink() or f.exists() and not f.is_file():continue
        if f.exists() and sha(f.read_bytes())!=s['digest']:
            if s.get('variable'):continue
            # Preserve any later edits before restoring the original session.
            if rel not in ('.config/labwc/autostart','.config/labwc/rc.xml'):continue
            atom(backup/'later'/rel,f.read_bytes())
        if s['old'] is None:
            if f.exists():f.unlink()
        elif f.exists() or rel.startswith('.config/'):
            atom(f,(backup/'prior'/rel).read_bytes(),s['old'])
            if f.parent==desk and f.name in approved:trust(f,approved[f.name])
    for key,val in saved['properties'].items():
        current=readprop(key)
        if current==val['applied'] or (key.endswith('/last-image') and (current or '').startswith(str(ui/'backgrounds/'))):
            writeprop(key,val['type'],val['old'])
    sp.run(['gdbus','call','--session','--dest','org.freedesktop.DBus','--object-path','/org/freedesktop/DBus','--method','org.freedesktop.DBus.ReloadConfig'],stdout=sp.DEVNULL)
if __name__=='__main__':
    {'stage':stage,'icons':icons,'restore':restore,'wmconfig':wmconfig}[sys.argv[1]]()
    print(sys.argv[1],len(saved['files']),'paths,',len(saved['properties']),'properties')
