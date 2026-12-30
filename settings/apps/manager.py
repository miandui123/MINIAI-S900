#!/usr/bin/python3 -IB
"""Privileged operations limited to the provisioned S800 application catalog."""
import base64,os,time,sys,stat,re,json,shutil,fcntl,hashlib,tarfile,tempfile,subprocess as sp,runpy,secrets
from pathlib import Path as P
BASE=P('/opt/s800-apps54')
STORE=P('/opt/s800-packages54')
DB=P('/lib/apk/db/installed')
APK='/sbin/apk'
if not __debug__ or os.geteuid()!=0 or P(__file__).resolve()!=BASE/'manager.py':raise SystemExit(2)
os.umask(0o077)
for folder in [BASE,STORE]:
    if folder.resolve()!=folder or folder.stat().st_uid or folder.stat().st_mode&0o022:raise RuntimeError('unsafe')
m=runpy.run_path(str(BASE/'catalog.py'))
APPS=m['APP54'];BUNDLES=m['BUNDLES'];LEGACY=m['LEGACY54'];FRESH=m['FRESH54']
def check(ok,msg='软件包校验失败，原有设置已保留'):
    if not ok:raise ValueError(msg)
def trusted(f):
    st=f.lstat()
    check(f.resolve()==f and stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022)
    return f
def read(p):return json.loads(trusted(p).read_bytes())
def digest(f):
    with trusted(f).open('rb') as fd:return hashlib.file_digest(fd,'sha256').hexdigest()
def write(p,obj,public=False):
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        f.write(json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode())
        f.flush();os.fsync(f.fileno())
        if public:os.fchmod(f.fileno(),0o644)
    os.replace(f.name,p)
    fd=os.open(p.parent,os.O_DIRECTORY|os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
def run(args,timeout=140):
    r=sp.run(args,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=timeout,env=dict(PATH='/usr/sbin:/usr/bin:/sbin:/bin',LANG='C',HOME='/root'))
    return r.returncode,r.stdout.decode('utf8','replace')
def db():
    result={}
    for part in DB.read_bytes().split(b'\n\n'):
        v={l[:1]:l[2:] for l in part.splitlines() if l[:2] in [b'P:',b'V:',b'I:',b'f:']}
        if b'P' in v:result[v[b'P'].decode()]=(v[b'V'].decode(),int(v.get(b'I',0)),v.get(b'f',b''))
    return result
def alive(key):
    meta=APPS[key]
    for d in P('/proc').glob('[0-9]*'):
        try:
            if d.stat().st_uid!=1000:continue
            exe=os.readlink(d/'exe')
            if key in BUNDLES and exe.startswith('/opt/'+BUNDLES[key]+'/'):return True
            if exe.rsplit('/',1)[-1].lower() in meta['match'] or (d/'comm').read_text().strip().lower() in meta['match']:return True
            if key in ('drawing','meld','pdfarranger') and any(arg==meta['path'].encode() for arg in (d/'cmdline').read_bytes().split(b'\0')[:3]):return True
        except (OSError,ValueError):pass
    return False
def manifest(key):
    file=STORE/(key+'.json')
    return read(file) if file.is_file() else {}
def candidate(key):
    file=STORE/(key+'.next')
    return read(file) if file.exists() else manifest(key)
def mainpkg(k):return 'libreoffice-writer' if k=='libreoffice' else k
def installed(k,inv):
    if k in BUNDLES:return P('/opt',BUNDLES[k]).is_dir()
    return mainpkg(k) in inv
def newer(b,a):
    return bool(a and b and a!=b and run([APK,'version','-t',b,a])[1].strip()=='>')
def build():
    inv=db()
    out={}
    for key,x in APPS.items():
        seed=manifest(key);item=candidate(key)
        here=installed(key,inv)
        if key in BUNDLES:
            version=x['version'];nextver='';size=seed.get('size',0);ready=seed.get('path')==BUNDLES[key] and (STORE/(key+'.tar.gz')).is_file()
        else:
            main=mainpkg(key)
            files=item.get('files',{})
            version=inv[main][0] if here else files.get(main,[''])[0]
            nextver=files.get(main,[''])[0]
            size=sum(inv.get(k,('',0))[1] for k in seed.get('files',{main:None})) if here else sum((STORE/'apk'/(p+'-'+v[0]+'.apk')).stat().st_size for p,v in files.items())
            ready=bool(seed and (not here or key not in FRESH|set(LEGACY) or '.s800-'+key in inv))
        out[key]=dict(installed=here,version=version,update=nextver if here and newer(nextver,version) else '',bytes=size,managed=ready)
    write(BASE/'inventory.json',out,True)
    return out
def verify(f,h):
    check(digest(f)==h)
    if f.suffix=='.apk':check(run([APK,'verify',f])[0]==0,'软件包签名无效，操作已停止')
def apkfile(p,v):return STORE/'apk'/(p+'-'+v+'.apk')
def locked(k):
    check(not alive(k),'应用正在运行，请先退出应用再试')
def payload(k,op):
    entry=manifest(k);f=STORE/(k+'.tar.gz')
    check(entry['path']==BUNDLES[k])
    p=P('/opt',BUNDLES[k])
    check(p.parent.resolve()==p.parent and p.parent.stat().st_uid==0 and not p.parent.stat().st_mode&0o022 and not p.is_symlink())
    old=p.parent/('.s800-backup-'+k)
    check(not old.exists())
    check((op=='add')!=p.exists(),'安装状态已改变，请刷新')
    if p.exists():check(p.stat().st_uid==0 and not p.stat().st_mode&0o022)
    verify(f,entry['sha'])
    if op!='del':check(shutil.disk_usage(p.parent).free>entry['size']+(512<<20),'存储空间不足')
    with tempfile.TemporaryDirectory(dir=p.parent,prefix='.s800-staging-') as folder:
        target=P(folder)/p.name
        if op!='del':
            # Only the root-owned factory image, pre-sealed with its digest.
            with tarfile.open(f,'r:gz') as ar:
                for member in ar:
                    check(P(member.name).parts[0]==p.name and '..' not in P(member.name).parts)
                    check(not member.isdev())
                    ar.extract(member,folder,filter='fully_trusted')
            check(target.is_dir() and not target.is_symlink() and target.stat().st_uid==0)
        locked(k)
        journal=STORE/'bundle.pending'
        write(journal,dict(key=k,op=op))
        if p.exists():p.rename(old)
        try:
            if op!='del':target.rename(p)
            check(p.is_dir()==(op!='del'))
            journal.unlink()
        except BaseException:
            if old.exists() and not p.exists():old.rename(p)
            raise
        if old.exists():shutil.rmtree(old)
def recover():
    journal=STORE/'bundle.pending'
    if journal.exists():
        k=read(journal)['key'];p=P('/opt',BUNDLES[k])
        old=p.parent/('.s800-backup-'+k)
        if old.is_dir() and not p.exists():old.rename(p)
        if old.is_dir() and p.is_dir():shutil.rmtree(old)
        journal.unlink()
        build()
def cache_tools():
    for cmd in (['/usr/bin/glib-compile-schemas','/usr/share/glib-2.0/schemas'],['/usr/bin/update-desktop-database','/usr/share/applications'],['/usr/bin/gtk-update-icon-cache','-q','-f','-t','/usr/share/icons/hicolor']):
        if P(cmd[0]).is_file():run(cmd,40)
def check_plan(plan,allowed,op):
    lines=re.findall(r'(?m)^\( *\d+/\d+\) (\S+) (\S+)',plan)
    check('ERROR:' not in plan and 'unable to select' not in plan and 'skipped' not in plan and lines,'无法满足此版本的软件依赖')
    check(all(n in allowed and how in (('Removing','Purging') if op=='del' else ('Installing','Upgrading','Reinstalling','Replacing')) for how,n in lines),'会影响其他软件或系统组件，已停止')
    return {n for how,n in lines}
def native(k,op):
    before=db();seed=manifest(k);part='.s800-'+k
    data=candidate(k) if op in ('add','upgrade') else seed
    main=mainpkg(k);virtual=k in FRESH or k in LEGACY
    check((main in before)==(op!='add'),'安装状态已变更，请刷新')
    files=data['files'];tops=seed['top']
    allowed=set(files)|{part}
    if op=='del':
        # Verify offline reinstall material before removing a single package.
        use=seed['files']
        check(all(name in before and before[name][0]==use[name][0] for name in tops),'请先更新本地恢复包')
    else:use=files
    paths=[]
    for n,(v,h) in use.items():
        if n not in tops and n in before and op!='del':continue
        f=apkfile(n,v);verify(f,h)
        paths.append(str(f))
    if op=='del':args=['del',part] if virtual else ['del',*tops]
    elif op=='repair':
        cache=STORE/'repairs';cache.mkdir(exist_ok=True)
        hashes={}
        for block in DB.read_bytes().split(b'\n\n'):
            rec={r[:1]:r[2:] for r in block.splitlines() if r.startswith((b'P:',b'C:'))}
            if b'P' in rec and rec[b'P'].decode() in tops:hashes[rec[b'P'].decode()]=base64.b64decode(rec[b'C'][2:]).hex()[:8]
        for n in tops:
            check(before[n][0]==files[n][0],'修复包版本不匹配')
            f=apkfile(n,files[n][0])
            copy=cache/(f.stem+'.'+hashes[n]+'.apk')
            if not copy.exists():os.link(f,copy)
            check(copy.samefile(f))
        args=['--cache-dir',str(cache),'fix','--reinstall',*tops]
    else:args=['add',*(['--virtual',part] if virtual else []),*paths]
    base=[APK,'--no-network','--no-scripts','--no-progress']
    rc,out=run([*base,'--simulate',*args])
    planned=check_plan(out,allowed,op)
    check(rc==0 or (rc==sum(bool(x[2]) for x in before.values()) and 'ERROR:' not in out))
    check(main in planned,'此应用被其他组件使用')
    if op!='del':check(shutil.disk_usage('/opt').free>(320<<20)+sum(P(n).stat().st_size*4 for n in paths),'存储空间不足')
    check(db()==before,'软件列表已变化，请重试')
    locked(k)
    write(STORE/'last-plan.json',dict(name=k,verb=op,packages=sorted(planned)))
    rc,log=run([*base,*args],300)
    after=db()
    changed={n for n in before.keys()|after.keys() if before.get(n)!=after.get(n)}
    check(changed<=allowed)
    check(all(not row[2] or before.get(name)==row for name,row in after.items()),'检测到软件包安装异常，请使用修复')
    if op=='del':check(main not in after,'应用仍被其他程序使用')
    else:
        check(all(n in after and after[n][0]==files[n][0] for n in tops) and 'ERROR:' not in log,'安装校验未通过，请使用修复')
        if op in ('add','upgrade') and data!=seed:
            write(STORE/(k+'.json'),data)
            (STORE/(k+'.next')).unlink(missing_ok=True)
    cache_tools()
def refresh():
    # A separate signed repository view. Never change the device's world or system repositories.
    repos=STORE/'repositories'
    repos.write_text('https://dl-cdn.alpinelinux.org/alpine/v3.25/main\nhttps://dl-cdn.alpinelinux.org/alpine/v3.25/community\n')
    cache=STORE/'indexes';cache.mkdir(exist_ok=True)
    args=[APK,'--repositories-file',repos,'--cache-dir',cache,'--no-progress','--timeout','15']
    rc,log=run([*args,'update'],80)
    check(rc==0 and 'WARNING:' not in log,'软件源暂时不可用，已保留本地软件包')
    inventory=db();updates=0
    for k in APPS:
        if k in BUNDLES or mainpkg(k) not in inventory:continue
        old=manifest(k)
        if not old:continue
        main=mainpkg(k)
        def remote(n):
            raw=run([*args,'--cache-max-age','99999','policy',n],8)[1]
            return next((x for x in re.findall(r'^  ([0-9][a-z0-9._+~-]+):\s*$',raw,re.M) if x!=inventory.get(n,[''])[0] and newer(x,inventory.get(n,[''])[0])),None)
        v=remote(main)
        if not v:continue
        with tempfile.TemporaryDirectory(dir=STORE) as t:
            rc,log=run([*args,'fetch','-o',t,*old['top']],500)
            if rc:continue
            new=dict(old,files=dict(old['files']))
            for n in old['top']:
                fs=list(P(t).glob(n+'-[0-9]*.apk'))
                if len(fs)!=1 or run([APK,'verify',fs[0]])[0]:break
                ver=fs[0].stem[len(n)+1:]
                if n==main and ver!=v:break
                if n in inventory and newer(inventory[n][0],ver):break
                new['files'][n]=[ver,digest(fs[0])]
            else:
                for n in old['top']:
                    dest=apkfile(n,new['files'][n][0])
                    if dest.exists():check(digest(dest)==new['files'][n][1])
                    else:os.replace(P(t)/dest.name,dest)
                write(STORE/(k+'.next'),new)
                updates+=1
    return updates
def perform(op,k):
    recover()
    if op=='refresh':
        count=refresh();build()
        return '检查完成，可更新 '+str(count)+' 个应用'
    check(k in APPS and op in ('add','del','repair','upgrade'))
    row=build()[k]
    check(row['managed'],'此应用的恢复包尚未就绪')
    check(op!='upgrade' or row['update'],'当前没有可用的新版本')
    locked(k)
    if k in BUNDLES:payload(k,op)
    else:native(k,op)
    return APPS[k]['title']+'  ·  '+{'add':'安装完成','del':'已卸载，个人文件已保留','upgrade':'更新完成','repair':'修复完成'}[op]
def job(op,k):
    lock=open('/run/s800-catalog.lock','ab')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        print(json.dumps(dict(error='另一个软件操作正在执行，请稍后再试')));return
    check(k in APPS and op in ('add','del','repair','upgrade','refresh'))
    key=secrets.token_hex(12);file=BASE/'job.json'
    pid=os.fork()
    if pid:
        print(json.dumps(dict(ticket=key)));return
    os.setsid()
    dev=os.open('/dev/null',os.O_RDWR)
    for i in range(3):os.dup2(dev,i)
    os.nice(12)
    def report(status,text):write(file,dict(ticket=key,status=status,text=text,name=k,op=op,time=int(time.time())),True)
    report('running','正在处理')
    try:
        msg=perform(op,k)
        build()
        report('ok',msg)
    except Exception as e:
        try:build()
        except Exception:pass
        text=str(e) if type(e)==ValueError and re.fullmatch('[^\n]{1,70}',str(e)) and re.search('[一-龥]',str(e)) else '操作未完成，请检查网络、存储空间和软件版本'
        report('failed',text)
    os._exit(0)
if __name__=='__main__':
    if sys.argv[1:]==['inventory']:recover();build()
    else:job(*sys.argv[1:])
