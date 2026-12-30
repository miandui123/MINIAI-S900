import sys,os,time,signal,threading,subprocess as sp,socket,struct,fcntl
from pathlib import Path
sys.path[:0]=['/opt/miniai-store','/opt/tsingpaws-m6']
import ai_local as ai, engine as engine,tsingpaws_desktop as td
from environment import settings,BASE,DATA,ALBUM,ROOT,PICO,WORK
assert os.getuid()==1000 and Path.home()==Path('/home/m6')
os.umask(0o077)
end=threading.Event()
for sig in (signal.SIGINT,signal.SIGTERM):
    signal.signal(sig,lambda *_:end.set())
def run(i):
    while not end.is_set():
        try:
            dest=engine.ni.current(i)
            if dest is None or (BASE/'updating').exists():
                end.wait(3);continue
            if not ai.running(ai.data(i)):
                # Avoid racing the signed store's stop, switch and delete operations.
                with (engine.DATA/'lock').open('a') as gate:
                    try:fcntl.flock(gate,fcntl.LOCK_SH|fcntl.LOCK_NB)
                    except BlockingIOError:
                        end.wait(1);continue
                    if end.is_set() or dest!=engine.ni.current(i):continue
                    if i==ai.ALBUM and engine.ni.meta(i)['version']!='1.2.0':
                        raise ValueError('unqualified album release')
                    if i==ai.ALBUM:
                        from common import sha,canonical
                        if sha(canonical(engine.ni.meta(i)))!='bac3e54c931facd51724d7350c815d60a733331b2bdb2bf114cddc30e9430995':raise ValueError('album release')
                    start_app(i,dest)
            end.wait(3)
        except Exception as exc:
            print('service',i,type(exc).__name__)
            end.wait(25)
def start_app(i,dest):
    if i==ai.PAWS:
        td.bin_dir(dest)  # start_service verifies both release executables before launch
    else:td.check_file(dest/'files/ui/desktop.py','c434dfa3cdb852ab4c4b102c6b9df3354b279e2c4f7fabab3cfc95ebbd9df52d')
    print('start',i)
    ai.start(i,dest)
    print('ready',i)
def verify():
    # The UI passes an already-connected loopback socket. Only this namespace
    # can compare the listener's accepted descriptor with the launcher's PID.
    path=DATA/'proof.sock'
    if path.exists():
        if not path.is_socket():raise RuntimeError('unexpected proof path')
        path.unlink()
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
        listener.bind(str(path));os.chmod(path,0o600);listener.listen(4);listener.settimeout(1)
        while not end.is_set():
            try:client,_=listener.accept()
            except TimeoutError:continue
            with client:
                try:
                    client.settimeout(1)
                    if struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]!=os.getuid():continue
                    b,fds,flags,_=socket.recv_fds(client,1,1,flags=socket.MSG_CMSG_CLOEXEC)
                    if len(fds)!=1:continue
                    with socket.socket(fileno=fds[0]) as sock:
                        if b!=b'P' or sock.family!=socket.AF_INET:continue
                        exe=td.bin_dir(engine.ni.current(ai.PAWS))/'picoclaw-launcher'
                        ns=td.read_private_json(DATA/'desktop-instance.json')['pid-namespace']
                        for _ in range(22):
                            if td.owned_by_launcher(sock,exe,ns):
                                client.sendall(b'Y');break
                            time.sleep(.04)
                except Exception:pass
    path.unlink(missing_ok=True)
def thread(fn,*args):
    t=threading.Thread(target=fn,args=args,daemon=True);t.start();return t
def stopchild(p):
    if p is None or p.poll() is not None:return
    p.terminate()
    try:p.wait(6)
    except sp.TimeoutExpired:p.kill();p.wait()
def files():
    root=Path.home()/'TsingPaws 文件'
    if root.resolve()!=root:raise ValueError('Unexpected files root')
    root.mkdir(mode=0o700,exist_ok=True)
    path=DATA/'dufs.sock'
    while not end.is_set():
        if path.is_socket():path.unlink()
        if path.exists():return
        if engine.ni.current(ai.PAWS) is None:end.wait(5);continue
        p=sp.Popen(['/usr/bin/dufs','-b',str(path),'--allow-upload','--allow-delete','--allow-search',
            '--allow-archive','--allow-hash','--log-format','',str(root)],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        while p.poll() is None and not end.wait(1):
            if engine.ni.current(ai.PAWS) is None:break
        stopchild(p)
        if path.is_socket():path.unlink()
        end.wait(3)
def timers():
    plans=(('poll_mcp.sh',30),('tmeet_reminder_watch.sh',5))
    seen={};last=-1
    while not end.wait(5):
        slot=int(time.time()//60)
        if slot==last:continue
        last=slot
        cron=DATA/'meeting.cron'
        try:
            if not cron.is_file() or cron.is_symlink() or cron.stat().st_size>65536:continue
            rows=cron.read_text().splitlines()
            if '# BEGIN TSINGPAW TENCENT MEETING SUMMARY' not in rows:continue
            dest=engine.ni.current(ai.PAWS)
            if dest is None:continue
            for name,interval in plans:
                if slot%interval:continue
                if name in seen and seen[name].poll() is None:continue
                for src in ('skills','builtin-skills'):
                    f=WORK/src/'tencent-meeting-mcp/scripts/automation'/name
                    if not f.is_file() or f.resolve()!=f:continue
                    prefix=f'*/{interval} * * * * PICOCLAW_HOME={PICO} sh {f} '
                    if any(l.startswith(prefix) for l in rows):
                        seen[name]=sp.Popen(['/bin/sh',str(f)],env=settings(dest),cwd=DATA,
                            stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
                        break
        except Exception as exc:print('timer',type(exc).__name__)
    for p in seen.values():stopchild(p)
def media():
    # Run the signed AI Center bridge once, including while the GTK window is closed.
    p=None
    while not end.is_set():
        try:
            a=engine.ni.current(ai.ALBUM)
            if not a or not (ALBUM/'ready').exists() or not ai.running(ALBUM) or not ai.check(2283,'/api/server/ping'):
                stopchild(p);p=None;end.wait(3);continue
            if p is None or p.poll() is not None:
                center=a/'files/art/center'
                td.check_file(center/'ai_bridge.py','3560431327c883705b83ee90a79122e54cd24332264e97898739eb0a63ae4d0a')
                p=sp.Popen([sys.executable,'-IBu',str(ROOT/'media.py'),str(center)],stdin=sp.DEVNULL)
        except Exception as exc:print('media service',type(exc).__name__)
        end.wait(5)
    stopchild(p)
def main():
    os.environ['M6_SERVICE_MANAGER']='1'
    guard=(BASE/'manager.lock').open('a')
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    (BASE/'stopped').unlink(missing_ok=True)
    tasks=[thread(run,ai.ALBUM)]
    if (ROOT/'paws.enabled').exists():tasks.extend([thread(verify),thread(run,ai.PAWS)])
    tasks.extend([thread(files),thread(timers),thread(media)])
    while not end.wait(1):
        if (ROOT/'stopping').exists():break
        for t in tasks:
            if not t.is_alive():raise RuntimeError('worker exited')
    end.set()
    stops=[thread(ai.stop,ai.ALBUM)]
    if (ROOT/'paws.enabled').exists():stops.append(thread(ai.stop,ai.PAWS))
    for t in stops:t.join(36)
    (BASE/'stopped').touch()
if __name__=='__main__':main()
