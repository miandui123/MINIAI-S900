#!/usr/bin/python3 -IB
"""User-session RustDesk on one S900. No service installation or boot change."""
import ctypes as C
import fcntl, hashlib, contextlib
from pathlib import Path as P
import os, sys, time, subprocess as sp, json, tomllib, signal, re, stat
os.umask(0o077)
assert os.geteuid()==1000 and os.uname().nodename=='@LEGACY_HOST@'
home=P.home()
runtime=P(os.environ['XDG_RUNTIME_DIR'])
assert home==P('/home/m6') and runtime==P('/run/user/1000')
def own(d):
 assert d.resolve()==d and not d.is_symlink()
 d.mkdir(0o700,exist_ok=True,parents=True)
 assert d.is_dir() and d.stat().st_uid==1000 and not d.stat().st_mode&0o077
 return d
root=own(runtime/'miniai-rustdesk')
base=own(home/'.local/share/s800-workstation')
prof=own(base/'rustdesk')
cfg=own(prof/'.config/rustdesk')
cfgfile=cfg/'RustDesk2.toml'
mainconf=cfg/'RustDesk.toml'
image=P('/opt/s800-workstation/runtime')
sys.path.insert(0,'/opt/miniai-store')
import engine as e
rd='s800-rustdesk'
release=e.ni.current(rd)
assert release and e.ni.meta(rd)['name']=='RustDesk'
tree=release/'files/opt/s800-workstation/runtime/usr/share/rustdesk'
assert tree.resolve()==tree and (tree/'rustdesk').is_file()
rdpath='/usr/share/rustdesk'
def iso(name):
 global work,auth,tmp,run,logs
 work=own(root/name)
 auth=work/'xauth'
 tmp=own(work/'tmp')
 run=own(work/'run')
 logs=own(work/'log')
def spawn(cmd,name,env=None,wd=None):
 with (logs/(name+'.log')).open('ab') as f:
  p=sp.Popen(cmd,cwd=wd or work,env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT,start_new_session=True,close_fds=True)
 (work/(name+'.pid')).write_text(str(p.pid))
 return p
def xenv(num):
 return dict(PATH='/usr/bin:/bin',LANG='C.UTF-8',USER='m6',LOGNAME='m6',HOME=str(work),XDG_RUNTIME_DIR=str(work),DISPLAY=':'+str(num),XAUTHORITY=str(auth),GDK_BACKEND='x11',NO_AT_BRIDGE='1')
def xvfb(num,width=1280,height=800):
 import secrets
 sock=P('/tmp/.X11-unix')/('X'+str(num))
 assert 50<=num<=99 and not sock.exists() and not P(f'/tmp/.X{num}-lock').exists()
 env=xenv(num)
 sp.run(['xauth','-f',str(auth),'-q'],input=('add :'+str(num)+' . '+secrets.token_hex(16)+'\n').encode(),check=True,env=env,stderr=sp.PIPE)
 p=spawn(['Xvfb',':'+str(num),'-noreset','-screen','0',f'{width}x{height}x24','-nolisten','tcp','-auth',str(auth),'-dpi','96'],'xvfb',env)
 for i in range(60):
  if sock.is_socket() and p.poll() is None:break
  time.sleep(.06)
 time.sleep(.35)
 assert sock.is_socket() and p.poll() is None
 return p
def command(num,extra=(),profile=None,net=False):
 d=str(num)
 soc='/tmp/.X11-unix/X'+d
 profile=profile or prof
 assert 50<=num<=99 and auth.is_file() and P(soc).is_socket()
 env=dict(USER='m6',LOGNAME='m6',HOME='/home/m6',SHELL='/bin/bash',PATH='/usr/local/bin:/usr/bin:/bin',LANG='zh_CN.UTF-8',LANGUAGE='zh_CN:zh',TZ='Asia/Shanghai',XDG_RUNTIME_DIR='/run/user/1000',XDG_CURRENT_DESKTOP='XFCE',XDG_SESSION_TYPE='x11',DISPLAY=':'+d,XAUTHORITY='/run/user/1000/.Xauthority',GDK_BACKEND='x11',QT_QPA_PLATFORM='xcb',QT_X11_NO_MITSHM='1',NO_AT_BRIDGE='1',GTK_IM_MODULE='simple',LIBGL_ALWAYS_SOFTWARE='1',LD_LIBRARY_PATH=rdpath+'/lib',LP_NUM_THREADS='2',RUSTDESK_FORCED_DISPLAY_SERVER='x11')
 args=['/usr/bin/bwrap','--new-session','--unshare-pid','--ro-bind',image,'/','--overlay-src',image/'usr/share','--tmp-overlay','/usr/share','--ro-bind',tree,rdpath,'--remount-ro','/usr/share','--proc','/proc','--dev','/dev','--ro-bind','/sys','/sys','--tmpfs','/dev/shm','--tmpfs','/run','--bind',run,'/run/user/1000','--bind',tmp,'/tmp','--ro-bind','/etc/resolv.conf','/etc/resolv.conf','--ro-bind','/usr/share/fonts','/usr/share/fonts/m6','--bind',profile,'/home/m6','--ro-bind',soc,soc,'--ro-bind',auth,env['XAUTHORITY']]
 if not net:args+=['--unshare-net']
 args+=['--chdir',rdpath,'--','/usr/bin/dbus-run-session','--',rdpath+'/rustdesk',*extra]
 return list(map(str,args)),env
iso("bridge")
def displayinfo():
 rows=json.loads(sp.check_output(['/usr/bin/wlr-randr','--json'],timeout=6))
 row=next(d for d in rows if d.get('enabled') and d['name'].startswith('HDMI'))
 size=next(s for s in row['modes'] if s.get('current'))
 return row['name'],size['width'],size['height']
def desktop_forwarder():
 # Only this RustDesk session uses the WayVNC keyboard ordering fix.
 path=P('/opt/miniai-store/rd18-input/wayvnc-dpms86')
 info=path.lstat()
 if (path.resolve()!=path or not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or
     info.st_mode&0o022 or not info.st_mode&0o111 or
     hashlib.sha256(path.read_bytes()).hexdigest()!='7bec6f8542e62b4db876f24d2f8a83a6dbee090793d07fb9ac396e71487257c6'):
  raise RuntimeError("远程输入组件校验失败")
 return str(path)

def bridge(num,output,width,height):
 sock=work/'desktop.sock'
 ctl=work/'control.sock'
 assert not sock.exists() and not ctl.exists()
 env=dict(xenv(num),XDG_RUNTIME_DIR=str(runtime),WAYLAND_DISPLAY=os.environ['WAYLAND_DISPLAY'])
 env.pop('DISPLAY')
 env.pop('XAUTHORITY')
 env.pop('GDK_BACKEND')
 local=work/'wayvnc.conf'
 local.write_text('enable_auth=false\n')
 w=spawn([desktop_forwarder(),'-C',local,'-o',output,'-R','-f','20','-S',ctl,'-u',sock],'bridge',env)
 for i in range(80):
  if sock.is_socket() or w.poll() is not None:break
  time.sleep(.075)
 if not sock.is_socket():raise RuntimeError('wayvnc start failed')
 os.chmod(sock,0o600)
 if ctl.is_socket():os.chmod(ctl,0o600)
 env=xenv(num)
 viewer=['/usr/bin/vncviewer','-AlertOnFatalError=0','-ReconnectOnError=0','-AcceptClipboard=0','-SendClipboard=0','-SendPrimary=0','-AutoSelect=0','-FullColor=1','-RemoteResize=0','-PreferredEncoding=Raw','-SecurityTypes=None','-ShortcutModifiers=Ctrl,Alt,Shift,Super','-geometry',f'{width}x{height}+0+0',str(sock)]
 v=spawn(viewer,'viewer',env)
 return w,v
def windows(d,X,wroot):
 L=C.c_ulong
 rc,pa,ws,n=L(),L(),C.POINTER(L)(),C.c_uint()
 assert X.XQueryTree(d,wroot,C.byref(rc),C.byref(pa),C.byref(ws),C.byref(n))
 out=[]
 try:
  for i in range(n.value):
   w=ws[i];coords=[C.c_int() for z in range(6)]
   if X.XGetGeometry(d,L(w),C.byref(rc),*[C.byref(x) for x in coords]):
    x,y,width,height,_,_=[v.value for v in coords]
    if width<20 or height<20:continue
    pid=C.c_ulong()
    t=C.c_void_p()
    name=''
    if X.XFetchName(d,L(w),C.byref(t)) and t.value:
     name=C.string_at(t).decode('utf8','replace')[:58]
     X.XFree(t)
    out.append((w,x,y,width,height,name))
 finally:
  if ws:X.XFree(ws)
 return out
def fit(width,height):
 for _ in range(60):
  wins=windows(d,X,wroot)
  ready=[row for row in wins if row[5].endswith(' - TigerVNC') and row[3]>100 and row[4]>100]
  if len(ready)==1:break
  time.sleep(.09)
 if len(ready)!=1:raise RuntimeError("no mirror window")
 w=ready[0][0]
 X.XMoveResizeWindow(d,C.c_ulong(w),0,0,width,height)
 X.XSetInputFocus(d,C.c_ulong(w),2,0)
 X.XSync(d,0)
 time.sleep(.35)
 row=next((row for row in windows(d,X,wroot) if row[0]==w),None)
 assert row and row[1:5]==(0,0,width,height)
 return w

NUMBER=87
CONFIG=prof/'.config/s900-remote.json'
HERE=P(__file__).resolve()
XSOCK=P('/tmp/.X11-unix/X87')
def checked(path):
 st=path.lstat()
 if not (path.resolve()==path and stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1 and not st.st_mode&0o077):
  raise RuntimeError("配置权限异常")
 return path.read_bytes()

def ready_config():
 opts=tomllib.loads(checked(cfgfile).decode())['options']
 main=tomllib.loads(checked(mainconf).decode())
 settings=json.loads(checked(CONFIG))
 if not (re.fullmatch('[0-9]{6,15}',settings['id']) and main.get('password') and main.get('enc_id') and
     hashlib.sha256(main['enc_id'].encode()).hexdigest()==settings['identity'] and
     opts.get('approve-mode')=='password' and opts.get('verification-method')=='use-permanent-password' and
     opts.get('direct-server')=='N' and opts.get('enable-lan-discovery')=='N' and not opts.get('stop-service') and
     all(opts.get(k) and hashlib.sha256(opts[k].encode()).hexdigest()==sig for k,sig in settings['network'].items()) and
     len(settings['network'])==4 and (release.parent/'.committed').read_text()==settings['package']):
  raise RuntimeError("请核对 RustDesk 配置和版本")
 return settings['id']

def size_window():
 global d,wroot,X
 # Use a separate process so the control window stays on the physical output.
 os.environ.update(xenv(NUMBER))
 X=C.CDLL('libX11.so.6')
 X.XOpenDisplay.restype=C.c_void_p
 d=C.c_void_p(X.XOpenDisplay(None))
 if not d.value:raise RuntimeError("显示通道未就绪")
 try:
  wroot=X.XDefaultRootWindow(d)
  _,width,height=displayinfo_wayland
  fit(width,height)
 finally:X.XCloseDisplay(d)

def proc(name):
 try:
  pid=int(checked(work/(name+'.pid')))
  if pid<=1:return
  p=P('/proc')/str(pid)
  if p.stat().st_uid!=1000 or (p/'stat').read_text().split()[2]=='Z':return
  kinds={'xvfb':('Xvfb',str(auth),':87'),'bridge':('wayvnc-dpms86',str(work/'desktop.sock'),'-u'),
         'viewer':('vncviewer',str(work/'desktop.sock')),'server':('bwrap',str(tmp),'--server',str(prof))}
  comm,*args=kinds[name]
  if (p/'comm').read_text().strip()!=comm:return
  if name=='bridge' and not (p/'exe').samefile(desktop_forwarder()):return
  line=(p/'cmdline').read_bytes().split(b'\0')
  if all(os.fsencode(a) in line for a in args):return pid
 except (OSError,ValueError,KeyError,IndexError,RuntimeError):return

def rust_server():
 if not proc('server'):return
 for p in P('/proc').glob('[0-9]*'):
  try:
   if p.stat().st_uid!=1000 or (p/'comm').read_text().strip()!='rustdesk':continue
   if (p/'cmdline').read_bytes().split(b'\0')[1]!=b'--server':continue
   if (p/'root/tmp').samefile(tmp) and b'DISPLAY=:87' in (p/'environ').read_bytes().split(b'\0'):
    return int(p.name)
  except (OSError,IndexError):pass

def alive():
 return bool(all(proc(n) for n in ('xvfb','bridge','viewer','server')) and
             (tmp/'RustDesk-1000/ipc').is_socket() and (work/'desktop.sock').is_socket() and rust_server())

@contextlib.contextmanager
def locked():
 with (work/'launch.lock').open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX)
  yield

def end_one(name):
 getter=rust_server if name=='rustdesk' else lambda:proc(name)
 pid=getter()
 if not pid:return
 try:
  handle=os.pidfd_open(pid)
  try:
   if getter()!=pid:return
   signal.pidfd_send_signal(handle,signal.SIGTERM)
  finally:os.close(handle)
 except ProcessLookupError:return
 for _ in range(60):
  if getter()!=pid:return
  time.sleep(.05)
 if getter()==pid:raise RuntimeError('请稍后重试')

def stop():
 for name in ('rustdesk','server','viewer','bridge','xvfb'):
  end_one(name)

def start():
 with locked():
  rid=ready_config()
  if alive():return rid
  if any(proc(k) for k in ('server','bridge','xvfb','viewer')):stop()
  if XSOCK.exists():raise RuntimeError('显示服务占用')
  for p in [work/'desktop.sock',work/'control.sock']:
   if p.is_socket() and p.stat().st_uid==1000 and not p.is_symlink():p.unlink()
  for p in (auth,):
   if p.exists():checked(p);p.unlink()
  output,width,height=displayinfo()
  try:
   xvfb(NUMBER,width,height)
   w,v=bridge(NUMBER,output,width,height)
   sp.run([sys.executable,'-IB',str(HERE),'size'],timeout=12,check=True)
   if w.poll() is not None or v.poll() is not None:raise RuntimeError('画面连接中断')
   cmd,env=command(NUMBER,['--server'],net=True)
   process=spawn(cmd,'server',env)
   for _ in range(65):
    if process.poll() is not None:break
    if alive():return rid
    time.sleep(.15)
   raise RuntimeError("RustDesk 启动失败")
  except Exception:
   stop()
   raise

def gui():
 import gi
 gi.require_version('Gtk','3.0')
 from gi.repository import Gio,GLib,Gtk
 app=Gtk.Application(application_id='local.m6.RustDeskControl',flags=Gio.ApplicationFlags.FLAGS_NONE)
 GLib.set_prgname('local.m6.RustDeskControl')
 def restore():
  gi.require_version('Libxfce4windowing','0.0')
  from gi.repository import Libxfce4windowing as Xfw
  screen=Xfw.Screen.get_default()
  def focus():
   wins=[w for w in screen.get_windows() if w.get_name()=='RustDesk' and
         any(s.lower() in ('rustdesk_18.py','local.m6.rustdeskcontrol') for s in (w.get_class_ids() or []))]
   if len(wins)==1:
    w=wins[0]
    if w.is_minimized():w.set_minimized(False)
    seats=screen.get_seats()
    w.activate(seats[0] if seats else None,Gtk.get_current_event_time())
   return False
  GLib.timeout_add(140,focus)
 def activate(app):
  if app.get_windows():
   w=app.get_windows()[0]
   w.deiconify();w.present();restore()
   return
  w=Gtk.ApplicationWindow(application=app,title='RustDesk')
  w.set_icon_from_file('/opt/miniai-store/native-icons/s800-rustdesk.png')
  w.set_default_size(428,207)
  w.set_resizable(False)
  w.set_position(Gtk.WindowPosition.CENTER)
  w.set_role('rustdesk')
  box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=14)
  box.set_border_width(24);w.add(box)
  title=Gtk.Label(label='RustDesk')
  title.set_xalign(0);box.pack_start(title,False,False,0)
  ident=Gtk.Label();ident.set_selectable(False);ident.set_xalign(0);box.pack_start(ident,False,False,0)
  notice=Gtk.Label();notice.set_xalign(0);box.pack_start(notice,False,False,0)
  row=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=12)
  box.pack_end(row,False,False,0)
  copy=Gtk.Button(label='复制 ID')
  action=Gtk.Button()
  hide=Gtk.Button(label='关闭')
  for item in (copy,action,hide):row.pack_start(item,True,True,0)
  def copied(*a):
   from gi.repository import Gdk
   clipboard=Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
   clipboard.set_text(ready_config(),-1)
   clipboard.store()
  def refresh(text=''):
   try:rid=ready_config()
   except Exception:rid=''
   live=alive()
   title.set_markup('<b>RustDesk     '+('远程访问已开启' if live else '远程访问已停止')+'</b>')
   ident.set_markup('<span size="xx-large" weight="bold">'+GLib.markup_escape_text(rid or '配置待核对')+'</span>')
   notice.set_text(text or ('关闭此窗口后仍可使用固定密码连接' if live else '开启后才可远程连接'))
   action.set_label('停止远程访问' if live else '开启远程访问')
   action.set_sensitive(bool(rid) or live)
   copy.set_sensitive(bool(rid))
  def toggle(*_):
   try:
    if alive():
     with locked():stop()
    else:start()
    refresh()
   except Exception:refresh('请检查显示器、应用版本与网络设置')
  action.connect('clicked',toggle)
  copy.connect('clicked',copied)
  hide.connect('clicked',lambda *_:w.destroy())
  refresh()
  w.show_all();w.present()
 app.connect('activate',activate)
 return app.run([])

if __name__=='__main__':
 if not __debug__ or P('/run/user/1000/display').read_text().strip()!=os.environ.get('WAYLAND_DISPLAY'):raise SystemExit(1)
 mode=sys.argv[1:] or ['ui']
 if mode==['size']:
  displayinfo_wayland=displayinfo()
  size_window()
 elif mode==['check']:
  print(ready_config(),alive())
 elif mode==['stop']:
  with locked():stop()
 elif mode==['start']:print(start())
 elif mode==['ui']:sys.exit(gui())
 else:raise SystemExit(2)
