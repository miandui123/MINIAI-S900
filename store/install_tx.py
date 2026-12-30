"""Single-writer S800 install journal. All callers hold the store lock."""
from pathlib import Path
import contextlib,ctypes,json,os,re,secrets,shutil,sys,time
from common import LS,canonical,validid,need,sha,unpack
from native_map import mapping,services

def barrier(directory,whole=False):
    fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        if whole:
            libc=ctypes.CDLL(None,use_errno=True)
            if libc.syncfs(fd)!=0:raise OSError(ctypes.get_errno(),'安装文件无法写入存储')
        else:os.fsync(fd)
    finally:os.close(fd)

def checkpoint(name):
    # Named boundaries for fault injection in isolated tests.
    pass

def safe(root):
    need(root.resolve()==root and root.is_dir() and root.stat().st_uid==os.getuid(),'安装目录不安全')
    return root

def managed(root,i,name):
    if not name:return None
    pattern=r'[0-9a-f]{64}-[a-z0-9_]{8}' if i==LS else r'release-[a-z0-9_]{8}'
    need(re.fullmatch(pattern,name),'程序目录名称异常')
    dest=root/name
    need(dest.resolve()==dest and not dest.is_symlink(),'程序目录异常')
    return dest

def readfile(p):
    need(not p.is_symlink() and (not p.exists() or p.is_file()),'文件位置异常')
    return p.read_bytes() if p.exists() else None

def restore(p,backup,expected):
    # Preserve an independently edited file instead of overwriting it.
    current=readfile(p)
    original=readfile(backup)
    if current==original:return
    need((sha(current) if current is not None else None)==expected,'发现手动修改，请检查 '+p.name)
    if original is None:p.unlink(missing_ok=True)
    else:
        temp=backup.with_suffix('.restore')
        temp.unlink(missing_ok=True)
        os.link(backup,temp);os.replace(temp,p)
    barrier(p.parent)

def pointer(p,dest):
    need(p.is_symlink() or not p.exists(),'程序位置被占用')
    tmp=p.parent/'.active-switch'
    if tmp.is_symlink():tmp.unlink()
    need(not tmp.exists(),'切换文件冲突')
    if dest:
        need(dest.is_dir(),'缺少应用版本')
        tmp.symlink_to(dest.name);tmp.replace(p)
    else:p.unlink(missing_ok=True)
    barrier(p.parent)

def paths(e):
    return tuple(e.DATA/('.install-'+s) for s in ('work','pending','done','retired'))

def retire(e,journal):
    trash=paths(e)[3]
    journal.rename(trash);barrier(e.DATA)
    shutil.rmtree(trash)
    barrier(e.DATA)

def finalize(e,journal,committed,recovery):
    safe(journal)
    record=json.loads((journal/'record').read_bytes())
    i=validid(record['id']);root=safe(e.DATA/i)
    native=i==LS or i in mapping
    old=managed(root,i,record['old'])
    new=managed(root,i,record['new'])
    need(not (old and old==new),'新旧程序目录重复')
    prev=readfile(journal/'menu')
    newlink=readfile(journal/'next-menu')
    active=root/'active'
    if not committed:
        if native:
            current=os.readlink(active) if active.is_symlink() else None
            if current!=record['old']:
                need(current==record['new'],'程序指向已变更')
                pointer(active,old)
        else:restore(e.path(i),journal/'package',record['payload'])
        restore(e.link(i),journal/'menu',sha(newlink) if newlink is not None else None)
        if old and record.get('was_running') and i in services and os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
            import ai_local
            if not ai_local.running(ai_local.data(i)):
                try:ai_local.start(i,old)
                except Exception as exc:print('请重新打开旧版服务',exc,file=sys.stderr)
    else:
        if native:
            need((os.readlink(active) if active.is_symlink() else None)==record['new'] and
                 (not new or new.is_dir()),'已提交的程序目录异常')
        e.desktop_change(i,prev,newlink)
        checkpoint('desktop')
        if record.get('digest'):
            dg=record['digest']
            need(re.fullmatch('[a-f0-9]{64}',dg),'下载编号异常')
            e.atomic(root/'.committed',dg.encode())
            (root/(dg+'.part')).unlink(missing_ok=True)
        else:(root/'.committed').unlink(missing_ok=True)
        if i=='google-chrome' and newlink is None:
            for folder in root.glob('chrome-*'):
                if re.fullmatch(r'chrome-[0-9.]+-[0-9]+',folder.name) and not folder.is_symlink():
                    shutil.rmtree(folder,ignore_errors=True)
    garbage=old if committed else new
    if garbage and garbage.exists():
        need(garbage.is_dir() and (not active.is_symlink() or os.readlink(active)!=garbage.name),'无法清理当前版本')
        shutil.rmtree(garbage)
    barrier(root)
    if recovery:
        event={'id':i,'committed':committed,'digest':record.get('digest'),'time':int(time.time())}
        e.atomic(e.DATA/'recovered.json',canonical(event))
    retire(e,journal)

def recover(e):
    work,pending,done,trash=paths(e)
    for path in (work,trash):
        if path.exists():shutil.rmtree(safe(path))
    need(not (pending.exists() and done.exists()),'安装记录冲突')
    if pending.exists():finalize(e,pending,False,True)
    if done.exists():finalize(e,done,True,True)

class Transaction:
    def __init__(self,e,i):
        self.e=e;self.i=validid(i)
        self.root=e.DATA/i
        self.root.mkdir(mode=0o700,exist_ok=True)
        safe(self.root)
        self.work,self.pending,self.done,_=paths(e)
        self.record=None
    def prepare(self,old=None,prefix=None,package=None,digest=None):
        e=self.e;i=self.i
        e.APPS.mkdir(parents=True,exist_ok=True)
        safe(e.APPS)
        self.work.mkdir(mode=0o700)
        native=i==LS or i in mapping
        if not native:need(not old and not prefix,'脚本应用路径异常')
        new=managed(self.root,i,prefix+secrets.token_hex(4) if prefix else None)
        need(not new or not new.exists(),'安装版本目录已存在')
        if old:need(old.parent==self.root and old==managed(self.root,i,old.name),'旧版本位置异常')
        snapshots=[(e.link(i),'menu')]
        if not native:snapshots.append((e.path(i),'package'))
        for p,name in snapshots:
            need(not p.is_symlink(),'拒绝链接文件')
            if p.exists():
                need(p.is_file() and p.stat().st_uid==os.getuid(),'安装文件不安全')
                os.link(p,self.work/name)
        self.record=dict(id=i,old=old.name if old else None,new=new.name if new else None,
                         payload=sha(package) if package else None,digest=digest)
        e.atomic(self.work/'record',canonical(self.record))
        barrier(self.work)
        self.work.rename(self.pending);barrier(e.DATA)
        checkpoint('prepared')
        if new:new.mkdir(mode=0o700)
        return new
    def commit(self,newlink,package=None):
        e=self.e;i=self.i;r=self.record
        dest=managed(self.root,i,r['new'])
        if newlink:e.atomic(self.pending/'next-menu',newlink)
        if r['old'] and i in services:
            import ai_local
            r['was_running']=ai_local.running(ai_local.data(i))
            e.atomic(self.pending/'record',canonical(r))
        barrier(self.root,whole=True)
        checkpoint('staged')
        if r.get('was_running'):ai_local.stop(i)
        if i==LS or i in mapping:pointer(self.root/'active',dest)
        else:e.atomic(e.path(i),package)
        checkpoint('switched')
        e.atomic(e.link(i),newlink)
        checkpoint('menu')
        barrier(self.root);barrier(e.APPS)
        self.pending.rename(self.done);barrier(e.DATA)
        checkpoint('committed')
        try:finalize(e,self.done,True,False)
        except Exception as exc:print('安装已提交，清理将在下次启动时继续',exc,file=sys.stderr)

@contextlib.contextmanager
def transaction(e,i):
    with e.locked():
        recover(e)
        tx=Transaction(e,i)
        try:yield tx
        except BaseException as err:
            if tx.pending.exists():
                finalize(e,tx.pending,False,False)
                if isinstance(err,Exception):err.store_restored=True
            elif tx.work.exists():shutil.rmtree(safe(tx.work))
            raise

