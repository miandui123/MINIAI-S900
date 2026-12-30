import os,sys,json,subprocess as sp,socket,time,secrets,asyncio,fcntl,http.client,re,signal
from pathlib import Path
PAWS='s800-tsingpaws'
ALBUM='s800-ai-album'
HOST='127.0.0.1'
SCRIPT=str(Path(__file__).resolve())
def data(i):
 assert i in [PAWS,ALBUM] and os.getuid()==1000
 d=Path.home()/'.local/share/miniai-services'/i[5:]
 d.mkdir(exist_ok=True,parents=True,mode=0o700)
 if d.resolve()!=d:raise ValueError('应用目录异常')
 return d
def running(d):
 with (d/'lock').open('a') as f:
  try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return True
  return False
def stop(i):
 if i in (PAWS,ALBUM) and os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
  # Store shortcuts have vendor IDs, distinct from the D-Bus application ID.
  from gi.repository import Gio,GLib
  name='cn.tsingwin.TsingPaws' if i==PAWS else 'cn.tsingwin.AIAlbum'
  bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
  if bus.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','NameHasOwner',GLib.Variant('(s)',(name,)),None,Gio.DBusCallFlags.NONE,3000,None).unpack()[0]:
   bus.call_sync(name,'/'+name.replace('.','/'),'org.freedesktop.Application','ActivateAction',GLib.Variant('(sava{sv})',('quit',[],{})),None,Gio.DBusCallFlags.NO_AUTO_START,3000,None)
 d=data(i)
 if running(d):
  (d/'stop').touch()
  for _ in range(400):
   if not running(d):return
   time.sleep(.1)
  raise RuntimeError('服务仍在停止，请稍后重试')
def check(port,path='/'):
 try:
  h=http.client.HTTPConnection(HOST,port,timeout=2);h.request('GET',path)
  r=h.getresponse();r.read();ok=r.status in (200,302,307,303);h.close();return ok
 except Exception:return False
def start(i,dest):
 d=data(i);port=18800 if i==PAWS else 2283
 if not running(d) and not (Path('/opt/tsingpaws-m6/managed').exists() and dest.parent.name==i and not os.environ.get('M6_SERVICE_MANAGER')):
  with (d/'boot.log').open('ab') as out:
   sp.Popen([sys.executable,'-IB',SCRIPT,'boot',i,str(dest)],cwd=d,stdin=sp.DEVNULL,stdout=out,stderr=sp.STDOUT,start_new_session=True,umask=0o077)
 for n in range(600):
  if running(d) and (d/'ready').exists() and check(port,'/' if i==PAWS else '/api/server/ping'):return 'http://127.0.0.1:'+str(port)+'/'
  if n>42 and not running(d):break
  time.sleep(.25)
 raise RuntimeError('服务未启动，请检查本机存储空间和应用日志')
def dialog(title,body):
 import gi
 gi.require_version('Gtk','3.0')
 from gi.repository import Gtk
 win=Gtk.MessageDialog(text=title,buttons=Gtk.ButtonsType.OK)
 win.format_secondary_text(body);win.get_message_area().get_children()[-1].set_selectable(True)
 win.set_keep_above(True);win.run();win.destroy()
def open_app(i,dest):
 if not (running(data(i)) and (data(i)/'ready').exists()):
  import threading,gi
  gi.require_version('Gtk','3.0')
  from gi.repository import Gtk,GLib
  win=Gtk.Window(title='TsingPaws' if i==PAWS else 'AI 相册')
  win.set_position(Gtk.WindowPosition.CENTER);win.set_resizable(False)
  box=Gtk.Box(spacing=14);box.set_border_width(26);win.add(box)
  spinner=Gtk.Spinner();box.add(spinner);spinner.start()
  box.add(Gtk.Label(label='正在启动本机服务，请稍候…'))
  result=[]
  def worker():
   try:result.append(start(i,dest))
   except Exception as exc:result.append(exc)
   GLib.idle_add(win.destroy)
  win.connect('destroy',lambda *_:Gtk.main_quit())
  win.show_all();threading.Thread(target=worker,daemon=True).start();Gtk.main()
  if not result:return
  if isinstance(result[0],Exception):return dialog('启动失败',str(result[0]))
  url=result[0]
 else:
  try:url=start(i,dest)
  except Exception as e:return dialog('启动失败',str(e))
 ui=dest/'files/ui/desktop.py'
 if i in (PAWS,ALBUM) and ui.is_file():
  # The private Sogou panel is on Xwayland. WebKit/GTK needs absolute
  # caret coordinates here. The real Wayland session and API service stay up.
  display=os.environ.get('DISPLAY') or ':0'
  runtime=Path(os.environ.get('XDG_RUNTIME_DIR','/run/user/1000'))
  m=re.fullmatch(r':([0-9]+)(?:\.0)?',display)
  if m and (Path('/tmp/.X11-unix')/('X'+m[1])).is_socket() and (runtime/'ibus-r5s').is_socket():
   os.environ.update(DISPLAY=display,GDK_BACKEND='x11,wayland',GTK_IM_MODULE='ibus',
                     XMODIFIERS='@im=ibus',IBUS_ADDRESS='unix:path='+str(runtime/'ibus-r5s'),
                     IBUS_ENABLE_SYNC_MODE='1')
  cmd=['/usr/bin/bwrap','--bind','/','/','--dev','/dev','--overlay-src','/usr','--overlay-src',str(dest/'files/runtime/usr'),'--ro-overlay','/usr','--',sys.executable,'-IB',str(ui)]
  if i==PAWS:
   import tsingpaws_desktop as desktop
   if desktop.matches(dest):
    try:return desktop.run_window(cmd,dest)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
     return dialog('无法确认本机 TsingPaws 服务','请检查本机端口和配置文件权限，再重新打开应用。')
  if i==ALBUM and Path('/opt/tsingpaws-m6/album_window.py').is_file():
   from common import canonical,sha
   from native_format import header
   with (dest/'signed').open('rb') as f:meta=header(f)[0]
   if sha(canonical(meta))=='bac3e54c931facd51724d7350c815d60a733331b2bdb2bf114cddc30e9430995':
    cmd[-1:]=['/opt/tsingpaws-m6/album_window.py',str(dest)]
  os.execv(cmd[0],cmd)
 sp.Popen(['/usr/bin/firefox','--new-window',url],start_new_session=True)
 if i==PAWS:
  token=re.search(r'Dashboard token \(this run\):\s+([^\s\x1b]+)',(data(i)/'service.log').open(errors='replace').read(8192))
  if token:dialog('TsingPaws 本机登录','若浏览器提示登录，请复制下方本次启动的令牌。\n\n'+token[1]+'\n\n请勿向他人提供此令牌。')
def launch(i,dest):
 d=data(i);root=dest/'files'
 guard=(d/'lock').open('a')
 try:fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:return
 for name in ['stop','ready']:(d/name).unlink(missing_ok=True)
 with (d/'service.log').open('wb') as out:
  if i==PAWS:
   p=root/'bin'
   env=dict(PATH=str(p)+':/usr/bin:/bin',HOME=str(d),PICOCLAW_HOME=str(d/'.picoclaw'),LANG='zh_CN.UTF-8',TZ='Asia/Shanghai')
   sys.path.insert(0,str(Path(SCRIPT).parent))
   if Path('/opt/tsingpaws-m6/environment.py').is_file() and dest.parent.name==PAWS:
    sys.path.insert(0,'/opt/tsingpaws-m6')
    from environment import settings
    env=settings(dest)
   import tsingpaws_desktop as desktop
   if desktop.matches(dest):
    proc=desktop.start_service(dest,d,env,out)
   else:
    proc=sp.Popen(['bwrap','--bind','/','/','--dev','/dev','--unshare-pid','--die-with-parent','--',str(p/'picoclaw-launcher'),'-console','-lang','zh','-no-browser','-port','18800'],env=env,stdout=out,stderr=sp.STDOUT)
  else:
   sock=socket.socket();sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);sock.bind((HOST,2283))
   proc=sp.Popen(['bwrap','--bind','/','/','--dev','/dev','--unshare-net','--die-with-parent','--',sys.executable,'-IB',SCRIPT,'album',str(root),str(sock.fileno())],pass_fds=(sock.fileno(),),stdout=out,stderr=sp.STDOUT)
   sock.close()
  try:
   while proc.poll() is None:
    if (d/'stop').exists():
     if i==PAWS:proc.terminate()
     proc.wait(timeout=32);break
    if i==PAWS and not (d/'ready').exists() and check(18800):(d/'ready').touch()
    time.sleep(.4)
  finally:
   if proc.poll() is None:proc.kill();proc.wait()
   (d/'ready').unlink(missing_ok=True)
async def relay(r,w):
 try:
  a,b=await asyncio.open_connection(HOST,2283)
  async def pump(reader,writer):
   try:
    while chunk:=await reader.read(65536):
     writer.write(chunk);await writer.drain()
    writer.write_eof()
   except OSError:writer.close()
  try:await asyncio.gather(pump(r,b),pump(a,w))
  finally:b.close()
 except OSError:pass
 finally:w.close()
async def album(root,fd):
 d=Path.cwd();procs=[]
 def folder(s):
  p=d/s;p.mkdir(mode=0o700,exist_ok=True);return p
 def run(k,args,env=None,bind=None,ro=None,cwd='/tmp',once=False):
  ro=dict(ro or {})
  ro[d/'hosts']='/etc/hosts'
  if k=='ml':
   for cpu in ('possible','present','online'):
    name='/sys/devices/system/cpu/'+cpu
    if Path(name).is_file():ro[Path(name)]=name
  e=json.loads((root/(k+'.json')).read_text());e.update(HOME='/tmp',TZ='Asia/Shanghai',MALLOC_ARENA_MAX='2');e.update(env or {})
  for a,b in {**(bind or {}),**(ro or {})}.items():
   if b.startswith('/run/'):continue
   target=root/k/b[1:]
   if not target.exists():
    if target.parent.resolve()!=target.parent or target.is_symlink():raise RuntimeError('unsafe mount')
    target.parent.mkdir(exist_ok=True,parents=True)
    if a.is_dir():target.mkdir()
    else:target.touch()
  cmd=['/usr/bin/bwrap','--die-with-parent','--unshare-pid','--unshare-ipc','--ro-bind',root/k,'/','--proc','/proc','--dev','/dev','--tmpfs','/tmp','--tmpfs','/run','--tmpfs','/dev/shm']
  for a,b in (bind or {}).items():cmd+=['--bind',a,b]
  for a,b in (ro or {}).items():cmd+=['--ro-bind',a,b]
  cmd+=['--chdir',cwd,'--']+args
  if once:return sp.run(cmd,env=e,check=True,stdout=sp.PIPE,timeout=150).stdout
  proc=sp.Popen(cmd,env=e);procs.append(proc);return proc
 def wait(test):
  for _ in range(480):
   if any(p.poll()!=None for p in procs) or (d/'stop').exists():raise RuntimeError('service stopped')
   if test():return
   time.sleep(.25)
  raise RuntimeError('startup timeout')
 try:
  (d/'hosts').write_text('127.0.0.1 localhost\n::1 localhost\n')
  pw=d/'secret'
  if not pw.exists():pw.write_text(secrets.token_hex(24))
  passwd=(root/'db/etc/passwd').read_text()
  if ':1000:' not in passwd:passwd+='\nm6:x:1000:1000:m6:/tmp:/bin/sh\n'
  (d/'passwd').write_text(passwd)
  pg=dict(bind={folder('database'):'/db'},ro={pw:'/run/dbpw',d/'passwd':'/etc/passwd'},env={'PGPASSWORD':pw.read_text()})
  if not (d/'database/PG_VERSION').exists():
   run('db',['initdb','-D','/db','-U','postgres','--pwfile=/run/dbpw','--auth-host=scram-sha-256','--auth-local=trust','--encoding=UTF8','--locale=C.UTF-8'],once=True,**pg)
  pgstop=d/'database/.stop-local'
  pgstop.unlink(missing_ok=True)
  db=run('db',['sh','-c','postgres "$@" & child=$!; while kill -0 $child 2>/dev/null; do if test -f /db/.stop-local; then kill -INT $child; break; fi; sleep 1; done; wait $child','local-postgres','-D','/db','-k','/tmp','-h',HOST,'-c','shared_preload_libraries=vchord.so','-c','shared_buffers=64MB','-c','max_connections=64','-c','work_mem=2MB','-c','maintenance_work_mem=32MB','-c','max_parallel_workers_per_gather=0'],**pg)
  def dbready():
   try:run('db',['pg_isready','-h',HOST,'-U','postgres','-t','2'],once=True,**pg);return True
   except sp.CalledProcessError:return False
  wait(dbready)
  opts=['-h',HOST,'-U','postgres']
  if not run('db',['psql',*opts,'-d','postgres','-tAc',"SELECT 1 FROM pg_database WHERE datname='immich'"],once=True,**pg).strip():
   run('db',['createdb',*opts,'immich'],once=True,**pg)
  run('redis',['valkey-server','--bind',HOST,'--save','','--appendonly','no','--dir','/tmp'])
  art=root/'art'
  ml={art/n:'/usr/src/immich_ml/'+p for n,p in [('ml-on-demand.py','ml-on-demand.py'),('ml-main.py','main.py'),('ai_status.py','tsingpaws_ai_status.py'),('ort.py','sessions/ort.py')]}
  run('ml',['python','/usr/src/immich_ml/ml-on-demand.py'],dict(MACHINE_LEARNING_MODEL_TTL='60',MACHINE_LEARNING_MODEL_TTL_POLL_S='10',MACHINE_LEARNING_WORKERS='1',MACHINE_LEARNING_REQUEST_THREADS='1',MACHINE_LEARNING_MODEL_INTER_OP_THREADS='1',MACHINE_LEARNING_MODEL_INTRA_OP_THREADS='2',MACHINE_LEARNING_MODEL_ARENA='false',MACHINE_LEARNING_CACHE_FOLDER='/cache',MACHINE_LEARNING_ANN='false',TSINGPAWS_LITE_INT8='1',TSINGPAWS_PIN_TEXT='0',HF_HUB_OFFLINE='1',OMP_NUM_THREADS='2'),{root/'models':'/cache'},ml,'/usr/src')
  wait(lambda:check(3003,'/ping'))
  web={root/'immich.json':'/config/immich.json'}
  for p in (art/'branding').rglob('*'):
   target='build/www/'+str(p.relative_to(art/'branding'))
   if p.is_file() and (root/'web'/target).is_file():web[p]='/'+target
  run('web',['start.sh'],dict(DB_HOSTNAME=HOST,DB_DATABASE_NAME='immich',DB_USERNAME='postgres',DB_PASSWORD=pw.read_text(),REDIS_HOSTNAME=HOST,IMMICH_HOST=HOST,IMMICH_PORT='2283',IMMICH_CONFIG_FILE='/config/immich.json',NODE_OPTIONS='--max-old-space-size=512 --max-semi-space-size=4'),{folder('library'):'/data'},web,'/usr/src/app')
  wait(lambda:check(2283,'/api/server/ping'))
  server=await asyncio.start_server(relay,sock=socket.socket(fileno=fd))
  async with server:
   (d/'ready').touch()
   while not (d/'stop').exists() and all(p.poll()==None for p in procs):await asyncio.sleep(.5)
 finally:
  for p in reversed(procs):
   if p.poll()==None:
    if p==db:pgstop.touch()
    else:p.terminate()
    try:p.wait(timeout=12 if p==db else 5)
    except sp.TimeoutExpired:p.kill();p.wait()
if __name__=='__main__':
 os.umask(0o077)
 if sys.argv[1]=='boot':launch(sys.argv[2],Path(sys.argv[3]))
 else:asyncio.run(album(Path(sys.argv[2]),int(sys.argv[3])))

