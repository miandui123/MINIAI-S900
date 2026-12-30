import sys,os,ssl,http.client,subprocess,tempfile,fcntl,contextlib
sys.path.insert(0,'/opt/miniai-store')
from common import *
import lsbundle,native_install as ni
HOME=Path.home()
DATA=HOME/'.local/share/miniai-store'
APPS=HOME/'.local/share/applications'
ICONS=Path('/opt/tsingwin-icons-1.1/icons/raster/128')
import store_route,feed_cache,install_tx
def fetch(path):
 with store_route.get(path) as r:
  need(r.status==200,'商店请求失败，请刷新')
  b=r.read(LIMIT+1);need(len(b)<=LIMIT,'文件过大');return b
class Catalog(dict):pass
def visual(k):
 need(re.fullmatch('[a-f0-9]{64}',k),'图片编号无效')
 cache=HOME/'.cache/miniai-store/visuals';cache.mkdir(parents=True,exist_ok=True)
 p=cache/k
 if p.is_file() and sha(p.read_bytes())==k:return p
 b=fetch('/visual/'+k)
 need(sha(b)==k and b.startswith(b'\x89PNG') and len(b)<7*1024**2,'展示图片校验失败')
 with tempfile.NamedTemporaryFile(dir=cache,delete=False) as tmp:tmp.write(b)
 os.replace(tmp.name,p)
 return p
def catalog():
 lib=json.loads(fetch('/library'))
 rows=lib['items']
 out=Catalog({x['meta']['id']:(info(x['meta'],x['sig']),x['digest']) for x in rows})
 out.feed_error=feed_cache.sync(lib.get('compatibility'))
 out.app_versions=lib.get('appVersions') if isinstance(lib.get('appVersions'),dict) else {}
 out.display=lib.get('showcase',{})
 out.icons={}
 for i,d in out.display.items():
  if d.get('icon'):
   try:out.icons[i]=visual(d['icon'])
   except Exception:pass
 out.categories=lib['categories'];out.defaults=lib['defaults']
 out.assignments={x['meta']['id']:x['categoryId'] for x in rows}
 return out
def read(f):
 with f.open('rb') as fp:return fp.read(LIMIT+1)
def path(i):return DATA/validid(i)/'current.miniapp'
def link(i):return APPS/('miniai-'+validid(i)+'.desktop')
def installed():
 out={}
 for p in DATA.glob('*/current.miniapp'):
  m=unpack(read(p))[0];need(m['id']==p.parent.name,'本地清单不一致');out[m['id']]=m
 m=lsbundle.meta()
 if m:out[LS]=m
 for i in ni.mapping:
  m=ni.meta(i)
  if m:out[i]=m
 return out
from runtime17 import compatible, versions
from compat17 import mark_shortcut
def atomic(f,b):
 if b is None:
  f.unlink(missing_ok=True)
  if f.parent.is_dir():install_tx.barrier(f.parent)
  return
 f.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(dir=f.parent,delete=False) as t:
  tmp=Path(t.name)
  try:t.write(b);t.flush();os.fsync(t.fileno());tmp.replace(f);install_tx.barrier(f.parent)
  finally:tmp.unlink(missing_ok=True)
def shortcut(m):
 icon=BASE/'google-chrome.png' if m['id']=='google-chrome' else ICONS/(m['icon']+'.png')
 return ('[Desktop Entry]\nType=Application\nName='+m['name']+'\nIcon='+str(icon)+'\nExec=/usr/bin/python3 -IB /opt/miniai-store/engine.py launch '+m['id']+'\nTerminal=false\nCategories=Utility;\n').encode()
@contextlib.contextmanager
def locked():
 need(os.getuid()!=0,'必须使用桌面普通用户')
 DATA.mkdir(parents=True,exist_ok=True)
 with (DATA/'lock').open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX);yield
def recover():
 if any(p.exists() for p in install_tx.paths(sys.modules[__name__])):
  with locked():install_tx.recover(sys.modules[__name__])
def transaction(i):return install_tx.transaction(sys.modules[__name__],i)
def sync_desktop(i,old,new):
 # Called inside the store's install lock. A missing launcher on update
 # indicates the owner removed it; don't recreate it.
 from gi.repository import GLib
 directory=GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
 if not directory or not Path(directory).is_dir():return
 desktop=Path(directory)
 legacy=None
 # Reuse the existing exact-content checks, transaction and per-file trust.
 # Never replace the factory shortcut or a user-created file of the same name.
 if i in ('s800-wechat','s800-qq') and desktop==HOME/'桌面':
  group=desktop/'常用软件'
  if group.is_dir() and group.resolve()==group and group.stat().st_uid==os.getuid() and not group.stat().st_mode & 0o022:
   legacy=group
 def entries(raw,desktop=desktop):
  name=re.search(r'^Name=(.+)$',raw.decode(),re.M)[1]
  short=name.removesuffix('（商店版）')
  if short in ('.','..') or '/' in short or '\\' in short or not short.strip():raise ValueError('快捷方式名称无效')
  yield desktop/(short+'.desktop'),raw.replace(('Name='+name+'\n').encode(),('Name='+short+'\n').encode(),1)
  tag=short+' (MINIAI)'
  yield desktop/(tag+'.desktop'),raw.replace(('Name='+name+'\n').encode(),('Name='+tag+'\n').encode(),1)
 def same(p,content):
  return not p.is_symlink() and p.is_file() and p.stat().st_size==len(content) and p.read_bytes()==content
 def create():
  for dest,body in entries(new):
   if same(dest,body):mark_shortcut(dest,body);return dest
   if dest.exists() or dest.is_symlink():continue
   with tempfile.NamedTemporaryFile(dir=desktop,delete=False) as f:
    tmp=Path(f.name)
    try:
     f.write(body);f.flush();os.fchmod(f.fileno(),0o755)
     os.link(tmp,dest)
    finally:tmp.unlink(missing_ok=True)
    mark_shortcut(dest,body);install_tx.barrier(desktop);return dest
 if not old:
  if new:create()
  return
 # Migrate or clean only the exact shortcuts written by the previous store.
 if legacy:
  for path,body in entries(old,legacy):
   if same(path,body) and (not new or create()) and same(path,body):
    path.unlink()
    install_tx.barrier(legacy)
    if new:return
 for path,body in entries(old):
  if not same(path,body):continue
  if new==old:mark_shortcut(path,body);return
  if new is None:path.unlink();install_tx.barrier(desktop);return
  target=create()
  if target and target!=path and same(path,body):path.unlink()
  return
def desktop_change(i,old,new):
 try:
  if i=='s800-wps':
   import office_templates
   office_templates.update(HOME,new is not None)
  sync_desktop(i,old,new)
  from gi.repository import GLib
  desktop=GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
  if desktop and Path(desktop).is_dir():install_tx.barrier(Path(desktop))
 except (OSError,ImportError,ValueError) as exc:print('桌面快捷方式未同步',i,type(exc).__name__,file=sys.stderr)
def change(i,b):
 if ni.is_native(i):return ni.change(i,b,sys.modules[__name__])
 if i==LS:return lsbundle.change(b,sys.modules[__name__])
 p=path(i);l=link(i)
 with transaction(i) as tx:
  need(not l.is_symlink() and not p.is_symlink(),'安装文件位置异常')
  old=read(p) if p.exists() else None
  oldlink=read(l) if l.exists() else None
  if oldlink is not None:need(old and oldlink==shortcut(unpack(old)[0]),'快捷方式已被修改，请先检查')
  if b:
   m,_,code=unpack(b);need(m['id']==i,'编号不一致');compatible(m)
   if old:need(ver(m['version'])>=ver(unpack(old)[0]['version']),'不允许覆盖较新的版本')
   r=subprocess.run([sys.executable,'-IB','-','--self-test'],input=code,timeout=15)
   need(r.returncode==0,'应用自检未通过')
  else:need(b is None and old,'未安装')
  tx.prepare(package=b,digest=sha(b) if b else None)
  tx.commit(shortcut(m) if b else None,b)
def download(entry,progress=None):
 if ni.is_native(entry[0]['id']):return ni.download(entry,progress)
 if entry[0]["id"]==LS:return lsbundle.fetch_bundle(entry,progress)
 m,d=entry;need(re.fullmatch('[0-9a-f]{64}',d),'下载编号无效')
 b=fetch('/package/'+d);need(sha(b)==d and unpack(b)[0]==m,'下载内容与清单不符');return b
def launch(i):
 return subprocess.Popen([sys.executable,'-IB',str(BASE/'engine.py'),'launch',i],cwd=HOME,start_new_session=True)
if __name__=='__main__' and sys.argv[1:] and sys.argv[1] in ('launch','recover'):
 recover()
 if sys.argv[1]=='recover':sys.exit()
 i=sys.argv[2]
 if ni.is_native(i):
  compatible(ni.meta(i));ni.run(i,ni.current(i));sys.exit()
 if i==LS:
  compatible(lsbundle.meta());lsbundle.execute(lsbundle.current());sys.exit()
 m,_,code=unpack(read(path(i)));need(m['id']==i and i!=LS and os.getuid()!=0,'用户或编号无效');compatible(m)
 if i=='google-chrome' and sha(code)=='c5a1d8f215a9ac9c11ee02aac8f9eb4a555833bedce45f9fbb5153375bd85f3d' and not any(a.startswith('--') for a in sys.argv[3:]):
  import chrome81
  chrome81.launch(sys.argv[3:])
 sys.argv=[i]+sys.argv[3:]
 exec(compile(code,i,'exec'),{'__name__':'__main__'})

