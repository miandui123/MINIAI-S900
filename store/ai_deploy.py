"""Prepare the signed S800 application runtime without a host container daemon."""
from pathlib import Path
import os,sys,stat,io,tarfile,shutil,hashlib,json,subprocess,contextlib
from common import need
from native_map import services
from native_install import Frames
def norm(name):
 while name.startswith('./'):name=name[2:]
 p=Path(name)
 need(not p.is_absolute() and '..' not in p.parts and len(name)<4096,'无效文件名')
 return str(p)
def discard(p):
 if p.is_symlink() or p.is_file():p.unlink()
 elif p.is_dir():shutil.rmtree(p)
def layer(t,root,allow_links=True):
 # Resolve only real directory components, never follow a link created by the archive.
 dirs={root}
 for m in t:
  name=norm(m.name)
  if name=='.':continue
  dest=root/name
  parent=dest.parent
  if parent not in dirs:
   need(parent.resolve()==parent,'压缩包路径跨越链接')
   parent.mkdir(parents=True,exist_ok=True);dirs.add(parent)
  if dest.name.startswith('.wh.'):
   if dest.name=='.wh..wh..opq':
    for child in parent.iterdir():discard(child)
   else:
    prev=dest.name[4:];need(prev not in ('','.','..'),'错误的层记录')
    discard(parent/prev)
   continue
  if dest.is_symlink() or dest.exists() and not (dest.is_dir() and m.isdir()):
   discard(dest);dirs={root}
  if m.isdir():dest.mkdir(exist_ok=True);dirs.add(dest)
  elif m.isreg():
   with dest.open('xb') as fp:shutil.copyfileobj(t.extractfile(m),fp,524288)
   dest.chmod(0o755 if m.mode&0o111 else 0o644)
  elif m.issym() and allow_links:
   dest.symlink_to(m.linkname);dirs={root}
  elif m.islnk() and allow_links:
   a=root/norm(m.linkname);need(a.resolve()==a and a.is_file(),'错误的文件引用')
   os.link(a,dest)
  else:raise ValueError('不支持的镜像文件类型')
UI_APKS=['ui/hidapi-0.15.0-r0.apk', 'ui/libavif-1.4.2-r0.apk', 'ui/libmanette-0.2.13-r0.apk', 'ui/libyuv-0.0.1985-r0.apk', 'ui/webkit2gtk-4.1-2.54.2-r2.apk', 'ui/xdg-dbus-proxy-0.1.9-r0.apk']
def prepare(dest,i):
 root=dest/'files'
 if (root/'ui').exists():
  ui=root/'ui';runtime=root/'runtime';runtime.mkdir()
  src=[root/k for k in UI_APKS]
  need(all(p.is_file() for p in [*src,ui/'desktop.py']),'桌面组件不完整')
  extra=[]
  if i=='s800-tsingpaws':
   import tsingpaws_desktop as desktop
   if desktop.matches(dest):extra=desktop.extra_packages()
  if i=='s800-ai-album':
   from common import sha,canonical
   from native_format import header
   import tsingpaws_desktop as desktop
   with (dest/'signed').open('rb') as f:meta=header(f)[0]
   if sha(canonical(meta))=='bac3e54c931facd51724d7350c815d60a733331b2bdb2bf114cddc30e9430995':
    desktop.check_file(ui/'desktop.py','c434dfa3cdb852ab4c4b102c6b9df3354b279e2c4f7fabab3cfc95ebbd9df52d')
    extra=desktop.extra_packages()
  subprocess.run(['/sbin/apk','--no-network','extract','--destination',str(runtime),*src,*extra],capture_output=True,timeout=120,check=True)
  cmd=['/usr/bin/bwrap','--bind','/','/','--dev','/dev','--overlay-src','/usr','--overlay-src',str(runtime/'usr'),'--ro-overlay','/usr','--',sys.executable,'-IB','-c','import gi;gi.require_version("WebKit2","4.1");from gi.repository import WebKit2;assert WebKit2.get_major_version()==2']
  subprocess.run(cmd,check=True,timeout=30,capture_output=True)
  for p in src:p.unlink()
 if i=='s800-tsingpaws':
  for n in ['picoclaw','picoclaw-launcher']:
   p=root/'bin'/n
   need(p.is_file() and os.access(p,os.X_OK),'缺少 AI 服务程序')
  return
 for k in ('redis','db','web','ml','models','art'):
  src=root/'images'/(k+'.tar')
  d=root/k;d.mkdir()
  with tarfile.open(src,'r:') as t:
   if k in ('art','models'):layer(t,d,False)
   else:
    m=json.load(t.extractfile('manifest.json'))[0]
    config=json.load(t.extractfile(m['Config']))
    need(config['architecture']=='arm64','设备架构不匹配')
    env={s.split('=',1)[0]:s.split('=',1)[1] for s in config['config']['Env']}
    (root/(k+'.json')).write_text(json.dumps(env))
    for member in m['Layers']:
     with tarfile.open(fileobj=t.extractfile(member),mode='r|*',bufsize=524288) as archive:layer(archive,d)
  src.unlink()
 center=root/'art/center/www'
 if center.is_dir():
  www=root/'web/build/www'
  need(www.resolve()==www and www.is_dir(),'相册界面目录异常')
  for name in ('index.html','index.html.gz','index.html.br','ai-center.js','ai-center.css','ai-center.html','ai-nav.js'):
   src=center/name;target=www/name
   need(src.is_file() and not target.is_symlink(),'相册界面资源缺失')
   shutil.copyfile(src,target)
 cfg=json.loads((root/'art/immich.json').read_bytes())
 cfg['machineLearning']['urls']=['http://127.0.0.1:3003']
 (root/'immich.json').write_text(json.dumps(cfg))
def extract(f,dest,i):
 with tarfile.open(fileobj=Frames(f),mode='r|',bufsize=524288) as t:
  for item in t:
   if i=='s800-tsingpaws':need(item.name in ('bin/picoclaw','bin/picoclaw-launcher','ui/desktop.py',*UI_APKS),'未知 AI 组件')
   else:need(item.name in ('ui/desktop.py',*UI_APKS) or item.name in ['images/'+k+'.tar' for k in ('db','web','ml','redis','models','art')],'未知相册组件')
   need(item.isreg() and 0<item.size<=2*1024**3,'文件不符合要求')
   p=dest/item.name;p.parent.mkdir(exist_ok=True)
   with p.open('xb') as fp:shutil.copyfileobj(t.extractfile(item),fp,1048576)
   if i=='s800-tsingpaws' and item.name.startswith('bin/'):p.chmod(0o755)

