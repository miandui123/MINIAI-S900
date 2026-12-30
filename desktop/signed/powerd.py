#!/usr/bin/python3
"""S800 physical desktop power broker. No IP sockets, shell commands or user paths."""
import fcntl
import re
import hashlib
import os
from pathlib import Path
import signal
import socket
import stat
import struct
import subprocess
import time

ROOT = Path('/opt/m6-desktop/system')
APP = ROOT / 'opt/s800-desktop-v11'
ENDPOINT = APP / 'power.sock'
SHELL = ROOT / 'opt/m6-shell/shell.py'
SESSION = ROOT / 'opt/m6-shell/bin/m6-session'
SESSION_SHA = 'c5e49c607a8402d24fcd07ef8ed9a8b726e773706de0399ba652615358751444'
SHELL_SHA = '7f39d07e720be1dc4ceb40b996e0f42f0e1b39b84d95c126badd49c4592c64e3'
UPDATE_SHA = '2f5f24dd5afb579375d1ffab569143cc945cfd05a7a6d5ff67aceb9f56ec04c7'
UID = 1000
PANEL_CMD = b'/usr/bin/python3\0/opt/m6-shell/shell.py\0'
MANAGER_CMD = b'/usr/bin/python3\0/opt/m6-shell/bin/m6-session\0panel\0'
INIT_CMD = b'python3\0-u\0/usr/local/libexec/m6-init.py\0/dev/dri/card0\0'
COMMANDS = {'logout':('/etc/init.d/m6-desktop','restart'),
            'poweroff':('/sbin/poweroff',), 'reboot':('/sbin/reboot',)}
MIN_DELAY = 5
MAX_DELAY = 16


def regular(path, digest):
    info = path.lstat()
    return (stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
            and hashlib.sha256(path.read_bytes()).hexdigest() == digest)


def identity(proc):
    fields = dict(line.split(':', 1) for line in (proc/'status').read_text().splitlines()
                  if line.startswith(('NSpid:', 'PPid:', 'Uid:')))
    return (int(fields['PPid']), tuple(map(int, fields['NSpid'].split())),
            tuple(map(int, fields['Uid'].split())))


def pid_mark(run, name, ns_pid):
    # Runtime files are user-owned. Bound reads and never follow a file symlink or FIFO.
    fd = os.open(run/name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        return (stat.S_ISREG(info.st_mode) and info.st_uid == UID and
                os.read(fd, 32).strip() == str(ns_pid).encode())
    finally:
        os.close(fd)


def same_desktop(pid, uid, gid):
    """Authenticate the kernel peer, its supervisor, PID namespace init and physical display."""
    if uid != UID or gid != UID or pid <= 1:
        return None
    proc = Path('/proc') / str(pid)
    ppid, ns, uids = identity(proc)
    if len(ns) != 2 or uids != (UID,)*4 or (proc/'cmdline').read_bytes() != PANEL_CMD:
        return None
    if not os.path.samefile(proc/'root', ROOT) or not os.path.samefile(proc/'exe', ROOT/'usr/bin/python3'):
        return None
    parent = Path('/proc') / str(ppid)
    init_pid, pns, puids = identity(parent)
    if (len(pns) != 2 or puids != (UID,)*4 or (parent/'cmdline').read_bytes() != MANAGER_CMD
            or not os.path.samefile(parent/'exe', proc/'exe')):
        return None
    init = Path('/proc') / str(init_pid)
    _, ins, iuids = identity(init)
    if (ins != (init_pid,1) or iuids != (0,)*4 or (init/'cmdline').read_bytes() != INIT_CMD
            or not os.path.samefile(proc/'ns/pid', init/'ns/pid')
            or not os.path.samefile(proc/'ns/mnt', init/'ns/mnt')):
        return None
    env = set((proc/'environ').read_bytes().split(b'\0'))
    if not {b'HOME=/home/m6', b'WAYLAND_DISPLAY=wayland-0', b'XDG_SESSION_TYPE=wayland',
            b'XDG_RUNTIME_DIR=/run/user/1000'} <= env:
        return None
    run = proc/'root/run/user/1000'
    if not all(pid_mark(run, name, ns[1]) for name in ('m6-shell.ready','m6-panel.child')):
        return None
    if not regular(SHELL, SHELL_SHA) or not regular(SESSION, SESSION_SHA):
        return None
    start = (proc/'stat').read_text().rsplit(')',1)[1].split()[19]
    return (pid, start, init_pid)


def is_update(verb):
    return re.fullmatch(r'update\.[0-9a-f]{64}',verb) is not None


def available(verb):
    if is_update(verb):
        return (not (ROOT/'opt/m6-accel/starting').exists() and
                regular(APP/'update_apply.py',UPDATE_SHA))
    if verb not in COMMANDS or not os.access(COMMANDS[verb][0], os.X_OK):
        return False
    # During early graphics startup a forced exit would make the guard fall back to software.
    return not (ROOT/'opt/m6-accel/starting').exists()


def dispatch(verb):
    # Executable and every argument are defined here, never by the socket client.
    if is_update(verb):
        if not available(verb):return False
        # No user paths, no package-defined executable. A single lowercase digest binds the confirmation.
        cmd=[str(ROOT/'lib/ld-musl-aarch64.so.1'),'--library-path',
             str(ROOT/'lib')+':'+str(ROOT/'usr/lib'),str(ROOT/'usr/bin/python3'),'-B','-P','-s','-S',
             str(APP/'update_apply.py'),verb.split('.')[1]]
        subprocess.Popen(cmd,start_new_session=True,close_fds=True,shell=False,cwd='/',
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         env={'PYTHONHOME':str(ROOT/'usr'),'LANG':'C','PATH':'/usr/sbin:/usr/bin:/sbin:/bin'})
        return True
    cmd = COMMANDS[verb]
    print('S800 physical desktop confirmed', verb)
    os.sync()
    result = subprocess.run(cmd, shell=False, close_fds=True, stdin=subprocess.DEVNULL,
                            env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin', 'HOME':'/root', 'LANG':'C'},
                            timeout=15, check=False)
    if result.returncode:
        print('S800 command failed', verb, result.returncode)
        return False
    return True


class Broker:
    """The confirmation is single-use, short-lived and tied to one live panel process."""
    def __init__(self, check, execute, clock=time.monotonic):
        self.check, self.execute, self.now = check, execute, clock
        self.pending = None
        self.previous = None
        self.busy_until = 0

    def reply(self, sender, request):
        if not sender:
            return 'DENIED'
        if request == 'HELLO':
            if self.previous is not None and self.previous != sender[2]:
                self.previous = None
                self.busy_until = 0
                return 'WELCOME'
            return 'HELLO'
        if request == 'STATUS':
            return 'READY ' + ' '.join(v for v in COMMANDS if self.check(v))
        now = self.now()
        if now < self.busy_until:
            return 'BUSY'
        parts = request.split(' ')
        if len(parts) != 2:
            return 'INVALID'
        op, value = parts
        if op == 'BEGIN' and (value in COMMANDS or is_update(value)):
            if not self.check(value):
                return 'UNAVAILABLE'
            nonce = os.urandom(24).hex()
            self.pending = (sender, value, nonce, now)
            return 'WAIT ' + nonce
        if op not in ('CANCEL', 'COMMIT') or not self.pending:
            return 'INVALID'
        peer, verb, nonce, when = self.pending
        if peer != sender or nonce != value:
            return 'DENIED'
        self.pending = None
        if op == 'CANCEL':
            return 'CANCELED'
        if not MIN_DELAY <= now - when <= MAX_DELAY or not self.check(verb):
            return 'EXPIRED'
        if self.execute(verb):
            self.busy_until = self.now() + 30
            if verb == 'logout':
                self.previous = sender[2]
            return 'ACCEPTED'
        return 'FAILED'


def exchange(conn, broker):
    conn.settimeout(0.7)
    try:
        creds = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        packet = conn.recv(129)
        if not packet or len(packet) > 128 or not packet.isascii():
            response = 'INVALID'
        else:
            response = broker.reply(same_desktop(*creds), packet.decode('ascii'))
    except (OSError, KeyError, ValueError, IndexError, subprocess.SubprocessError) as exc:
        print('S800 request unavailable', type(exc).__name__)
        response = 'FAILED'
    try:
        conn.sendall(response.encode('ascii'))
    except OSError:
        pass


# Optional short-lived UI frequency hints are on a dedicated socket.
"""Short input hints from the physical S800 compositor. Completely optional.
Never accept a frequency, duration, path or command from a client.
This module is bundled in the existing local service, outside the GUI namespace.
"""
import os, socket, struct, stat, time, threading, select
from pathlib import Path

MOTION_HASH = '8fce69573cc3a42f0ef8d386be012d4352e7052271aedf56611856ea21868077'
LIMIT_FILE = Path('/sys/class/thermal/thermal_zone0/temp')
CPU_BASE = Path('/sys/devices/system/cpu/cpufreq')
GPU_BASE = Path('/sys/class/devfreq/fb000000.gpu')
DMC_BASE = Path('/sys/class/devfreq/dmc')
LEASE_DIR = Path('/tmp/run')

class Moment:
    def __init__(self, name, directory, prior, floor, headroom, group=None, markers=LEASE_DIR):
        self.group = group
        self.old = prior
        self.target = floor
        self.headroom = headroom
        self.marker = markers/('s800-desktop-hint-'+name)
        self.directory = directory
        self.low = directory/('scaling_min_freq' if group else 'min_freq')
        self.until = 0.
        self.live = False
        self.failed = False

    def compatible(self):
        d = self.directory
        if self.group:
            if ((d/'related_cpus').read_text().strip()!=self.group or
                    (d/'scaling_governor').read_text().strip()!='schedutil'):
                return False
            highest = d/'scaling_max_freq'
            choices = d/'scaling_available_frequencies'
        else:
            wanted='dmc_ondemand' if d==DMC_BASE else 'simple_ondemand'
            if (d/'governor').read_text().strip()!=wanted:
                return False
            highest = d/'max_freq'
            choices = d/'available_frequencies'
        if int(highest.read_text())<self.target:
            return False
        return {str(self.target),str(self.old)} <= set(choices.read_text().split())

    def restore(self):
        self.until = 0.
        try:
            if not self.marker.exists():
                self.live = False
                return
            info = self.marker.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
                self.failed = True
                self.live = False
                return
            # If the administrator changed the setting, leave their value alone.
            if int(self.low.read_text())==self.target:
                self.low.write_text(str(self.old)+'\n')
            self.marker.unlink()
            self.live = False
        except (OSError,ValueError):
            self.failed = True
            self.live = False

    def raise_for(self, until):
        if self.failed:
            return
        if self.live:
            self.until = max(self.until, until)
            return
        try:
            if int(self.low.read_text())!=self.old or not self.compatible():
                return
            # Volatile, root-owned crash recovery marker. No flash writes.
            fd=os.open(self.marker,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            os.close(fd)
            self.live = True
            self.low.write_text(str(self.target)+'\n')
            self.until = until
        except (OSError,ValueError):
            if self.live:self.restore()
            self.failed = True

class Pulse:
    def __init__(self, settings=None, thermal=LIMIT_FILE):
        self.limits = settings if settings is not None else (
            Moment('4',CPU_BASE/'policy4',1008000,2016000,.34,'4 5'),
            Moment('6',CPU_BASE/'policy6',408000,2016000,.34,'6 7'),
            Moment('g',GPU_BASE,300000000,700000000,.34),
            Moment('m',DMC_BASE,534000000,1320000000,.34))
        self.thermal = thermal
        self.first = None
        self.pause_until = 0.
        self.last = {}
        self.cool = False

    def expire(self, now):
        for limit in self.limits:
            if limit.live and limit.until<=now:limit.restore()
        if not any(i.live for i in self.limits):
            self.first=None

    def hint(self, kind, now):
        if kind not in (b'W',b'A',b'F',b'O'):return
        self.expire(now)
        if now<self.pause_until or now-self.last.get(kind,-1.) < .095:return
        if kind==b'A' and all(v.live and v.until>now+.125 for v in self.limits):return
        self.last[kind]=now
        try:
            t=int(self.thermal.read_text())
        except (ValueError,OSError):
            t=-1
        if not (0<t<(58000 if self.cool else 65000)):
            self.cool=True
            self.stop()
            self.pause_until=now+1.
            return
        self.cool=False
        if self.first is None:self.first=now
        end=self.first+2.2
        # Never hold a lease beyond the existing two-second burst budget.
        # Idle, thermal hysteresis and opt-out continue to work independently.
        duration={b'W':.34,b'F':.86,b'O':1.10}.get(kind)
        for limit in self.limits:
            limit.raise_for(min(end,now+(duration or limit.headroom)))
        if now+.43>=end:self.pause_until=end+.75

    def timeout(self,now):
        deadline=min((i.until for i in self.limits if i.live),default=None)
        return None if deadline is None else max(0.,deadline-now)

    def stop(self):
        for limit in self.limits:
            limit.restore()
        self.first=None

def compositor_peer(peer, program):
    pid,uid,gid=peer
    if pid<=1 or uid!=UID or gid!=UID:return False
    proc=Path('/proc')/str(pid)
    try:
        if not os.path.samefile(proc/'exe',program) or not os.path.samefile(proc/'root',ROOT):
            return False
        _,ns,uids=identity(proc)
        if len(ns)!=2 or uids!=(UID,)*4:return False
        for fd in (proc/'fd').iterdir():
            try:
                if os.readlink(fd)=='/dev/dri/card0':break
            except OSError:continue  # An unrelated fd may close during iteration.
        else:return False
        env=set((proc/'environ').read_bytes().split(b'\0'))
        return {b'HOME=/home/m6',b'XDG_RUNTIME_DIR=/run/user/1000',
                b'WLR_RENDERER=gles2',b'WLR_DRM_DEVICES=/dev/dri/card0'}<=env and not any(
                    e.startswith(b'WLR_BACKENDS=') for e in env)
    except (OSError,ValueError,KeyError,IndexError):return False

def watch_office38():
    # Watch the fixed, root-owned executable, never a profile, path argument,
    # document or input event. An unavailable watch leaves normal startup intact.
    import ctypes as c
    file=ROOT/'opt/s800-office/wps-monitor'
    fd=-1
    try:
        if not regular(file,'043f7033ca60c93560c8275633e4f740832f9bd6db2eff1d429d22fdf2f79e3a'):return -1
        lib=c.CDLL(None)
        fd=lib.inotify_init1(os.O_CLOEXEC|os.O_NONBLOCK)
        if fd>=0 and lib.inotify_add_watch(fd,bytes(file),0x20|0x02000000)>=0:return fd
    except (OSError,AttributeError):pass
    if fd>=0:os.close(fd)
    return -1

def panel38(peer):
    try:return bool(same_desktop(*peer))
    except (OSError,ValueError,IndexError,KeyError):return False

def hint_listener(done):
    path=APP/'motion.sock'
    program=ROOT/'opt/m6-accel/session/bin/labwc'
    pulse=Pulse()
    watch=-1
    bound=False
    trusted=False
    try:
        lease=LEASE_DIR.lstat()
        if lease.st_uid or not stat.S_ISDIR(lease.st_mode) or lease.st_mode&0o022:return
        trusted=True
        pulse.stop()
        if not regular(program,MOTION_HASH):return
        if path.is_socket() and not path.is_symlink() and path.stat().st_uid==0:path.unlink()
        with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as chan:
            chan.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
            chan.bind(str(path))
            bound=True
            os.chown(path,0,UID)
            os.chmod(path,0o660)
            chan.setblocking(False)
            watch=watch_office38()
            watched=[done,chan]+([watch] if watch>=0 else [])
            while True:
                now=time.monotonic()
                pulse.expire(now)
                ready,_,_=select.select(watched,[],[],pulse.timeout(now))
                if done in ready:break
                if watch in ready:
                    try:
                        events=os.read(watch,8192)
                        if events and not (ROOT/'home/m6/.config/m6-graphics/no-pulse').exists():
                            pulse.hint(b'O',time.monotonic())
                    except BlockingIOError:pass
                if chan not in ready:continue
                data,controls,flags,_=chan.recvmsg(2,socket.CMSG_SPACE(12))
                for level,typ,buf in controls:
                    if level==socket.SOL_SOCKET and typ==socket.SCM_RIGHTS:
                        for (fd,) in struct.iter_unpack('i',buf):os.close(fd)
                if flags&(socket.MSG_CTRUNC|socket.MSG_TRUNC) or data not in (b'A',b'W',b'F'):continue
                for level,typ,buf in controls:
                    if level==socket.SOL_SOCKET and typ==socket.SCM_CREDENTIALS and len(buf)==12:
                        peer=struct.unpack('3i',buf)
                        permitted=panel38(peer) if data==b'F' else compositor_peer(peer,program)
                        if permitted:
                            pulse.hint(data,time.monotonic())
                        break
    except (OSError,ValueError,AttributeError) as exc:
        print('S800 motion hints unavailable',type(exc).__name__)
    finally:
        if trusted:pulse.stop()
        if watch>=0:os.close(watch)
        if bound:path.unlink(missing_ok=True)
        done.close()


def run():
    if (os.geteuid() != 0 or os.readlink('/proc/1/exe') != '/sbin/procd'
            or APP.resolve() != APP or any(p.stat().st_uid or p.stat().st_mode & 0o022
                                         for p in (APP,*APP.parents))):
        raise SystemExit('invalid S800 host')
    guard = os.open(APP, os.O_RDONLY|os.O_DIRECTORY)
    fcntl.flock(guard, fcntl.LOCK_EX|fcntl.LOCK_NB)
    os.umask(0o077)
    if ENDPOINT.is_socket() and not ENDPOINT.is_symlink() and ENDPOINT.stat().st_uid == 0:
        ENDPOINT.unlink()
    broker = Broker(available, dispatch)
    def stop(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as s:
        s.bind(str(ENDPOINT))
        try:
            os.chown(ENDPOINT, 0, UID)
            os.chmod(ENDPOINT, 0o660)
            s.listen(4)
            print('S800 local power service ready')
            reader,writer = socket.socketpair()
            worker = threading.Thread(target=hint_listener,args=(reader,),name='s800-windows',daemon=True)
            worker.start()
            try:
                while True:
                    conn, _ = s.accept()
                    with conn:
                        exchange(conn, broker)
            finally:
                writer.close()
                worker.join(timeout=2.0)
        finally:
            ENDPOINT.unlink(missing_ok=True)


if __name__ == '__main__':
    run()
