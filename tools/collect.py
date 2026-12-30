"""Export approved application code only. Never walk an account, a package runtime or host state."""
import os,sys,tarfile,stat,hashlib,json,io,re
from pathlib import Path as P
H=P(os.environ.get('H','/'))
R=H/'opt/m6-desktop/system'
items={}
def take(p,root):
    if not p.exists() or p.is_symlink() or not p.is_file() or p.resolve()!=p or p.stat().st_uid!=0:return
    path=str(p.relative_to(root))
    if p.name in {'profile.json','inventory.json','installed','history','runtime-lock.json','store-origin.private','machine-id'} or p.suffix in ('.bak','.old','.original','.log','.pyc','.ori','.db','.lock'):return
    if p.stat().st_size>3500000:return
    b=p.read_bytes()
    if b'\0' in b:return
    try:b.decode('utf-8')
    except UnicodeError:return
    if not (p.suffix in ('.py','.sh','.pl','.xml','.json','.desktop','.in','.html','.sha256','.conf','.css','.lua','.service','.xcu','.js','.svg','.pub','.txt','.ini') or b.startswith(b'#!') or p.name in ('themerc','store-origin','pointer.atlas','s800-power.init','s800-power.start','autostart','app.pub','example.conf','miniai-user-key')):return
    items[('system/' if root==R else 'host/')+path]=(p,b)
for pattern in ['etc/init.d/miniai-*','etc/init.d/m6-*','etc/init.d/s800-*','etc/init.d/tsingpaws-m6','etc/hotplug.d/usb/11-miniai-storage','etc/triggerhappy/triggers.d/example.conf','usr/libexec/s800-*','usr/libexec/m6-desktop','usr/libexec/tsingpaws-m6','usr/libexec/miniai-*','usr/share/s800-startup/*','www/m6-temp.html','www/luci-static/resources/view/status/include/10_system.js','opt/m6-desktop/*.py','opt/m6-desktop/performance.sh','opt/m6-desktop/m6-graphics']:
    for p in H.glob(pattern):
        if p.name not in ('miniai-identity.py','miniai-unit','miniai-grow.py'):take(p,H)
for base in ('m6-shell','m6-shell/s800','m6-shell/M6-Light/openbox-3','m6-shell/bin','m6-accel/bin','miniai-store','miniai-store/rd96','s800-apps54','s800-catalog','s800-chatgpt','s800-life','s800-office','s800-workstation','s800-usb-av','sogou','workbuddy','miniai-fix82','tsingpaws-m6'):
    for p in (R/'opt'/base).glob('*'):take(p,R)
for pattern in ('usr/local/share/dbus-1/services/*','usr/local/bin/*','usr/local/libexec/*','usr/local/share/applications/*','etc/xdg/mimeapps.list','opt/s800-desktop-v11/**/*'):
    for p in R.glob(pattern):take(p,R)
with tarfile.open(mode='w|',fileobj=sys.stdout.buffer) as t:
    for k,(p,b) in sorted(items.items()):
        i=tarfile.TarInfo(k);i.size=len(b);i.mode=stat.S_IMODE(p.stat().st_mode)
        t.addfile(i,io.BytesIO(b))
