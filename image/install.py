"""Only install repository-verified code into an offline disposable SD copy."""
import argparse, hashlib, json, os, stat
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
ap=argparse.ArgumentParser()
ap.add_argument('layer',type=Path)
ap.add_argument('--verify',action='store_true')
args=ap.parse_args()
host=Path(os.environ['H'])
desktop=Path(os.environ['R'])
if not (host.is_mount() and (host/'opt').is_mount() and host==host.resolve()
        and desktop==host/'opt/m6-desktop/system' and host!=Path('/')
        and (host/'opt/.miniai-medium').read_text().strip()=='SD'
        and not list((host/'etc/miniai-device').iterdir())
        and (host/'etc/shadow').read_bytes().startswith(b'root:!:')):
    raise RuntimeError('Refusing to operate outside the offline factory image')
plans=json.loads((repo/'config/overlay.json').read_bytes())
todo={**plans['shared'],**plans['tf']}
for name,entry in todo.items():
    prefix,path=name.split('/',1)
    dest={'system':desktop,'host':host}[prefix]/path
    src=args.layer/name
    if not (dest.is_relative_to(host) and dest.resolve()==dest and dest.is_file() and
            dest.stat().st_nlink==1 and dest.stat().st_uid==0 and '..' not in Path(name).parts):
        raise RuntimeError('Target is not a factory file: '+name)
    data=src.read_bytes()
    if hashlib.sha256(data).hexdigest()!=entry['sha256']:
        raise RuntimeError('Layer changed: '+name)
    if not args.verify:
        tmp=dest.with_name(dest.name+'.new-source')
        with tmp.open('xb') as out:
            out.write(data)
            os.fchmod(out.fileno(),entry['mode'])
        os.replace(tmp,dest)
    if dest.read_bytes()!=data or stat.S_IMODE(dest.stat().st_mode)!=entry['mode']:
        raise RuntimeError('Verification failed: '+name)
home=desktop/'home/m6'
factory=host/'opt/s800-factory63'
if json.loads((factory/'account').read_bytes())!={'first':True,'name':'本地账户'}:
    raise RuntimeError('Unexpected user profile')
for p in ['etc/config/wireless','etc/config/network','etc/uhttpd.key','root/.ssh','etc/urandom.seed','etc/machine-id']:
    if os.path.lexists(host/p):
        raise RuntimeError('Unexpected device data')
lp=desktop/'opt/s800-life'
policy=json.loads((lp/'shortcuts.json').read_bytes())
links=list((home/'桌面').glob('*.desktop'))
if len(links)!=20:
    raise RuntimeError('Unexpected number of launchers')
for f in links:
    if f.resolve()!=f or f.stat().st_uid!=1000 or stat.S_IMODE(f.stat().st_mode)!=0o755 or \
       hashlib.sha256(f.read_bytes()).hexdigest()!=policy[str(f.relative_to(home))]:
        raise RuntimeError('Launcher failed integrity validation')
print('Verified',len(todo),'source files and',len(links),'launchers')
