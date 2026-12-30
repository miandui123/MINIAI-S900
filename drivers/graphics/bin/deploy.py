#!/usr/bin/python3
"""Transactional M6 desktop files. Never overwrite an intervening edit or touch a user profile."""
import os,sys,stat,json,hashlib,subprocess as sp,tarfile,fcntl,runpy,shutil
from pathlib import Path
A=Path('/opt/m6-accel')
UI=Path('/opt/m6-shell')
B=A/'before'
DB=B/'files.json'
APP=Path('/usr/local/share/applications')
IC=Path('/usr/local/share/icons')
SEED=['/usr/local/libexec/r5s-session','/usr/local/libexec/r5s-desktop-user']
def assert_safe(p):
    allowed=(UI/'icons',APP,IC/'Adwaita')
    if p not in (UI/'shell.py',Path('/usr/bin/firefox'),Path('/usr/local/bin/r5s-capture-screen'),Path('/opt/m6-accel/bin/m6-printscreen'),Path('/opt/workbuddy/start'),Path('/usr/share/applications/firefox.desktop')) and str(p) not in SEED and not any(p.is_relative_to(x) for x in allowed):
        raise ValueError(p)
    if '..' in p.parts or p.parent.resolve()!=p.parent:raise ValueError(p)
    for parent in p.parents:
        if parent.exists() and (parent.stat().st_uid!=0 or parent.stat().st_mode&0o022):raise ValueError(parent)
def regular(data,mode=0o644):
    return dict(sha=hashlib.sha256(data).hexdigest(),mode=mode)
def state(p):
    if p.is_symlink():return dict(link=os.readlink(p))
    if not p.exists():return None
    st=p.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0:raise ValueError(p)
    return regular(p.read_bytes(),stat.S_IMODE(st.st_mode))
def put(p,d,data=None):
    if d is None:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(exist_ok=True,parents=True,mode=0o755)
    tmp=p.with_name('.'+p.name+'.part-'+str(os.getpid()))
    if 'link' in d:tmp.symlink_to(d['link'])
    else:
        assert d==regular(data,d['mode'])
        with tmp.open('xb') as f:f.write(data)
        tmp.chmod(d['mode'])
    tmp.replace(p)
def save(db):
    buf=json.dumps(db,sort_keys=True,indent=1).encode()
    put(DB,regular(buf,0o600),buf)
    os.sync()
def refresh():
    if APP.is_dir():sp.run(['/usr/bin/update-desktop-database',str(APP)],check=True)
def backup(p,st):
    if not st or 'link' in st:return
    t=B/'blobs'/st['sha']
    if not t.exists():put(t,regular(p.read_bytes(),0o600),p.read_bytes())
    if state(t)['sha']!=st['sha']:raise RuntimeError('backup damaged: '+str(p))
def seed(db):
    for name in SEED:
        if name in db:continue
        p=Path(name);assert_safe(p)
        old=B/'seed'/p.relative_to('/')
        if not old.is_file():raise FileNotFoundError(old)
        orig=state(old);backup(old,orig)
        present=state(A/'bin'/p.name)
        if state(p) not in (present,orig):raise RuntimeError('changed: '+name)
        db[name]=dict(old=orig,new=present)
def art():
    plans={}
    with tarfile.open('/opt/m6-gpu-build/work/m6-art.tar.gz','r:gz') as t:
        for f in t:
            if not f.isfile():raise ValueError(f.name)
            p=UI/f.name;assert_safe(p)
            data=t.extractfile(f).read()
            if p==UI/'shell.py':compile(data,str(p),'exec')
            plans[p]=regular(data,0o755 if p.name=='shell.py' else 0o644),data
    if sum(1 for p in plans if p.suffix=='.png')<1200:raise ValueError('incomplete theme')
    module=runpy.run_path(str(A/'bin/m6theme.py'))
    for p,src in module['theme'](A/'stage/icons',IC):
        dest=UI/'icons'/src.relative_to(A/'stage/icons')
        if dest not in plans:raise ValueError(dest)
        plans[p]=dict(link=str(dest)),None
    for name in ('m6-player.desktop',):
        f=A/'release'/name
        sp.run(['/usr/bin/desktop-file-validate',str(f)],check=True)
        plans[APP/name]=regular(f.read_bytes()),f.read_bytes()
    return plans
def install(db,plans,dry):
    changes=[]
    for p,(d,data) in plans.items():
        assert_safe(p)
        now=state(p)
        row=db.get(str(p))
        if row and now not in (row['old'],row['new'],row.get('intermediate',row['new'])):
            raise RuntimeError('preserve modified file: '+str(p))
        if not row and now and (p.is_relative_to(IC) or p.is_relative_to(APP) or p.is_relative_to(UI/'icons/raster')):
            raise RuntimeError('preserve existing file: '+str(p))
        if now==d:continue
        if not row:
            row=db[str(p)]={'old':now}
            if not dry:backup(p,now)
        row.update(new=d,intermediate=now)
        changes.append((p,d,data))
    print('files to update:',len(changes),'tracked:',len(db))
    if dry:return
    save(db)
    for p,d,data in sorted(changes,key=lambda x:x[0]==UI/'shell.py'):
        if state(p)!=db[str(p)]['intermediate']:raise RuntimeError('changed: '+str(p))
        put(p,d,data)
        if state(p)!=d:raise RuntimeError('verification failed for '+str(p))
        db[str(p)].pop('intermediate',None)
    save(db);refresh()
def restore(db,dry):
    changes=[];skipped=0
    for s,row in db.items():
        p=Path(s);assert_safe(p)
        now=state(p);old=row['old']
        if now==old:continue
        if now!=row['new'] and now!=row.get('intermediate',row['new']):
            print('preserving modified file:',s);skipped+=1;continue
        buf=None
        if old and 'sha' in old:
            buf=(B/'blobs'/old['sha']).read_bytes()
            if regular(buf,old['mode'])!=old:raise RuntimeError('backup verification failed: '+s)
        changes.append((p,old,buf,now))
    print('verified files to restore:',len(changes),'preserved:',skipped)
    if dry:return
    for name in ('active','starting'):(A/name).unlink(missing_ok=True)
    for p,d,data,now in changes:
        if state(p)!=now:raise RuntimeError('changed: '+str(p))
        put(p,d,data)
        if state(p)!=d:raise RuntimeError('verify restore: '+str(p))
    refresh();os.sync()
def main():
    assert os.geteuid()==0 and B.is_dir() and B.stat().st_uid==0
    os.umask(0o022)
    lock=(B/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    db=json.loads(DB.read_bytes()) if DB.is_file() else {}
    cmd=sys.argv[1]
    if cmd in ('verify','restore'):
        if not db:raise RuntimeError('no snapshot')
        return restore(db,cmd=='verify')
    seed(db)
    if cmd=='seed':return save(db)
    if cmd in ('plan','art'):return install(db,art(),cmd=='plan')
    if cmd=='apps':
        plan={}
        for name in sys.argv[2:]:
            p=Path(name);assert_safe(p);src=A/'release'/p.relative_to('/')
            data=src.read_bytes()
            if p.suffix=='.desktop':sp.run(['/usr/bin/desktop-file-validate',str(src)],check=True)
            if p==UI/'shell.py':compile(data,str(p),'exec')
            plan[p]=regular(data,stat.S_IMODE(src.stat().st_mode)),data
        return install(db,plan,False)
    raise ValueError(cmd)
if __name__=='__main__':main()
