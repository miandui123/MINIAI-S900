#!/usr/bin/python3
"""17 reference host. Physical desktop only. No network listeners or client-supplied paths."""
import os,sys,shutil,time,subprocess as sp,socket,stat,json,re,fcntl,tempfile,hashlib,hmac,struct,signal,threading,runpy,ctypes,contextlib
from pathlib import Path as P
R=P('/opt/m6-desktop/system')
F=P('/opt/s800-factory63')
H=R/'home/m6'
D=F/'default'
S=F/'exchange'
J=F/'pending.json'
ACCOUNT=F/'account'
PUBLIC=R/'opt/s800-life'
APP=R/'opt/s800-desktop-v11'
PROFILE=PUBLIC/'profile.json'
CONTROL=PUBLIC/'control.sock'
INIT='/etc/init.d/m6-desktop'
DOCS=('桌面','下载','文档','图片','音乐','视频','公共','模板','Desktop','Downloads','Documents','Pictures','Music','Videos','Public','Templates')
def require(x,t='操作未完成，请查看恢复记录'):
    if not x:raise ValueError(t)
def atomic(f,b,mode=0o600):
    with tempfile.NamedTemporaryFile(dir=f.parent,delete=False) as t:
        t.write(b);t.flush();os.fchmod(t.fileno(),mode);os.fsync(t.fileno())
    os.replace(t.name,f)
    fsync(f.parent)
def fsync(d):
    fd=os.open(d,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)
def put(f,obj,public=False):atomic(f,json.dumps(obj,ensure_ascii=False).encode(),0o644 if public else 0o600)
def read(f,default=None):
    try:return json.loads(f.read_bytes())
    except FileNotFoundError:return default
def audit(kind):
    record=read(F/'history',[])
    put(F/'history',(record+[dict(event=kind,at=int(time.time()))])[-36:])
def command(*a,timeout=32):
    return sp.run(a,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=timeout).returncode==0
def digest(p):
    with p.open('rb') as g:return hashlib.file_digest(g,'sha256').hexdigest()
def seal(d):
    names={}
    for f in sorted(d.rglob('*')):
        n=str(f.relative_to(d))
        meta=f.lstat()
        val=['link',os.readlink(f)] if f.is_symlink() else ['file',digest(f)] if f.is_file() else ['dir']
        names[n]=[meta.st_mode,*val]
    return hashlib.sha256(json.dumps(names,sort_keys=True).encode()).hexdigest()
def checkroot():
    require(__debug__ and os.getuid()==0 and F.resolve()==F and F.stat().st_uid==0 and stat.S_IMODE(F.stat().st_mode)==0o700)
    for p in [R,H.parent,PUBLIC,D]:
        require(p.resolve()==p and p.stat().st_uid==0 and p.stat().st_mode&0o022==0)
def swap(a,b):
    libc=ctypes.CDLL(None,use_errno=True)
    if hasattr(libc,'renameat2'):rc=libc.renameat2(-100,bytes(a),-100,bytes(b),2)
    else:
        require(os.uname().machine=='aarch64')
        rc=libc.syscall(276,-100,bytes(a),-100,bytes(b),2)
    if rc:raise OSError(ctypes.get_errno(),'swap')
    fsync(a.parent);fsync(b.parent)
def home_id(p):
    st=p.lstat();require(stat.S_ISDIR(st.st_mode) and st.st_uid==1000 and p.resolve()==p)
    return [st.st_dev,st.st_ino]
def mountsafe(d):
    prefix=str(d)+'/'
    require(not any((l.split()[4]+'/').startswith(prefix) for l in P('/proc/self/mountinfo').read_text().splitlines()),'用户文件夹中仍挂载着设备，请先弹出')
def drop(d):
    require(d==S and d.parent.resolve()==F and not d.is_symlink() and shutil.rmtree.avoids_symlink_attacks)
    mountsafe(d)
    if d.exists():shutil.rmtree(d)
def chown_tree(d):
    for f in [*d.rglob('*'),d]:os.chown(f,1000,1000,follow_symlinks=False)
def make_home(dest):
    require(seal(D)==(F/'default.sha').read_text().strip(),'出厂模板校验失败')
    shutil.copytree(D,dest,symlinks=True)
    f=dest/'.config/m6-graphics/workbuddy-cpu';st=f.stat()
    put(dest/'.local/share/s800-ui-v11/workbuddy.json',{'owned':[st.st_dev,st.st_ino,st.st_mtime_ns]})
    chown_tree(dest)
def doc_copy(src,dest):
    # Run unprivileged, don't follow links or import executable desktop shortcuts.
    def ignore(root,names):
        out=[]
        for n in names:
            p=P(root)/n;st=p.lstat()
            if n.startswith('.') or not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)) or n.endswith('.desktop'):out.append(n)
        return out
    for n in DOCS:
        f=src/n
        if f.is_dir() and not f.is_symlink():
            shutil.copytree(f,dest/n,dirs_exist_ok=True,symlinks=True,ignore=ignore,copy_function=shutil.copy2)
def keep_docs():
    # Child has no access to the host's data or the root-only vault outside the two pre-opened directories.
    old=os.open(H,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    new=os.open(S,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    pid=os.fork()
    if not pid:
        try:
            os.setgroups([]);os.setgid(1000);os.setuid(1000)
            doc_copy(P('/proc/self/fd')/str(old),P('/proc/self/fd')/str(new))
        except BaseException:os._exit(1)
        os._exit(0)
    os.close(old);os.close(new)
    require(os.waitpid(pid,0)[1]==0,'保留文件失败，已取消重置')
def router_unit():
    return runpy.run_path('/usr/libexec/miniai-identity.py')['Unit'](P('/'))
def router_required():
    return router_unit().claim_required()
def current():return read(ACCOUNT,{'first':True,'name':'本地账户'})
def publish(a):
    put(ACCOUNT,a)
    put(PROFILE,dict(first=a['first'],name=a['name'],password=bool(a.get('hash')),router_setup=bool(a['first'] and router_required())),True)
def key(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**15,r=8,p=1,maxmem=64<<20,dklen=32).hex()
def account(name,password):
    name=name.strip()
    require(re.fullmatch(r'[\w \-·.]{1,24}',name) and name not in ('.','..'),'请输入 1 至 24 个字的名称')
    require(type(password)==str and chr(0) not in password and len(password.encode())<512,'超过锁屏组件的输入容量，请缩短密码')
    a=dict(first=False,name=name)
    if password:a['salt']=os.urandom(16).hex();a['hash']=key(password,a['salt'])
    return a
def auth(password):
    a=current()
    if not a.get('hash'):return True
    fail=read(F/'attempts',dict(count=0,until=0))
    if fail['until']>time.monotonic():return False
    ok=bool(type(password)==str and bool(password) and hmac.compare_digest(a['hash'],key(password,a['salt'])))
    n=0 if ok else fail['count']+1
    put(F/'attempts',dict(count=n,until=time.monotonic()+(min(60,2**min(n-4,6)) if n>=5 else 0)))
    return ok
def panel():
    for pid in sp.run(['/bin/pidof','labwc'],capture_output=True).stdout.split():
        f=P('/proc',pid.decode())
        try:
            if not (f/'exe').samefile(R/'opt/m6-accel/session/bin/labwc'):continue
            if b'WLR_DRM_DEVICES=/dev/dri/card0' not in (f/'environ').read_bytes().split(b'\0'):continue
            return f
        except OSError:continue
def ready():
    p=panel()
    if not p:return False
    run=p/'root/run/user/1000'
    return all((run/f).is_file() for f in ('m6-desktop.child','m6-shell.ready','m6-panel.child')) and (run/'m6-shell.ready').read_bytes()==(run/'m6-panel.child').read_bytes() and not (R/'opt/m6-accel/starting').exists()
def halt():
    require(command(INIT,'stop',timeout=38),'当前桌面无法正常关闭')
    for i in range(60):
        if not panel() and not command(INIT,'running'):return
        time.sleep(.25)
    raise ValueError('桌面仍在运行')
def start():
    require(command(INIT,'start'))
    for _ in range(88):
        time.sleep(1)
        if ready():
            time.sleep(2)
            if ready() and command('/opt/m6-desktop/m6-graphics','verify',timeout=16):return
    raise ValueError('桌面没有就绪')
def settle(boot=False):
    j=read(J)
    if not j:return
    done=j.get('committed',False)
    if not done:
        if not boot:halt()
        if home_id(H)!=j['old']:
            require(home_id(S)==j['old'] and home_id(H)==j['new'])
            swap(S,H)
        publish(j['account'])
    if S.exists():drop(S)
    J.unlink();fsync(F)
    audit('reset-completed' if done else 'reset-restored')
    if not done and not boot:start()
def clear_printers():
    # Only private job history, never remove configuration, print drivers or a pending queue.
    for n in ('var/log/cups','var/cache/cups'):
        path=R/n
        if path.resolve()!=path or not path.is_dir():continue
        for f in path.iterdir():
            if f.is_file() and not f.is_symlink() and f.name in ('job.cache','job.cache.O','page_log','access_log','error_log'):f.unlink()
def reset(mode):
    require(mode in ('keep','factory'))
    checkroot()
    require(not J.exists() and not P('/etc/s800-net/pending').exists(),'网络配置或恢复任务尚未完成')
    require(shutil.disk_usage(F).free>512*1024**2)
    mountsafe(H)
    if S.exists():drop(S)
    make_home(S)
    record=dict(old=home_id(H),new=home_id(S),account=current(),mode=mode)
    os.sync();put(J,record)
    try:
        halt();mountsafe(H)
        if mode=='keep':keep_docs()
        # Keep this monitor's validated display mode locally, not in the distribution template.
        dp=H/'.config/r5s-displays.json'
        if dp.resolve()==dp and dp.is_file() and dp.stat().st_size<16384:
            target=S/'.config/r5s-displays.json'
            atomic(target,dp.read_bytes());os.chown(target,1000,1000)
        swap(S,H)
        if mode=='factory':publish(dict(first=True,name='本地账户'))
        start()
        require(not (R/'opt/m6-accel/starting').exists() and ready())
        record['committed']=True;put(J,record)
    finally:settle()
    if mode=='factory':clear_printers()
def reserve():
    require(not J.exists() and not P('/etc/s800-net/pending').exists() and not (R/'opt/m6-accel/starting').exists(),'其他设置正在应用，请稍后重试')
    job=read(R/'opt/s800-apps54/job.json',{})
    require(job.get('status')!='running','请等待软件操作完成')
def worker(mode):
    try:
        with (F/'operation').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            reserve()
            if mode=='repair':
                halt();start();audit('desktop-repaired')
            elif mode=='network':
                require(command('/etc/init.d/network','reload'))
                command('/etc/init.d/dnsmasq','restart')
                audit('network-reloaded')
            else:reset(mode)
    except Exception as e:
        audit('failed-'+mode+'-'+type(e).__name__)
        if not panel() and not J.exists():command(INIT,'start')
        raise

def pam_peer(pid,uid,gid):
    if uid!=1000 or gid!=1000:return False
    p=P('/proc',str(pid))
    pp=P('/proc',(p/'stat').read_text().rsplit(')',1)[1].split()[1])
    return (p/'root').samefile(R) and (pp/'exe').samefile(R/'usr/bin/swaylock') and (p/'exe').samefile(R/'usr/bin/python3') and (p/'cmdline').read_bytes().split(b'\0')[2:4]==[b'/opt/s800-life/unlock.py',b'']
def network():
    s=sp.run(['/bin/ubus','call','network.interface.wan','status'],stdout=sp.PIPE,timeout=3)
    try:wan=json.loads(s.stdout)
    except ValueError:wan={}
    if not wan.get('ipv4-address'):
        try:
            radio=json.loads(sp.check_output(['/bin/ubus','call','network.interface.s8wifi','status'],timeout=3))
            if radio.get('ipv4-address'):wan=radio
        except (sp.SubprocessError,ValueError):pass
    link=bool(wan.get('up'))
    addr=any(x.get('address') for x in wan.get('ipv4-address',[]))
    default=any(x.get('target')=='0.0.0.0' for x in wan.get('route',[]))
    dns=command('/usr/bin/nslookup','openwrt.org','127.0.0.1',timeout=8) if addr else False
    return dict(link=link,addr=addr,route=default,dns=dns)
def link80():
    def status(key):
        try:
            info=json.loads(sp.check_output(['/bin/ubus','call','network.interface.'+key,'status'],timeout=.65,stderr=sp.DEVNULL))
            if info.get('up'):
                return next((x['address'] for x in info.get('ipv4-address',[]) if x.get('address')),'')
        except (ValueError,sp.SubprocessError,OSError):pass
        return ''
    try:cable=P('/sys/class/net/eth0/carrier').read_text().strip()=='1'
    except OSError:cable=None
    wired=status('wan') if cable is not False else ''
    wifi='' if wired else status('s8wifi')
    return dict(wired=bool(cable or wired),wired_addr=wired,addr=bool(wired or wifi),link=bool(cable or wired or wifi))

def dispatch(q):
    op=q['op'];a=current()
    if op=='link80':return link80()
    if op=='check':return dict(net=network(),history=read(F/'history',[])[-3:],template=seal(D)==(F/'default.sha').read_text().strip())
    if op=='router_setup':
        require(a['first'] and set(q)=={'op','secret'},'已经完成首次设置')
        router_unit().claim(q.pop('secret'))
        publish(a)
        return '管理密码已设置'
    if op=='setup':
        require(not router_required(),'请先设置路由管理密码')
        require(a['first'],'已经完成首次设置')
        publish(account(q['name'],q['new']));audit('setup')
        return '已设置本地账户'
    require(not a['first'],'请先完成首次设置')
    if op=='account':
        require(auth(q.get('old','')),'当前密码不正确或尝试过多，请稍后重试')
        publish(account(q['name'],q['new']));audit('account')
        return '本地账户已更新'
    require(op in ('repair','network','factory','keep'))
    require(not q.get('dry',False))
    require(auth(q.get('old','')),'请核对当前密码或稍后再试')
    require(q.get('confirmed')==op,'请先确认操作')
    reserve()
    with (F/'operation').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    sp.Popen(['/usr/libexec/s800-life',op],stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
    return '已开始，完成后请检查状态'
def serve():
    checkroot()
    publish(current())
    sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    if CONTROL.is_socket():CONTROL.unlink()
    sock.bind(str(CONTROL));os.chown(CONTROL,0,1000);os.chmod(CONTROL,0o660);sock.listen(6)
    ident=None;active=None
    while True:
        c,_=sock.accept()
        with c:
            c.settimeout(3)
            try:
                peer=struct.unpack('3i',c.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                msg=c.makefile('rb').readline(16385)
                require(len(msg)<=16384 and msg.endswith(b'\n'))
                q=json.loads(msg)
                if q.get('op')=='unlock':
                    require(pam_peer(*peer))
                    ans={'ok':auth(q['password'])}
                else:
                    path=APP/'powerd.py'
                    stamp=path.stat().st_ino,path.stat().st_mtime_ns
                    if stamp!=ident:
                        check=path.lstat();require(check.st_uid==0 and stat.S_ISREG(check.st_mode) and not check.st_mode&0o022)
                        active=runpy.run_path(str(path))['same_desktop'];ident=stamp
                    require(active(*peer),'请从本机设置操作')
                    ans={'ok':dispatch(q)}
            except Exception as e:
                ans={'error':str(e) if type(e)==ValueError and re.fullmatch('[^\\n]{1,72}',str(e)) and re.search('[一-龥]',str(e)) else '操作未完成，请检查系统状态'}
            try:c.sendall(json.dumps(ans).encode()+b'\n')
            except OSError:pass
if __name__=='__main__':
    os.umask(0o077);checkroot()
    arg=sys.argv[1]
    if arg=='serve':serve()
    elif arg=='boot':
        (F/'attempts').unlink(missing_ok=True)
        settle(True)
        if S.exists() and not J.exists():drop(S)
        publish(current())
    elif arg in ('factory','keep','repair','network'):worker(arg)
    else:sys.exit(2)
