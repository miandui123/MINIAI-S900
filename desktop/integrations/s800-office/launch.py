#!/usr/bin/python3 -IB
"""S800 launch bridge. No per-user service and no startup process."""
from pathlib import Path
from urllib.parse import urlsplit,unquote
import os,re,sys,subprocess as sp,stat
BASE=Path(__file__).resolve().parent
IMAGE=BASE/'runtime'
DESK=Path('/home/m6')
RUN=Path('/run/user/1000')
DOCS=('桌面','文档','下载','图片','视频','音乐','公共','模板')
NAMES={'wechat':'微信','qq':'QQ','wps':'WPS 文字','et':'WPS 表格','wpp':'WPS 演示','wpspdf':'WPS PDF','wpsoffice':'WPS Office'}
def check(value,why):
    if not value:raise RuntimeError(str(why))
def ours(path):
    return path.resolve()==path and path.stat().st_uid==1000
def private(path):
    check(path.resolve()==path and not path.is_symlink(),'应用目录异常')
    path.mkdir(0o700,exist_ok=True,parents=True)
    check(path.is_dir() and ours(path) and not path.stat().st_mode&0o077,'应用目录权限不正确')
    return path
def desktop():
    check(os.getuid()==os.geteuid()==1000,'请使用桌面账户')
    home=Path.home()
    run=Path(os.environ.get('XDG_RUNTIME_DIR','/'))
    live=home==DESK and run==RUN and BASE==Path('/opt/s800-office')
    qa=(BASE==Path('/opt/s800-office') or (BASE.name=='out' and BASE.parent.parent==Path('/opt') and
        re.fullmatch(r'\.s800-office\.[a-zA-Z0-9]{8}',BASE.parent.name))) and (
        home.parent.parent==Path('/tmp') and re.fullmatch(r's800-qa\.[a-zA-Z0-9]{8}',home.parent.name)
        and home.name=='m6-ui-preview' and run==home/'run' and os.environ.get('WLR_BACKENDS')=='headless')
    check((live or qa) and BASE.stat().st_uid==0 and not BASE.stat().st_mode&0o022,'桌面配置异常')
    check(ours(run) and not run.stat().st_mode&0o077,'会话目录不可用')
    def record(k):
        p=run/k
        check(ours(p) and p.is_file() and p.stat().st_size<1024 and not p.stat().st_mode&0o022,'桌面会话已变更')
        return p.read_text().strip()
    display=record('display')
    check(re.fullmatch('wayland-[0-9]+',display) and (run/display).is_socket() and ours(run/display),'未找到显示器')
    addr=record('bus-address' if qa else 'session-bus')
    check(addr.startswith('unix:path=') and (os.environ.get('DBUS_SESSION_BUS_ADDRESS') or addr).split(',')[0]==addr.split(',')[0],'会话连接已失效')
    bus=Path(unquote(addr.split('=',1)[1].split(',')[0]))
    check(bus.is_socket() and ours(bus),'无法连接会话')
    if qa:
        check(sp.check_output(['/usr/bin/wlr-randr'],timeout=3,env=dict(os.environ,WAYLAND_DISPLAY=display)).startswith(b'HEADLESS-1 '),'无效的测试会话')
        x=record('xdisplay')
        check(x!=':0','测试环境未隔离')
    else:
        x=os.environ.get('DISPLAY') or ':0'
    check(re.fullmatch(r':[0-9]{1,3}(?:\.0)?',x),'兼容显示服务未就绪')
    x11=Path('/tmp/.X11-unix')/('X'+x[1:].split('.')[0])
    check(x11.is_socket() and ours(x11),'兼容显示连接不可用')
    return home,run,bus,display,x,x11,qa
def sandbox_args(name):
    args=['/usr/bin/bwrap','--unshare-pid','--new-session']
    # WeChat's Qt client needs the Xwayland IPC namespace for MIT-SHM.
    # In a separate namespace it draws only the first login frame.
    if name!='wechat':args.append('--unshare-ipc')
    return args
def focus_home46(api,home,run,ticket,rows,view):
    """Use the existing monitor's XWayland remap only for a buried login dialog."""
    api['notify_window'](view)
    if len(rows)!=3 or not view.dialog or not view.parent or view.active:return
    if api['choose'](rows,True)!=view:return
    import time,ctypes as c
    time.sleep(.20)
    def buried():
        if api['current'](home,run,ticket)!=ticket:return False
        latest=api['views'](ticket)
        return (len(latest)==3 and api['choose'](latest,True)==view and
                latest[-1].wid!=view.wid and any(v.wid==view.parent and v.active and v.modal for v in latest))
    if not buried():return
    x=c.CDLL('libX11.so.6')
    ptr,num,word=c.c_void_p,c.c_int,c.c_ulong
    x.XOpenDisplay.restype=ptr
    x.XOpenDisplay.argtypes=[c.c_char_p]
    x.XCloseDisplay.argtypes=[ptr]
    x.XUnmapWindow.argtypes=x.XMapRaised.argtypes=[ptr,word]
    x.XSync.argtypes=[ptr,num]
    display=x.XOpenDisplay(None)
    if not display:return
    try:
        if not buried():return
        x.XUnmapWindow(display,view.wid)
        x.XSync(display,0)
        time.sleep(.06)
        x.XMapRaised(display,view.wid)
        x.XSync(display,0)
    finally:x.XCloseDisplay(display)

def observe_idle47(api,home,run,ticket):
    """Bounded, per-home observer. Never target a document request or a group."""
    import time,signal,fcntl
    state=run/'s800-kingsoft'
    allowed=state/'only-home47'
    owner=' '.join(map(str,ticket[:2])).encode()
    proc=Path('/proc')/str(ticket.process)
    def eligible():
        try:
            if not ours(allowed) or not stat.S_ISREG(allowed.lstat().st_mode) or allowed.read_bytes()!=owner:return False
            if int((proc/'stat').read_text().split()[21])!=ticket.started:return False
            if (proc/'cmdline').read_bytes()!=api['APP'].encode()+b'\0/prometheus\0':return False
            # A supervised document, PDF, spreadsheet or presentation vetoes this whole session.
            for child in Path('/proc').glob('[0-9]*'):
                try:
                    if child.stat().st_uid!=1000:continue
                    values=(child/'stat').read_bytes().split()
                    if len(values)>3 and values[1] in (b'(wps)',b'(wpp)',b'(et)',b'(wpspdf)') and int(values[3])==ticket.supervisor:return False
                except (FileNotFoundError,ProcessLookupError):continue
            return True
        except (ValueError,IndexError,OSError):return False
    # Only the newest verified home may retire itself. Every other living
    # foreground candidate must have been seen and must also be an idle
    # home belonging to this same broker. An older observer can then finish.
    def group():
        if not eligible() or api['current'](home,run,ticket)!=ticket:return None
        if not api['clear_windows']():return None
        members=sorted(api['foreground_candidates'](ticket.supervisor))
        if not 1<=len(members)<=4 or members[-1]!=(ticket.started,ticket.process):return None
        checks=[]
        for start,pid in members:
            item=ticket._replace(process=pid,started=start)
            node=Path('/proc')/str(pid)
            label=state/('observed47-'+str(pid))
            if (not ours(label) or not stat.S_ISREG(label.lstat().st_mode)
                    or label.read_bytes()!=(' '.join(map(str,item))).encode()):return None
            if time.clock_gettime(time.CLOCK_BOOTTIME)-start/os.sysconf('SC_CLK_TCK')<17:return None
            if (node/'cmdline').read_bytes()!=api['APP'].encode()+b'\0/prometheus\0':return None
            if not (node/'exe').samefile(IMAGE/api['APP'][1:]):return None
            if not (node/'ns/pid').samefile(proc/'ns/pid'):return None
            if (node/'wchan').read_text().strip() not in ('futex_wait_queue','futex_wait_queue_me','futex_wait'):return None
            checks.append((start,pid,api['counters'](item)[1:]))
        if not eligible() or api['current'](home,run,ticket)!=ticket:return None
        return checks
    now=time.monotonic
    expires=now()+46
    seen=now()
    while now()<expires:
        time.sleep(.48 if now()-seen<5 else 1.05)
        if not eligible():return
        if now()-seen<16.9:continue
        try:
            before=group()
            if not before:continue
            time.sleep(2.35)
            if group()!=before:continue
            lock=state/'starting'
            if not api['owned'](lock) or not stat.S_ISREG(lock.lstat().st_mode):return
            guard=os.open(lock,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
            try:
                fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
                if not os.path.samestat(lock.lstat(),os.fstat(guard)):return
                fd=os.pidfd_open(ticket.process)
                try:
                    if group()==before and api['clear_windows']():
                        signal.pidfd_send_signal(fd,signal.SIGTERM)
                        return
                finally:os.close(fd)
            finally:os.close(guard)
        except (OSError,ValueError,IndexError,KeyError,sp.SubprocessError):continue

def track_home46(previous,host,birth):
    """Record only a verified home process identity, never client data."""
    import runpy,time,tempfile
    home,run,_,_,x,_,_=desktop()
    if os.environ.get('DISPLAY')!=x:return
    api=runpy.run_path(str(BASE/'wps-recover.py'))
    if api['start']()!=(home,run):return
    state=private(run/'s800-kingsoft')
    limit=time.monotonic()+8.5
    time.sleep(.21)
    while time.monotonic()<limit:
        ticket=api['current'](home,run)
        if ticket and ticket[:2]==(host,birth) and ticket.process!=previous:
            if api['views'](ticket) and api['current'](home,run,ticket)==ticket:
                with tempfile.NamedTemporaryFile(dir=state,delete=False) as f:
                    f.write((' '.join(map(str,ticket))).encode('ascii'))
                tmp=Path(f.name)
                try:os.replace(tmp,state/'seen-home46')
                finally:tmp.unlink(missing_ok=True)
                permit=state/'only-home47'
                if not permit.exists() or permit.read_bytes()!=(' '.join(map(str,ticket[:2]))).encode():return
                proof=state/('observed47-'+str(ticket.process))
                with tempfile.NamedTemporaryFile(dir=state,delete=False) as f:
                    f.write((' '.join(map(str,ticket))).encode('ascii'))
                os.replace(f.name,proof)
                try:observe_idle47(api,home,run,ticket)
                finally:
                    if proof.exists() and proof.read_bytes()==(' '.join(map(str,ticket))).encode('ascii'):
                        proof.unlink(missing_ok=True)
                return
        time.sleep(.17)

def seen_home46(api,run,ticket):
    try:
        marker=run/'s800-kingsoft/seen-home46'
        st=marker.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_size>140 or not ours(marker):return False
        if tuple(map(int,marker.read_bytes().split()))!=tuple(ticket):return False
        if (Path('/proc')/str(ticket.process)/'cmdline').read_bytes()!=api['APP'].encode()+b'\0/prometheus\0':return False
        return api['clear_windows']()
    except (ValueError,KeyError,OSError,AttributeError,sp.SubprocessError):return False

def observe46(name,sources,previous,host,birth):
    if name=='wpsoffice' and not sources:
        try:
            sp.Popen([sys.executable,'-IB',str(Path(__file__).resolve()),'--watch-home46',
                      str(previous),str(host),str(birth)],stdin=sp.DEVNULL,
                     stdout=sp.DEVNULL,stderr=sp.DEVNULL,close_fds=True)
        except OSError:pass

def home_request46(policy,api,home,run,display,host,birth):
    """Called under the existing launch lock. Never replay a file request.
    Old GUI may die while the sandbox broker remains healthy. Resolve its
    replacement once and hand off to the existing broker if none remains.
    """
    import time
    if api['start']()!=(home,run) or os.environ.get('DISPLAY')!=display:
        raise RuntimeError(policy['HELP'])
    def age(t):
        return time.clock_gettime(time.CLOCK_BOOTTIME)-t/os.sysconf('SC_CLK_TCK')
    end=time.monotonic()+9.0
    for attempt in range(2):
        ticket=api['current'](home,run)
        while ticket is None and not attempt and age(birth)<2.5 and time.monotonic()<end:
            time.sleep(.075)
            ticket=api['current'](home,run)
        if not ticket:return False
        if ticket[:2]!=(host,birth):raise RuntimeError(policy['GONE'])
        absent=time.monotonic()
        while api['current'](home,run,ticket)==ticket:
            rows=api['views'](ticket)
            if api['current'](home,run,ticket)!=ticket:break
            if rows:
                view=policy['target'](api,rows)
                if view:
                    focus_home46(api,home,run,ticket,rows,view)
                    return True
                if policy['unresolved'](rows):raise RuntimeError(policy['HELP'])
                return False
            if age(ticket.started)>=9 or time.monotonic()>=end:return False
            if time.monotonic()-absent>=.23 and seen_home46(api,run,ticket):
                if api['current'](home,run,ticket)!=ticket:break
                if not api['views'](ticket):return False
            time.sleep(.075)
    if api['current'](home,run) is None:return False
    raise RuntimeError(policy['GONE'])

def main():
    os.umask(0o077)
    home,run,bus,display,x,x11,qa=desktop()
    tokens=sys.argv[1:]
    check(tokens and tokens[0] in NAMES,'未识别的应用')
    name=tokens[0]
    chat=name in ('wechat','qq')
    check(len(tokens)<=33 and (not chat or len(tokens)==1),'请从程序中选择文件')
    app=name if chat else 'kingsoft'
    gui={'wechat':'/opt/wechat/wechat','qq':'/opt/QQ/qq'}.get(name,'/opt/kingsoft/wps-office/office6/'+name)
    check((IMAGE/gui[1:]).is_file() and (BASE/'release.json').is_file(),'安装文件不完整')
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
          '--ro-bind',IMAGE,'/','--dev','/dev','--proc','/proc','--ro-bind','/sys','/sys',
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
    files=[]
    sources=[]
    mounts={}
    for value in tokens[1:]:
        if value.startswith('file:'):
            u=urlsplit(value)
            check(u.scheme=='file' and not u.netloc,'请先下载文件')
            value=unquote(u.path)
        src=Path(value)
        check(src.is_absolute() and not re.search(r'[\x00-\x1f]',value) and src.is_file(),'文件不可用，或还未复制到本机')
        src=src.resolve(strict=True)
        if any(src.is_relative_to(home/n) for n in DOCS):
            target=DESK/src.relative_to(home)
        elif src.is_relative_to(home) and not src.relative_to(home).parts[0].startswith('.'):
            if src.parent==home:
                target=DESK/src.name
                args+=['--bind' if os.access(src,os.W_OK) else '--ro-bind',src,target]
            else:
                folder=home/src.relative_to(home).parts[0]
                target=DESK/src.relative_to(home)
                mounts[folder]=DESK/folder.name
        elif src.is_relative_to(run/'gvfs') or (not qa and (src.is_relative_to('/media') or src.is_relative_to('/run/media') or src.is_relative_to('/mnt'))):
            folder=src.parent
            target=(RUN/src.relative_to(run) if src.is_relative_to(run) else src)
            mounts[folder]=target.parent
        elif src.is_relative_to('/tmp') or src.is_relative_to(home/'.cache') or src.is_relative_to(root/'wechat') or src.is_relative_to(root/'qq'):
            target=Path('/tmp')/('附件-'+str(len(files)))/src.name
            args+=['--ro-bind',src,target]
        else:raise RuntimeError('请先将文件保存到“文档”或“下载”中')
        files.append(str(target))
        sources.append(src)
    for folder,where in mounts.items():args.extend(['--bind' if os.access(folder,os.W_OK) else '--ro-bind',folder,where])
    if (run/'ibus-r5s').is_socket() and ours(run/'ibus-r5s'):
        args+=['--ro-bind',run/'ibus-r5s',RUN/'ibus-r5s']
        env.update(GTK_IM_MODULE='ibus',QT_IM_MODULE='ibus',IBUS_ADDRESS='unix:path='+str(RUN/'ibus-r5s'),XMODIFIERS='@im=ibus')
    if (run/'pulse/native').is_socket() and ours(run/'pulse/native'):
        args+=['--ro-bind',run/'pulse/native',RUN/'pulse/native']
        env['PULSE_SERVER']='unix:'+str(RUN/'pulse/native')
    if not chat and (run/'gvfs').is_dir() and (run/'gvfs').resolve()==run/'gvfs' and not any(src.is_relative_to(run/'gvfs') for src in mounts):
        args+=['--bind',run/'gvfs',RUN/'gvfs']
    if chat and not qa:
        for node in Path('/sys/class/video4linux').glob('video[0-9]*'):
            dev=Path('/dev')/node.name
            if dev.is_char_device() and os.access(dev,os.R_OK|os.W_OK) and '/usb' in str(node.resolve()) and (node/'index').read_text().strip()=='0':
                args+=['--dev-bind',dev,dev]
    if not chat and not qa and Path('/etc/cups/printers.conf').is_file() and not Path('/run/cups/cups.sock').is_socket():
        sp.run([BASE/'printer','--ensure'],timeout=13,check=False)
    if not chat and not qa and Path('/run/cups').is_dir():
        args+=['--ro-bind','/run/cups','/run/cups']
        env['CUPS_SERVER']='/run/cups/cups.sock'
    if not chat:
        env.update(XDG_SESSION_TYPE='x11',LD_PRELOAD='/usr/lib/aarch64-linux-gnu/libfreetype.so.6:/usr/lib/aarch64-linux-gnu/libm.so.6:/usr/lib/aarch64-linux-gnu/libstdc++.so.6')
        env.pop('WAYLAND_DISPLAY',None)
        import socket,fcntl,time
        with (state/'starting').open('a+') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX)
            permit=state/'only-home47'
            if name!='wpsoffice' or sources:permit.unlink(missing_ok=True)
            pending=state/'broker'
            try:
                pid,mark=map(int,pending.read_text().split())
                proc=Path('/proc')/str(pid)
                wait=(proc.stat().st_uid==1000 and int((proc/'stat').read_text().split()[21])==mark)
            except (OSError,ValueError,IndexError):wait=False
            previous46=0
            if wait:
                import runpy
                policy=runpy.run_path(str(BASE/'wps-requests.py'))
                if name=='wpsoffice' and not sources:
                    api46=runpy.run_path(str(policy['RECOVERY']))
                    if home_request46(policy,api46,home,run,x,pid,mark):return
                    current46=api46['current'](home,run)
                    if current46:previous46=current46.process
                elif policy['request'](home,run,x,pid,mark,name,sources,guard):return
            for _ in range(55 if wait else 1):
                with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
                    sock.settimeout(3)
                    try:sock.connect(str(state/'run/office.sock'))
                    except (FileNotFoundError,ConnectionRefusedError):
                        if wait and proc.exists():time.sleep(.04);continue
                        break
                    sock.sendall(('\0'.join([name,*files])+'\0').encode('utf8'))
                    sock.shutdown(socket.SHUT_WR)
                    response=sock.recv(32)
                    check(response==b'OK','文件不可用，请将文件放到“下载”或“文档”再试')
                    if wait:observe46(name,sources,previous46,pid,mark)
                    return
            pending.write_text(str(os.getpid())+' '+Path('/proc/self/stat').read_text().split()[21])
            if name=='wpsoffice' and not sources:
                import tempfile
                with tempfile.NamedTemporaryFile(dir=state,delete=False) as auth47:
                    auth47.write(pending.read_bytes())
                os.replace(auth47.name,permit)
            observe46(name,sources,0,os.getpid(),int(Path('/proc/self/stat').read_text().split()[21]))
        args+=['--as-pid-1','--ro-bind',BASE/'office-session.pl','/usr/local/bin/office-session.pl']
        gui='/usr/bin/perl'
        files=['/usr/local/bin/office-session.pl',name,*files]
    options=[]
    if name=='qq':
        env.update(XDG_SESSION_TYPE='x11',ELECTRON_OZONE_PLATFORM_HINT='x11')
        options=['--ozone-platform=x11','--lang=zh-CN','--disable-gpu']
    args+=['--chdir',DESK,'--',gui,*options,*files]
    if not qa:
        with open(os.devnull,'r+b') as null:
            for fd in (0,1,2):os.dup2(null.fileno(),fd)
    os.execve(args[0],list(map(str,args)),env)
if __name__=='__main__':
    if len(sys.argv)==5 and sys.argv[1]=='--watch-home46':
        try:track_home46(*map(int,sys.argv[2:]))
        except Exception:pass
        sys.exit(0)
    try:main()
    except Exception as err:
        reason=str(err) if isinstance(err,RuntimeError) else '请检查文件和桌面会话'
        print('S800',reason,file=sys.stderr)
        if os.getuid()==1000:
            try:sp.run(['/usr/bin/notify-send',NAMES.get(sys.argv[1],'应用')+' 无法启动',reason],timeout=3)
            except Exception:pass
        sys.exit(1)
