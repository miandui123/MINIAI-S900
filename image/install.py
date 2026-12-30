"""Only install repository-verified code into an offline disposable SD copy."""
import argparse, hashlib, json, os, stat
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
ap=argparse.ArgumentParser()
ap.add_argument('layer',type=Path)
ap.add_argument('--verify',action='store_true')
ap.add_argument('--development',action='store_true')
args=ap.parse_args()
host=Path(os.environ['H'])
desktop=Path(os.environ['R'])
if not (host.is_mount() and (host/'opt').is_mount() and host==host.resolve()
        and desktop==host/'opt/m6-desktop/system' and host!=Path('/')
        and (host/'opt/.miniai-medium').read_text().strip()=='SD'
        and not list((host/'etc/miniai-device').iterdir())
        and (host/'etc/shadow').read_bytes().startswith(b'root:!:')):
    raise RuntimeError('Refusing to operate outside the offline factory image')
import sys
sys.path.insert(0,str(repo/'tools'))
import r2
r2.install(args.layer,host,args.verify)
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
if args.development:
    # Only this isolated image gets the development manifest. Never edit the seed,
    # a live system or the repository's release channel.
    work=repo.parent
    if repo.name!='devsrc' or args.layer.resolve()!=work/'layers/tf':
        raise RuntimeError('Expected disposable development directory')
    info=json.loads((work/'out/DEV-info.json').read_bytes())
    prod=(repo/'update/verify.pub').read_text().strip()
    app=desktop/'opt/s800-desktop-v11'
    if (prod==info['public'] or info['version']!='1.1.9001' or
            hashlib.sha256((app/'manifest.json').read_bytes()).hexdigest()!=info['manifest']):
        raise RuntimeError('Development manifest mismatch')
    for item in ['update_apply.py','payload/shell.py']:
        if "S8_KEY='"+info['public']+"'" not in (app/item).read_text():
            raise RuntimeError('Development identity mismatch')
    def load_record(path):
        if (path.resolve()!=path or path.stat().st_uid!=0 or not path.is_file()
                or path.stat().st_nlink!=1 or path.stat().st_mode&0o022):
            raise RuntimeError('Invalid factory metadata')
        return json.loads(path.read_bytes())
    def record(path,value):
        if not args.verify:
            mode=stat.S_IMODE(path.stat().st_mode)
            tmp=path.with_name(path.name+'.development')
            with tmp.open('xb') as f:
                f.write(json.dumps(value,sort_keys=True,separators=(',',':')).encode()+b'\n')
                os.fchmod(f.fileno(),mode)
            os.replace(tmp,path)
        if load_record(path)!=value:
            raise RuntimeError('Inconsistent desktop state')
    dbfile=desktop/'opt/m6-accel/before/files.json'
    db=load_record(dbfile)
    for item in ['/opt/m6-shell/shell.py','/opt/workbuddy/start']:
        f=desktop/item[1:]
        entry=db[item]
        if 'intermediate' in entry:
            raise RuntimeError('Unfinished factory update')
        entry['new']=dict(sha=hashlib.sha256(f.read_bytes()).hexdigest(),mode=stat.S_IMODE(f.stat().st_mode))
    record(dbfile,db)
    status=desktop/'opt/s800-upgrade-state.json'
    if not args.verify and load_record(status)!=dict(state='installed',version='1.1.84',time=0):
        raise RuntimeError('Expected clean 1.1.84 seed')
    record(status,dict(state='installed',version=info['version'],time=0))
    print('DEV image verified',info['manifest'])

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
