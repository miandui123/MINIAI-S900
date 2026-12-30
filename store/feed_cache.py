import os,json,tempfile,fcntl,stat
from pathlib import Path
from functools import lru_cache
from common import need,canonical
from compat_feed import verify_feed,LIMIT_FEED

CACHE=Path.home()/'.local/share/miniai-store/compat-v1.json'
@lru_cache(maxsize=1)
def read_cached(path,identity):
    with path.open('rb') as f:
        return verify_feed(json.loads(f.read(LIMIT_FEED+1024)))
def cached():
    try:
        s=CACHE.lstat()
        need(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and s.st_size<=LIMIT_FEED+1024,'清单缓存无效')
        return read_cached(CACHE,(s.st_ino,s.st_ctime_ns,s.st_size))
    except (OSError,ValueError,KeyError,TypeError,RecursionError):return None

def accept(doc):
    data=verify_feed(doc)
    folder=CACHE.parent
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    need(folder.resolve()==folder and folder.stat().st_uid==os.getuid(),'清单缓存路径异常')
    with os.fdopen(os.open(folder/'compat.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'r+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old=cached()
        if old:
            need(data['revision']>=old['revision'],'兼容清单版本过旧')
            if old['revision']==data['revision']:
                need(old==data,'同一序号的兼容清单内容不一致')
                return
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
                tmp=Path(f.name)
                f.write(canonical(doc));f.flush();os.fsync(f.fileno())
            os.replace(tmp,CACHE)
            fd=os.open(folder,os.O_DIRECTORY|os.O_RDONLY)
            try:os.fsync(fd)
            finally:os.close(fd)
        finally:
            if tmp:tmp.unlink(missing_ok=True)
def sync(doc):
    if doc is None:return '本次未收到兼容清单'
    try:accept(doc);return ''
    except (ValueError,OSError,TypeError,KeyError,RecursionError):
        return '清单更新失败，沿用已验证配置'

