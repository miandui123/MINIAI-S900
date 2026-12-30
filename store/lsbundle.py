"""LocalSend on S800. Only signed binary bundles; no installation hooks."""
import sys
sys.path.insert(0,'/opt/miniai-store')
from common import *
import os,sys,ssl,http.client,shutil,zipfile,io,contextlib,tempfile,runpy,subprocess
ROOT=Path.home()/'.local/share/miniai-store'/LS
ACTIVE=ROOT/'active'
EXE='opt/localsend_app/localsend_app'
LOGO='usr/share/icons/hicolor/256x256/apps/localsend_app.png'
RUNTIME=Path('/opt/s800-workstation/runtime')
LAUNCH=BASE/'engine.py'
def shortcut(keywords):
 return ('[Desktop Entry]\nType=Application\nName=LocalSend 互传（商店版）\nExec=/usr/bin/python3 -IB /opt/miniai-store/engine.py launch '+LS+'\nIcon='+str(ACTIVE/LOGO)+'\nTerminal=false\nCategories=Network;FileTransfer;\nStartupWMClass=Org.localsend.localsend_app\nKeywords='+keywords+'\nX-MINIAI-Managed=localsend-s800\n').encode()
def current():
 if not ACTIVE.is_symlink():return None
 target=os.readlink(ACTIVE)
 need(re.fullmatch('[a-f0-9]{64}-[a-z0-9_]{8}',target),'安装路径无效')
 dest=ROOT/target
 need(dest.resolve()==dest and dest.is_dir(),'安装目录异常')
 return dest
def meta():
 dest=current()
 if dest:
  h=json.loads((dest/'signed.json').read_bytes())
  m=info(h['meta'],h['sig']);need(m['id']==LS,'应用编号不一致');return m
def fetch_bundle(entry,progress=None):
 m,d=entry
 need(m['id']==LS and re.fullmatch('[0-9a-f]{64}',d),'资源编号无效')
 ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
 part=ROOT/(d+'.part')
 import store_route
 import fcntl
 with (ROOT/'download.lock').open('a') as guard:
  fcntl.flock(guard,fcntl.LOCK_EX)
  need(not part.is_symlink(),'临时路径异常')
  n=part.stat().st_size if part.exists() else 0
  if n>=m['size'] and part.exists():
   if n<=LIMIT and sha(part.read_bytes())==d:
    b=part.read_bytes();part.unlink();need(unpack(b)[0]==m,'清单不一致');return b
   part.unlink();n=0
  with store_route.get('/package/'+d,n,60) as r:
   need(r.status==(206 if n else 200),'下载请求失败，请刷新后重试')
   total=n+int(r.getheader('Content-Length','0'))
   need(m['size']<total<=min(LIMIT,m['size']+4096),'下载大小不符')
   if n:need(r.getheader('Content-Range')==f'bytes {n}-{total-1}/{total}','断点不符')
   with part.open('ab') as out:
    if progress:progress(n,total)
    while n<total:
     buf=r.read(min(524288,total-n));need(buf,'下载中断，点击重试可继续')
     out.write(buf);n+=len(buf)
     if progress:progress(n,total)
  b=part.read_bytes()
  if sha(b)!=d or unpack(b)[0]!=m:
   part.unlink();raise ValueError('安装包完整性校验失败')
  part.unlink();return b
def materialize(dest,b,check=False):
 m,sig,body=unpack(b);need(m['id']==LS,'包类型不匹配')
 def write(name,raw):
  p=dest/name
  if check:need(p.resolve()==p and p.read_bytes()==raw,'安装内容发生变化，请修复')
  else:
   p.parent.mkdir(parents=True,exist_ok=True)
   with p.open('xb') as f:f.write(raw)
   p.chmod(0o755 if name==EXE else 0o644)
 with zipfile.ZipFile(io.BytesIO(body)) as z:
  files=z.infolist()
  need(1<len(files)<=200 and sum(f.file_size for f in files)<=160*1024**2,'解压大小异常')
  for f in files:
   n=f.filename
   need(not f.is_dir() and (n.startswith(('opt/localsend_app/','usr/share/icons/hicolor/')) or n in ('s800.json','usr/share/applications/localsend_app.desktop')) and not any(a in ('','.','..') for a in n.split('/')) and '\\' not in n,'压缩包路径不合法')
   write(n,z.read(f))
 write('signed.json',canonical(dict(meta=m,sig=sig)))
 manifest=json.loads((dest/'s800.json').read_text())
 need(manifest['version']==m['version'] and manifest['keywords'].isprintable(),'清单不符')
 need((dest/LOGO).is_file() and (dest/EXE).read_bytes()[:4]==b'\x7fELF' and os.access(dest/EXE,os.X_OK),'缺少程序或图标')
 return shortcut(manifest['keywords'])
def change(b,e):
 with e.transaction(LS) as tx:
  state=Path(os.environ.get('XDG_RUNTIME_DIR','/run/user/1000'))/'s800-tool-localsend/process'
  if state.exists():
   try:
    pid,ticks=map(int,state.read_text().split())
    proc=Path('/proc')/str(pid)
    running=proc.stat().st_uid==os.getuid() and int((proc/'stat').read_text().split()[21])==ticks and (proc/'comm').read_text().strip() in ('bwrap','app','python3')
   except (OSError,IndexError,ValueError):running=False
   need(not running,'请先在托盘中退出 LocalSend，再操作')
  link=e.link(LS);old=current()
  prev=e.read(link) if link.exists() else None
  if prev:need(old and prev==shortcut(json.loads((old/'s800.json').read_text())['keywords']),'商店快捷方式有冲突')
  need(not link.is_symlink(),'应用快捷方式异常')
  dest=None;newlink=None
  if b is None:
   need(old,'未安装');tx.prepare(old)
  else:
   need(b.startswith(MAGIC),'无效包')
   m=unpack(b)[0];e.compatible(m)
   if old:need(ver(m['version'])>=ver(meta()['version']),'不能降级')
   need((RUNTIME/'lib/ld-linux-aarch64.so.1').is_file() and (RUNTIME/'opt').is_dir() and os.access('/usr/bin/bwrap',os.X_OK) and Path('/opt/s800-workstation/app').is_file(),'缺少 系统运行环境')
   ROOT.mkdir(parents=True,exist_ok=True)
   need(shutil.disk_usage(ROOT).free>300*1024**2,'空间不足')
   dest=tx.prepare(old,sha(b)+'-',digest=sha(b))
  if dest:
   newlink=materialize(dest,b);e.atomic(dest/'payload.miniapp',b)
   test=subprocess.run([sys.executable,'-IB',str(BASE/'lsbundle.py'),'probe',str(dest)],capture_output=True,timeout=25)
   need(test.returncode==0 and b'not found' not in test.stdout,'依赖自检失败，请检查 系统运行环境')
  tx.commit(newlink)
def execute(dest,probe=False):
 need(os.getuid()==1000,'请使用 m6 桌面账户')
 os.umask(0o077)
 # Use the same read-only system libraries as the preinstalled app.
 cwd='/opt/localsend_app'
 args=['/usr/bin/bwrap','--new-session','--unshare-pid','--unshare-ipc','--ro-bind',RUNTIME,'/','--proc','/proc','--dev','/dev','--ro-bind',dest/'opt','/opt']
 env=dict(PATH='/usr/local/bin:/usr/bin:/bin',LD_LIBRARY_PATH=cwd+'/lib',LANG='zh_CN.UTF-8')
 if probe:
  args+=['--unshare-net','--chdir',cwd,'--','/lib/ld-linux-aarch64.so.1','--list',cwd+'/localsend_app']
 else:
  package=(dest/'payload.miniapp').read_bytes()
  need(sha(package)==dest.name.split('-')[0],'需修复安装包')
  materialize(dest,package,True)
  ws=runpy.run_path('/opt/s800-workstation/app')
  home,run,bus,disp,x,x11,qa=ws['bridge']['desktop']()
  private=ws['private'];desk=ws['desk'];rdir=ws['rdir']
  state=private(run/'s800-tool-localsend')
  profile=private(private(home/'.local/share/s800-workstation')/'localsend')
  if ws['existing'](state,profile,disp,'org.localsend.localsend_app'):return
  ws['settings'](profile)
  args+=['--ro-bind','/sys','/sys','--tmpfs','/dev/shm','--tmpfs','/run','--bind',private(state/'run'),rdir,'--bind',private(state/'tmp'),'/tmp','--ro-bind','/etc/resolv.conf','/etc/resolv.conf','--ro-bind','/usr/share/fonts','/usr/share/fonts/m6','--bind',profile,desk,'--ro-bind',bus,rdir/'bus','--ro-bind',x11,x11,'--ro-bind',RUNTIME/'usr/local/bin/xdg-open','/usr/bin/xdg-open']
  if qa:args+=['--unshare-net']
  for n in ws['bridge']['DOCS']:
   if n not in ('桌面','公共','模板') and (home/n).is_dir() and ws['ours'](home/n):args+=['--bind',home/n,desk/n]
  env.update(USER='m6',LOGNAME='m6',HOME=str(desk),SHELL='/bin/bash',LANGUAGE='zh_CN:zh',TZ='Asia/Shanghai',XDG_RUNTIME_DIR=str(rdir),XDG_CURRENT_DESKTOP='XFCE',XDG_SESSION_TYPE='x11',DBUS_SESSION_BUS_ADDRESS='unix:path='+str(rdir/'bus'),DISPLAY=x,BROWSER='/usr/local/bin/xdg-open',GDK_BACKEND='x11',NO_AT_BRIDGE='1',GTK_IM_MODULE='simple',LIBGL_ALWAYS_SOFTWARE='1',LP_NUM_THREADS='2')
  args+=['--chdir',cwd,'--',cwd+'/localsend_app']
 os.execve(args[0],list(map(str,args)),env)
if __name__=='__main__' and sys.argv[1]=='probe':execute(Path(sys.argv[2]),True)


