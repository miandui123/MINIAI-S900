#!/usr/bin/python3
"""Prepare Thunar's session-local icon search path using the installed S800 artwork."""
import os
import subprocess as sp
import sys
import tempfile
from pathlib import Path

CACHE='s800-files-v3a'
TW=Path('/opt/tsingwin-icons-1.1/icons/raster')
if (TW/'128/folder.png').is_file():CACHE='s800-files-tw11'
ICONS=Path('/opt/m6-shell/icons/raster')
NAMES=('go-up view-refresh document-edit system-search tab-new open-menu user-home '
       'drive-harddisk view-grid window-close pan-start go-home pan-end go-next go-previous '
       'folder folder-open go-down go-jump list-add user-trash drive-harddisk-usb '
       'window-minimize window-maximize view-more edit-clear go-first go-last pan-down media-eject').split()

def paths():
    home=Path.home()
    run=Path(os.environ['XDG_RUNTIME_DIR'])
    private=(home.name=='m6-ui-preview' and home.parent.parent==Path('/tmp')
             and home.parent.name.startswith('s800-qa.') and run==home/'run')
    if not private and (home!=Path('/home/m6') or run!=Path('/run/user/1000')):
        raise RuntimeError('Invalid session')
    if os.geteuid()!=1000 or run.stat().st_uid!=1000 or not (run/'wayland-0').is_socket():
        raise RuntimeError('Not the local unprivileged desktop')
    return home/'.cache'/CACHE

def ready(data):
    cache=data/'icons/Adwaita/icon-theme.cache'
    return (cache.is_file() and cache.stat().st_size>4096 and
            (data/'icons/Adwaita/index.theme').is_file() and (data/'complete').is_file())

def create(data):
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import Gtk,Gdk
    theme=Gtk.IconTheme.get_default()
    source=Path('/usr/share/icons/Adwaita')
    target=data/'icons/Adwaita'
    index=(source/'index.theme').read_text()
    if index.count('\nDirectories=')!=1:raise RuntimeError('Unexpected Adwaita theme')
    # Reuse the existing full-color icons, leaving the system theme untouched.
    for small in Path('/usr/local/share/icons/Adwaita/16x16').glob('*/*.png'):
        original=small.resolve()
        if original.parent!=ICONS/'16':continue
        for px,folder in [(16,'16x16'),(128,'scalable')]:
            asset=ICONS/str(px)/original.name
            if CACHE=='s800-files-tw11':
                variant=TW/str(px)/small.name
                if not variant.is_file():variant=TW/str(px)/original.name
                if variant.is_file():asset=variant
            if not asset.is_file():continue
            dest=target/folder/small.parent.name/small.name
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.symlink_to(asset)
    if not (target/'scalable/places/folder.png').is_file():raise RuntimeError('Missing S800 icons')
    # GTK's symbolic PNG mask encodes the context colors and alpha. Fixed
    # button sizes retain their native resolution and match the current theme.
    palette=[Gdk.RGBA(0.,0.,0.,1.),Gdk.RGBA(1.,0.,0.,1.),
             Gdk.RGBA(0.,1.,0.,1.),Gdk.RGBA(0.,0.,1.,1.)]
    for size in (16,24,32,48):
        if size!=16:
            section='s800-'+str(size)
            index=index.replace('\nDirectories=','\nDirectories='+section+',',1)
            index+=f'\n[{section}]\nSize={size}\nType=Fixed\nContext=Actions\n'
        for name in NAMES:
            key=name+'-symbolic'
            info=theme.lookup_icon(key,size,0)
            if not info or not info.get_filename():continue
            src=Path(info.get_filename())
            if not src.is_relative_to(source/'symbolic') or src.suffix!='.svg':continue
            folder=target/'symbolic'/src.parent.name if size==16 else target/section
            folder.mkdir(parents=True,exist_ok=True)
            icon,ok=info.load_symbolic(*palette)
            if ok and icon.get_width()==size and icon.get_height()==size:
                icon.savev(str(folder/(key+'.symbolic.png')),'png',[],[])
    (target/'index.theme').write_text(index)
    sp.run(['gtk-update-icon-cache','-q','-f','--include-image-data',str(target)],check=True,timeout=20)
    sp.run(['gtk-update-icon-cache','-v',str(target)],check=True,timeout=4)
    (data/'complete').touch()

def prepare(data):
    if ready(data):return
    data.parent.mkdir(mode=0o700,exist_ok=True)
    if data.exists() or data.is_symlink():raise RuntimeError('Preserving unrecognized cache')
    with tempfile.TemporaryDirectory(prefix='.s800-cache-',dir=data.parent) as tmp:
        staging=Path(tmp)/'new'
        create(staging)
        if not ready(data):staging.rename(data)

def main(mode):
    if mode not in ('prepare','prime','service'):raise SystemExit(2)
    data=paths()
    try:
        prepare(data)
    except Exception as exc:
        # The system icon theme and ordinary file manager work without a cache.
        print('Optional icon cache unavailable:',exc,file=sys.stderr)
    if mode in ('prime','service'):
        if ready(data):
            root=os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
            os.environ['XDG_DATA_DIRS']=str(data)+':'+root
        binary=Path(__file__).resolve().parent/'look/bin/thunar'
        if not binary.is_file() or not os.access(binary,os.X_OK):binary=Path('/usr/bin/thunar')
        os.execv(binary,['thunar','--daemon' if mode=='prime' else '--gapplication-service'])

if __name__=='__main__':
    main(sys.argv[1])
