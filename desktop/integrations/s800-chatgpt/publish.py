#!/usr/bin/python3
"""Register the GUI with the current desktop owner. Never replace unrelated launchers."""
import hashlib,os,re,stat,subprocess,sys,tempfile
from pathlib import Path
import gi
gi.require_version('GioUnix','2.0')
from gi.repository import Gio,GioUnix,GLib

base=Path(__file__).resolve().parent
home=Path.home()
run=Path(os.environ['XDG_RUNTIME_DIR'])
applications=home/'.local/share/applications'
entry=applications/'chatgpt.desktop'
icon=home/'桌面/Codex.desktop'
scheme='x-scheme-handler/codex'
def check(ok,why):
    if not ok:raise RuntimeError(str(why))
def handler(key):
    app=Gio.AppInfo.get_default_for_uri_scheme(key)
    return app.get_id() if app else None
def browser():return tuple(handler(k) for k in ('http','https'))
def same(path,buf):
    return path.is_file() and not path.is_symlink() and path.stat().st_uid==1000 and path.read_bytes()==buf
def make(path,buf,mode):
    if same(path,buf):return False
    check(not path.exists() and not path.is_symlink(),'already exists: '+str(path))
    with tempfile.NamedTemporaryFile(dir=path.parent) as fp:
        fp.write(buf)
        fp.flush()
        os.fchmod(fp.fileno(),mode)
        os.fsync(fp.fileno())
        os.link(fp.name,path)
    return True
def trust_icon(buf,apply):
    check(same(icon,buf) and os.access(icon,os.X_OK),'desktop icon mismatch')
    wanted={'metadata::xfce-exe-checksum':hashlib.sha256(buf).hexdigest(),
            'metadata::trusted':'true'}
    target=Gio.File.new_for_path(str(icon))
    for key,val in wanted.items():
        if apply:
            check(same(icon,buf),'icon changed during registration')
            subprocess.run(['/usr/bin/gio','set',str(icon),key,val],check=True)
        info=target.query_info(key,Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,None)
        check(info.get_attribute_string(key)==val,'desktop metadata: '+key)
    check(same(icon,buf),'icon changed during registration')

def main(mode):
    check(os.getuid()==os.geteuid()==1000 and base.stat().st_uid==0,'must run as desktop owner')
    qa=(base.parent==Path('/opt') and re.fullmatch(r'\.s800-chatgpt\.[A-Za-z0-9]{8}',base.name)
        and home.parent.parent==Path('/tmp') and home.parent.name.startswith('s800-qa.')
        and home.name=='m6-ui-preview' and run==home/'run' and os.environ.get('WLR_BACKENDS')=='headless')
    live=(base==Path('/opt/s800-chatgpt') and home==Path('/home/m6') and run==Path('/run/user/1000'))
    check(mode in ('verify','install') and (qa or live),'unrecognized environment')
    check(os.environ['DBUS_SESSION_BUS_ADDRESS']==(run/('bus-address' if qa else 'session-bus')).read_text().strip(),'wrong session')
    check(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)==str(icon.parent),'desktop directory changed')
    check(Path(GLib.get_user_data_dir())==applications.parent,'unexpected application directory')
    for d in (applications,icon.parent):
        check(d.resolve()==d and d.is_dir() and d.stat().st_uid==1000,'unexpected directory')
    source=(base/'chatgpt.desktop.in').read_text().replace('@BASE@',str(base)).encode()
    pic=base/'runtime/usr/share/pixmaps/chatgpt.png'
    check(hashlib.sha256(pic.read_bytes()).hexdigest()=='cfe031774dd6aabdceca35338f329bc4844592767d043b7b4a56d8fb097dffd0','ChatGPT icon')
    check(os.access(base/'launch.py',os.X_OK),'launcher is not executable')
    check((base/'release.json').is_file() and (base/'runtime/usr/lib/chatgpt/ChatGPT').is_file(),'missing desktop app')
    prior=browser()
    if mode=='install':
        for f in (entry,icon):
            check(same(f,source) or (not f.exists() and not f.is_symlink()),'refusing to replace '+str(f))
        prev=handler('codex')
        check(prev in (None,entry.name),'a different app is registered for Codex')
        if prev:
            check(same(entry,source),'another copy of ChatGPT is registered')
        made=[]
        try:
            for target,perm in ((entry,0o644),(icon,0o755)):
                if make(target,source,perm):made.append(target)
                subprocess.run(['/usr/bin/desktop-file-validate',target],check=True)
            trust_icon(source,True)
            subprocess.run(['/usr/bin/update-desktop-database',applications],check=True)
            app=GioUnix.DesktopAppInfo.new_from_filename(str(entry))
            check(app and app.should_show() and not app.get_boolean('Terminal'),'unexpected desktop entry')
            if handler('codex') is None:
                check(app.set_as_default_for_type(scheme),'could not register Codex link')
        except BaseException:
            for f in made:
                if same(f,source):f.unlink()
            subprocess.run(['/usr/bin/update-desktop-database',applications])
            raise
    check(same(icon,source) and os.access(icon,os.X_OK) and same(entry,source),'launcher mismatch')
    trust_icon(source,False)
    app=GioUnix.DesktopAppInfo.new(entry.name)
    check(app and app.get_filename()==str(entry) and app.get_name()=='Codex' and app.should_show(),'menu lookup')
    check(handler('codex')==entry.name,'Codex link registration failed')
    check(browser()==prior,'browser handler changed')
    print('Desktop, menu and codex:// ready. Browser associations preserved:',prior)
if __name__=='__main__':main(sys.argv[1])
