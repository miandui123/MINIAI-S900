"""User-scoped binaries and readonly app mounts on the S800 system image."""
import ctypes as ct,io,os,tarfile,ssl,sys,http.client,contextlib,tempfile,shutil,subprocess,fcntl
from native_format import *
from native_map import mapping,services
from pool import vendor,helpers,apk,roots
HOME=Path.home()
ROOT=HOME/'.local/share/miniai-store'
def part(i,d):
 need(is_native(i) and re.fullmatch('[a-f0-9]{64}',d),'软件编号无效')
 return ROOT/i/(d+'.part')
def download(entry,progress=None):
 m,d=entry;p=part(m['id'],d);p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 import store_route
 with (p.parent/'download.lock').open('a') as guard:
  fcntl.flock(guard,fcntl.LOCK_EX)
  need(not p.is_symlink(),'下载目录异常')
  n=p.stat().st_size if p.exists() else 0
  if n>=m['size']:
   try:
    with p.open('rb') as fp:need(verify(fp,d)[0]==m,'包不匹配')
    return p
   except ValueError:p.unlink();n=0
  need(shutil.disk_usage(ROOT).free>m['size']-n+512*1024**2,'存储空间不足')
  with store_route.get('/package/'+d,n,60) as r:
   need(r.status==(206 if n else 200),'下载请求失败，请刷新后重试')
   total=n+int(r.getheader('Content-Length','0'))
   need(m['size']<total<=m['size']+4096,'文件大小不符')
   if n:need(r.getheader('Content-Range')==f'bytes {n}-{total-1}/{total}','下载断点异常')
   with p.open('ab') as out:
    last=-1
    while True:
     pct=n*100//total
     if progress and pct!=last:progress(n,total);last=pct
     if n>=total:break
     b=r.read1(min(65536,total-n));need(b,'网络中断，可点击继续')
     out.write(b);n+=len(b)
  try:
   with p.open('rb') as fp:need(verify(fp,d)[0]==m,'安装清单不匹配')
  except ValueError:p.unlink();raise
  return p
class Frames:
 def __init__(self,f):
  self.f=f;self.buf=b'';self.raw=b'';self.lib=ct.CDLL('libzstd.so.1')
  self.find=self.lib.ZSTD_findFrameCompressedSize
  self.find.argtypes=(ct.c_void_p,ct.c_size_t);self.find.restype=ct.c_size_t
  self.dec=self.lib.ZSTD_decompress
  self.dec.argtypes=(ct.c_void_p,ct.c_size_t,ct.c_void_p,ct.c_size_t);self.dec.restype=ct.c_size_t
  self.out=ct.create_string_buffer(6<<20)
 def read(self,n):
  while len(self.raw)<n:
   if not self.buf:
    self.buf=self.f.read(6<<20)
    if not self.buf:break
   size=self.find(self.buf,len(self.buf))
   if size>len(self.buf):
    self.buf+=self.f.read(6<<20)
    size=self.find(self.buf,len(self.buf))
   need(0<size<=len(self.buf),'压缩帧异常')
   count=self.dec(self.out,len(self.out),self.buf,size)
   need(0<count<=len(self.out),'程序解压失败')
   self.raw+=self.out[:count];self.buf=self.buf[size:]
  b,self.raw=self.raw[:n],self.raw[n:];return b
def extract(f,dest,k):
 seen=set();total=0
 with tarfile.open(fileobj=Frames(f),mode='r|',bufsize=512*1024) as t:
  for item in t:
   n=item.name
   need(n not in seen and (item.isreg() or item.isdir() or item.issym() or item.islnk()) and n==str(Path(n)) and '..' not in Path(n).parts,'安装路径异常')
   if k in vendor:need((n+'/').startswith('opt/'+vendor[k][0]+'/'),'目录不匹配')
   elif k in helpers:need(n=='opt/s800-office/'+helpers[k],'组件路径异常')
   else:need(n.startswith(('usr/lib/','usr/bin/','usr/libexec/','usr/share/')),'应用路径无效')
   total+=item.size;seen.add(n)
   need(total<=6*1024**3 and len(seen)<100000,'应用体积异常')
   if item.issym() and item.linkname.startswith('/'):
    need(k in apk and item.linkname.startswith(('/usr/lib/','/usr/bin/','/usr/share/')),'无效程序链接')
    continue
   t.extract(item,path=dest,filter='data',set_attrs=False)
   if item.isreg():(dest/n).chmod(0o755 if item.mode&0o111 else 0o644)
 need(total>0,'应用为空')
def current(i):
 a=ROOT/i/'active'
 if not a.is_symlink():return None
 name=os.readlink(a);need(re.fullmatch('release-[a-z0-9_]{8}',name),'程序目录异常')
 p=a.parent/name
 need(p.resolve()==p and p.is_dir(),'程序目录无效')
 return p
def meta(i):
 dest=current(i)
 if not dest:return None
 with (dest/'signed').open('rb') as f:m=header(f)[0]
 need(m['id']==i,'应用编号不匹配');return m
def payload79(dest,i):
    # Only the fixed, signed release in the factory template can use the
    # read-only image tree. Updates and uninstall retain the stock journal.
    if dest is None or dest.name!='release-preload1':return dest
    need(i in ('s800-wps','s800-firefox','s800-workbuddy','s800-wechat'),'未知系统应用')
    root=Path('/opt/miniai-preload')/i
    need(root.resolve()==root and root.stat().st_uid==0 and
         (root/'signed').read_bytes()==(dest/'signed').read_bytes(),'预装应用清单不符')
    return root
def wps_tree(dest):
    need(dest is not None,'请先安装 WPS Office')
    tree=payload79(dest,'s800-wps')/'files/opt/s800-office/runtime/opt'
    company=tree/'kingsoft'
    program=company/'wps-office'
    need(tree.resolve()==tree and set(tree.iterdir())=={company} and
         not company.is_symlink() and set(company.iterdir())=={program},'WPS 目录不匹配')
    for name in ('wpsoffice','wps','et','wpp','wpspdf'):
        binary=program/'office6'/name
        need(binary.resolve()==binary and binary.is_file() and os.access(binary,os.X_OK),'缺少 WPS 主程序')
    return tree

def wps_run(dest,probe):
    tree=wps_tree(dest)
    if probe:
        target='/opt/kingsoft/wps-office/office6/wpsoffice'
        cmd=['/usr/bin/bwrap','--unshare-pid','--unshare-ipc','--new-session',
             '--ro-bind','/opt/s800-office/runtime','/','--ro-bind',tree,'/opt',
             '--ro-bind','/opt/s800-office/office-session.pl','/usr/local/bin/office-session.pl',
             '--dev','/dev','--proc','/proc','--chdir','/','--','/usr/bin/stat','-c','%d:%i',target]
        r=subprocess.run(cmd,capture_output=True,timeout=30)
        st=(tree/Path(target).relative_to('/opt')).stat()
        need(r.returncode==0 and r.stdout.strip()==('%d:%d'%(st.st_dev,st.st_ino)).encode(),'WPS 启动环境检测失败')
        return
    need(current('s800-wps')==dest,'程序位置已更新')
    launch=Path(__file__).resolve().with_name('wps_store_launch.py')
    os.execv(sys.executable,[sys.executable,'-IB',str(launch),'wpsoffice'])

def chat_payload(dest,name):
    tree=payload79(dest,'s800-'+name)/'files/opt'/vendor[name][0]
    binary=tree/name
    need(binary.resolve()==binary and binary.is_file() and os.access(binary,os.X_OK),'缺少应用主程序')
    need(set(tree.parent.iterdir())=={tree},'应用目录不匹配')
    return tree.parent

def chat_launch(dest,name,probe):
    # Do not put the desktop launcher inside another user namespace. Resolve the
    # trusted launcher on the host, then bind just this payload in its sandbox.
    import runpy
    BASE=Path('/opt/s800-office')
    IMAGE=BASE/'runtime'
    entry=BASE/'launch.py'
    need(entry.resolve()==entry and entry.stat().st_uid==0 and not entry.stat().st_mode & 0o022,'启动器异常')
    api=runpy.run_path(str(entry))
    app=name
    gui={'wechat':'/opt/wechat/wechat','qq':'/opt/QQ/qq'}[name]
    source=chat_payload(dest,name)
    overlay=['--ro-bind',source,'/opt']
    sandbox_args=api['sandbox_args']
    if probe:
        binary=source/Path(gui).relative_to('/opt')
        cmd=sandbox_args(name)+['--ro-bind',IMAGE,'/',*overlay,'--dev','/dev','--proc','/proc',
                                '--chdir','/','--','/usr/bin/stat','-c','%d:%i',gui]
        proc=subprocess.run(cmd,capture_output=True,timeout=30)
        st=binary.stat()
        need(proc.returncode==0 and proc.stdout.strip()==('%d:%d'%(st.st_dev,st.st_ino)).encode(),
             '启动环境检测失败 '+proc.stderr.decode(errors='replace')[:120])
        return
    need(current('s800-'+name)==dest,'程序位置已更新')
    os.umask(0o077)
    home,run,bus,display,x,x11,qa=api['desktop']()
    fast=BASE/'fast-restore'
    if os.access(fast,os.X_OK) and subprocess.run([fast,name]).returncode==0:return
    private,ours=api['private'],api['ours']
    DESK,RUN,DOCS=api['DESK'],api['RUN'],api['DOCS']
    chat=True
    files=[]
    root=private(home/'.local/share/s800-office')
    profile=private(root/app)
    state=private(run/('s800-'+app))
    if chat:
        import fcntl,importlib.util
        with (state/'launch.lock').open('a+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            record=state/'process'
            try:
                pid,started=map(int,record.read_text().split())
                proc=Path('/proc')/str(pid)
                same=(pid>1 and proc.stat().st_uid==1000 and int((proc/'stat').read_text().split()[21])==started and
                      (proc/'comm').read_text().strip() in ('bwrap','python3','launch.py') and
                      (str(profile).encode() in (proc/'cmdline').read_bytes().split(b'\0') or
                       str(BASE/'launch.py').encode() in (proc/'cmdline').read_bytes().split(b'\0')))
            except (OSError,ValueError,IndexError):same=False
            if same:
                spc=importlib.util.spec_from_file_location('single',BASE/'single.py')
                mod=importlib.util.module_from_spec(spc);spc.loader.exec_module(mod)
                mod.restore(app,pid,display)
                return
            record.write_text(str(os.getpid())+' '+Path('/proc/self/stat').read_text().split()[21])
    for folder in [profile/'.config',profile/'.cache',profile/'.local/share',state/'tmp',state/'run']:
        private(folder)
    for en,cn in zip(('Desktop','Documents','Downloads','Pictures','Videos','Music','Public','Templates'),DOCS):
        p=profile/en
        if not p.exists() and not p.is_symlink():
            try:p.symlink_to(cn)
            except FileExistsError:pass
    userdirs=profile/'.config/user-dirs.dirs'
    if not userdirs.exists() and not userdirs.is_symlink():
        with userdirs.open('x') as f:
            for kind,n in zip(('DESKTOP','DOCUMENTS','DOWNLOAD','PICTURES','VIDEOS','MUSIC','PUBLICSHARE','TEMPLATES'),DOCS):
                f.write('XDG_'+kind+'_DIR="$HOME/'+n+'"\n')
    args=sandbox_args(name)+[
          '--ro-bind',IMAGE,'/',*overlay,'--dev','/dev','--proc','/proc','--ro-bind','/sys','/sys',
          '--tmpfs','/dev/shm','--tmpfs','/run','--bind',state/'run',RUN,'--bind',state/'tmp','/tmp',
          '--ro-bind','/etc/resolv.conf','/etc/resolv.conf','--ro-bind','/usr/share/fonts','/usr/share/fonts/m6',
          '--bind',profile,DESK,'--ro-bind',bus,RUN/'bus','--ro-bind',run/display,RUN/display,
          '--ro-bind',x11,x11,'--ro-bind',IMAGE/'usr/local/bin/xdg-open','/usr/bin/xdg-open']
    env=dict(USER='m6',LOGNAME='m6',HOME=str(DESK),SHELL='/bin/bash',PATH='/usr/local/bin:/usr/bin:/bin',
             LANG='zh_CN.UTF-8',LANGUAGE='zh_CN:zh',TZ='Asia/Shanghai',XDG_RUNTIME_DIR=str(RUN),
             XDG_CURRENT_DESKTOP='XFCE',XDG_SESSION_TYPE='wayland',WAYLAND_DISPLAY=display,
             DBUS_SESSION_BUS_ADDRESS='unix:path='+str(RUN/'bus'),DISPLAY=x,
             BROWSER='/usr/local/bin/xdg-open',GDK_BACKEND='x11',QT_QPA_PLATFORM='xcb',
             QT_X11_NO_MITSHM='1',NO_AT_BRIDGE='1',GTK_IM_MODULE='simple',LIBGL_ALWAYS_SOFTWARE='1')
    for theme in ('S800-Pointer-A','S800-Pointer-B'):
        path=home/'.local/share/icons'/theme
        if path.is_dir() and path.resolve()==path:args.extend(['--ro-bind',path,Path('/usr/share/icons')/theme])
    if re.fullmatch('S800-Pointer-[AB]',os.environ.get('XCURSOR_THEME','')):
        env['XCURSOR_THEME']=os.environ['XCURSOR_THEME']
    if os.environ.get('XCURSOR_SIZE','').isdigit():env['XCURSOR_SIZE']=os.environ['XCURSOR_SIZE']
    for n in DOCS:
        p=home/n
        if p.is_dir() and ours(p):
            args+=['--bind',p,DESK/n]
    if (run/'ibus-r5s').is_socket() and ours(run/'ibus-r5s'):
        args+=['--ro-bind',run/'ibus-r5s',RUN/'ibus-r5s']
        env.update(GTK_IM_MODULE='ibus',QT_IM_MODULE='ibus',IBUS_ADDRESS='unix:path='+str(RUN/'ibus-r5s'),XMODIFIERS='@im=ibus')
    if (run/'pulse/native').is_socket() and ours(run/'pulse/native'):
        args+=['--ro-bind',run/'pulse/native',RUN/'pulse/native']
        env['PULSE_SERVER']='unix:'+str(RUN/'pulse/native')
    if chat and not qa:
        for node in Path('/sys/class/video4linux').glob('video[0-9]*'):
            dev=Path('/dev')/node.name
            if dev.is_char_device() and os.access(dev,os.R_OK|os.W_OK) and '/usb' in str(node.resolve()) and (node/'index').read_text().strip()=='0':
                args+=['--dev-bind',dev,dev]
    options=[]
    if name=='wechat':
        # Use core X11 mouse events for WeChat under XWayland.
        # Keep MIT-SHM enabled for QR code redraws.
        env.update(QT_XCB_NO_XI2_MOUSE='1')
        # Qt's direct IBus address discovery needs a machine-id and daemon PID
        # shared with the desktop. Use the existing session portal in bwrap.
        if env.get('QT_IM_MODULE')=='ibus':
            env.update(IBUS_USE_PORTAL='1',IBUS_ENABLE_SYNC_MODE='0')
    if name=='qq':
        env.update(XDG_SESSION_TYPE='x11',ELECTRON_OZONE_PLATFORM_HINT='x11')
        options=['--ozone-platform=x11','--lang=zh-CN','--disable-gpu']
    args+=['--chdir',DESK,'--',gui,*options,*files]
    if not qa:
        with open(os.devnull,'r+b') as null:
            for fd in (0,1,2):os.dup2(null.fileno(),fd)
    os.execve(args[0],list(map(str,args)),env)

def mounts(dest,k):
 folder=dest/'files'
 if k in vendor:paths=['opt/'+vendor[k][0]]
 elif k in helpers:paths=['opt/s800-office/'+helpers[k]]
 else:
  paths=['usr/lib/libreoffice'] if k=='libreoffice' else []
  for p in folder.rglob('*'):
   if p.is_symlink() or not p.is_file():continue
   n=p.relative_to(folder).as_posix()
   if k=="libreoffice" and n.startswith("usr/lib/libreoffice/"):continue
   target=Path('/')/n
   if target.is_file() and not target.is_symlink():paths.append(n)
 need(paths,'缺少 系统运行环境')
 return paths
def run(i,dest,probe=False):
 need(os.getuid()==1000,'仅限桌面用户')
 if i=='s800-wps':return wps_run(dest,probe)
 if i in ('s800-wechat','s800-qq'):return chat_launch(dest,i[5:],probe)
 if i[5:] in vendor:
  import vendor_store
  return vendor_store.launch(i[5:],payload79(dest,i),probe)
 if i=='s800-firefox':
  # The signed package has a complete application tree. No browser on the host.
  root=payload79(dest,i)/'files/usr/lib/firefox'
  exe=root/'firefox'
  need(root.resolve()==root and exe.resolve()==exe and os.access(exe,os.X_OK),'浏览器程序不完整')
  for name in ('omni.ja','browser/omni.ja','libxul.so','libmozsandbox.so'):
   p=root/name
   need(p.is_file() and p.resolve()==p,'浏览器程序不完整')
  env=dict(os.environ,LD_LIBRARY_PATH=str(root),MOZ_ENABLE_WAYLAND='0',GDK_BACKEND='x11',MOZ_USE_XINPUT2='1',GTK_IM_MODULE='ibus',QT_IM_MODULE='ibus',IBUS_ADDRESS='unix:path='+os.environ['XDG_RUNTIME_DIR']+'/ibus-r5s',XMODIFIERS='@im=ibus')
  if probe:
   r=subprocess.run([str(exe),'--version'],capture_output=True,timeout=15,env=env)
   need(r.returncode==0 and b'Mozilla Firefox ' in r.stdout,'浏览器运行环境检查失败')
   return
  args=sys.argv[3:] if sys.argv[1:3]==['launch',i] else []
  need(all(u.startswith(('https://','http://','file:///')) for u in args),'链接格式不支持')
  os.execve(str(exe),[str(exe),*args],env)
 if i=='s800-chromium':
  base=dest/'files/usr/lib/chromium'
  exe=base/'chromium-launcher.sh'
  need(exe.resolve()==exe and os.access(exe,os.X_OK),'缺少 Chromium 启动器')
  if probe:
   r=subprocess.run([str(exe),'--version'],capture_output=True,timeout=15)
   need(r.returncode==0 and b'Chromium ' in r.stdout,'Chromium 运行环境检测失败')
   return
  os.execv(str(exe),[str(exe),'--no-first-run','--no-default-browser-check','--lang=zh-CN','--ozone-platform=wayland','--enable-wayland-ime','--disable-background-mode'])
 if i in services:
  if probe:
   import ai_deploy
   return ai_deploy.prepare(dest,i)
  import ai_local
  return ai_local.open_app(i,dest)
 k=i[5:];folder=dest/'files';paths=mounts(dest,k)
 args=['--bind','/','/']
 for n in paths:
  src=folder/n;dst=Path('/')/n
  need(src.resolve()==src and dst.resolve()==dst and src.exists() and dst.exists(),'运行环境不完整')
  args.extend(['--ro-bind',str(src),str(dst)])
 fd=os.memfd_create('miniai-app')
 with os.fdopen(fd,'w+b') as fp:
  fp.write(b'\0'.join(os.fsencode(p) for p in args)+b'\0');fp.seek(0)
  cmd=['/usr/bin/bwrap','--args',str(fd),'--']
  if probe:
   check=paths[0]
   r=subprocess.run(cmd+['/bin/stat','-c','%i','/'+check],pass_fds=(fd,),timeout=45,capture_output=True)
   need(r.returncode==0 and r.stdout.strip()==str((folder/check).stat().st_ino).encode(),'运行环境检测失败 '+r.stderr.decode(errors='replace')[:120])
   return
  os.set_inheritable(fd,True)
  os.execv(cmd[0],cmd+mapping[i][1])
def shortcut(m):
 if m['id']=='s800-firefox':
  return ('[Desktop Entry]\nType=Application\nName=Firefox\nIcon=/opt/miniai-store/native-icons/s800-firefox.png\nExec=/usr/bin/python3 -IB /opt/miniai-store/engine.py launch s800-firefox %U\nTerminal=false\nCategories=Network;WebBrowser;\nMimeType=text/html;application/xhtml+xml;x-scheme-handler/http;x-scheme-handler/https;\nX-MINIAI-Managed=s800-firefox\n').encode()
 return ('[Desktop Entry]\nType=Application\nName='+m['name']+'\nIcon=/opt/miniai-store/native-icons/'+m['id']+'.png\nExec=/usr/bin/python3 -IB /opt/miniai-store/engine.py launch '+m['id']+'\nTerminal=false\nCategories=Utility;\nX-MINIAI-Managed='+m['id']+'\n').encode()
def change(i,b,e):
 need(is_native(i) and os.getuid()==1000,'应用不支持')
 root=ROOT/i;root.mkdir(mode=0o700,parents=True,exist_ok=True)
 need(root.resolve()==root,'安装位置无效')
 with e.transaction(i) as tx:
  a=root/'active';old=current(i);link=e.link(i)
  need(not link.is_symlink() and (not link.exists() or old and link.read_bytes()==shortcut(meta(i))),'快捷方式冲突')
  dest=None;newlink=None
  if b is not None:
   need(isinstance(b,Path) and b.is_file(),'请选择原生安装包')
   with b.open('rb') as f:
    m,_,d=verify(f);need(m['id']==i,'包编号不符')
    e.compatible(m)
    if old:need(ver(m['version'])>=ver(meta(i)['version']),'不能覆盖新版本')
    free=shutil.disk_usage(root).free
    if i=='s800-ai-album':need(free>10*1024**3,'相册安装需预留 10 GB')
    need(free>m['size']*2+512*1024**2,'可用空间不足')
    dest=tx.prepare(old,'release-',digest=d)
    f.seek(0);line=header(f)[2];(dest/'signed').write_bytes(line)
    (dest/'files').mkdir()
    if i in services:
     import ai_deploy
     ai_deploy.extract(f,dest/'files',i)
    else:extract(f,dest/'files',i[5:])
   run(i,dest,True);newlink=shortcut(m)
  else:
   need(old,'未安装商店版')
   tx.prepare(old)
  tx.commit(newlink)
