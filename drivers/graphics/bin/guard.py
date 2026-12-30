#!/usr/bin/python3
"""Start labwc with a conservative boot guard. Root only. No app settings modified."""
import os,sys,time,subprocess as sp,signal,grp,stat
from pathlib import Path
A=Path('/opt/m6-accel')
CFG=A/'active'
BUSY=A/'starting'
REAL=A/'session/bin/labwc'
R=Path('/run/user/1000')
DRM=Path('/sys/class/drm/card0-HDMI-A-1')
def log(*args):
 print('M6 graphics:',*args,flush=True)
def devices():
 for name in ['dma_heap/system','dma_heap/system-uncached','mpp_service']:
  p=Path('/dev')/name
  try:
   st=p.lstat()
   if stat.S_ISCHR(st.st_mode) and st.st_uid==0 and (st.st_mode&0o777)==0o600:
    os.chown(p,0,grp.getgrnam('render').gr_gid)
    os.chmod(p,0o660)
  except (KeyError,OSError) as ex:log(name,str(ex))
def start_cpu():
 os.environ.pop('M6_GRAPHICS',None)
 os.environ.pop('WLR_XWAYLAND',None)
 log('pixman')
 os.execv('/bin/su',['su','-m','-s','/bin/sh','m6','-c','exec /usr/local/libexec/r5s-desktop-user'])
def check():
 for p in Path('/proc').glob('[0-9]*'):
  try:
   if (p/'exe').resolve()!=REAL:continue
   if b'WLR_DRM_DEVICES=/dev/dri/card0' not in (p/'environ').read_bytes().split(b'\0'):continue
   if (DRM/'enabled').read_text().strip()!='enabled':return False
   if not any(f.is_symlink() and os.readlink(f)=='/dev/mali0' for f in (p/'fd').iterdir()):continue
   if not (R/'display').is_file() or not (R/'session-bus').is_file():return False
   if not all((R/name).is_file() for name in ['m6-desktop.child','m6-shell.ready']):return False
   env=dict(os.environ,HOME='/home/m6',USER='m6',XDG_RUNTIME_DIR=str(R),GDK_BACKEND='wayland')
   resp=sp.run(['/bin/su','-m','-s','/bin/sh','m6','-c',
       'export WAYLAND_DISPLAY=$(cat "$XDG_RUNTIME_DIR/display"); wlr-randr'],stdout=sp.PIPE,stderr=sp.DEVNULL,env=env,timeout=3)
   return resp.returncode==0 and b'HDMI-A-1 ' in resp.stdout and b'current' in resp.stdout
  except (OSError,sp.TimeoutExpired):continue
 return False
def main():
 assert os.getuid()==0
 devices()
 if not CFG.is_file() or os.environ.get('R5S_DRM_DEVICE')!='/dev/dri/card0':
  return start_cpu()
 if not all(p.exists() for p in [REAL,Path('/dev/mali0'),Path('/dev/dri/renderD128'),DRM]):
  return start_cpu()
 # Repeated startup before a successful desktop falls back to the packaged renderer.
 CFG.replace(BUSY)
 os.sync()
 os.environ['M6_GRAPHICS']='gles2'
 if (A/'x11-gpu').is_file() and os.access(A/'bin/xwayland-gles',os.X_OK):
    os.environ['WLR_XWAYLAND']=str(A/'bin/xwayland-gles')
 p=sp.Popen(['/bin/su','-m','-s','/bin/sh','m6','-c','exec /usr/local/libexec/r5s-desktop-user'])
 for i in range(60):
  if p.poll()!=None:break
  time.sleep(.5)
  if i>=4 and check():
   log('HDMI and Mali-G610 ready')
   for _ in range(14):
    if p.poll()!=None:break
    time.sleep(.5)
   if p.poll() is None and check():
    if BUSY.is_file():BUSY.replace(CFG)
    print('M6 graphics: startup validated',flush=True)
    ret=p.wait()
    if ret!=0 and CFG.is_file(): CFG.replace(A/'previous-error')
    return ret
   break
 log('GPU desktop unavailable, requesting fresh software session')
 if p.poll() is None:p.terminate()
 return 1
if __name__=='__main__':sys.exit(main())
