#!/usr/bin/python3
"""Start the offline Sogou service and the IBus engine for this Labwc session."""
import fcntl
import os
import signal
import subprocess as sp
import stat
import tempfile
import sys
import time
from pathlib import Path


class FcitxSettings:
    """Move Fcitx's synchronous no-op rewrites off the user's storage.

    Only two existing, small INI files are eligible. The sandbox still sees
    the same paths. Keep the durable copy intact until a new complete value
    has been observed twice. If an outside editor changes it, don't clobber it.
    """
    names = ('config', 'conf/fcitx-chttrans.config')
    limit = 64 * 1024

    def __init__(self, profile, scratch):
        self.rows = []
        self.scratch = scratch
        try:
            scratch.mkdir(mode=0o700, exist_ok=True)
            self.private(scratch)
            self.private(profile)
            if profile.stat().st_dev == scratch.stat().st_dev:
                return
            rows = []
            for name in self.names:
                dst = profile/name
                src = scratch/dst.name
                before = self.read(dst)
                if os.path.lexists(src):
                    self.private(src, True)
                self.replace(src, before, None)
                rows.append([src, dst, before, None])
            self.rows = rows
        except (ValueError, OSError):
            # A first start may have no files. Fcitx will create its defaults.
            pass

    def private(self, p, file=False):
        s = p.lstat()
        if (p.resolve() != p or s.st_uid != os.getuid() or s.st_mode & 0o077
                or not (stat.S_ISREG(s.st_mode) and s.st_nlink == 1
                        if file else stat.S_ISDIR(s.st_mode))):
            raise ValueError('not a private settings path')
        return s

    def read(self, path):
        self.private(path.parent)
        before = self.private(path, True)
        if not 0 < before.st_size <= self.limit:
            raise ValueError('settings size')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            data = f.read(self.limit+1)
            after = os.fstat(f.fileno())
        if (not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns
                or len(data) != before.st_size or not data.endswith(b'\n') or b'\0' in data
                or not any(line.startswith(b'[') and line.endswith(b']') for line in data.splitlines())):
            raise ValueError('incomplete settings')
        return data

    def replace(self, dst, value, previous):
        fd, name = tempfile.mkstemp(dir=dst.parent, prefix='.fc-')
        try:
            with os.fdopen(fd, 'wb') as out:
                out.write(value)
                out.flush()
                if previous is not None:
                    os.fsync(out.fileno())
            if previous is not None and self.read(dst) != previous:
                return False
            os.replace(name, dst)
            if previous is not None:
                fd = os.open(dst.parent, os.O_DIRECTORY | os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            return True
        finally:
            Path(name).unlink(missing_ok=True)

    def save(self):
        for row in self.rows:
            src, dst, saved, pending = row
            try:
                value = self.read(src)
                if value == saved:
                    row[3] = None
                elif value != pending:
                    row[3] = value
                elif self.read(dst) == saved and self.read(src) == value:
                    if self.replace(dst, value, saved):
                        row[2], row[3] = value, None
            except (OSError, ValueError):
                row[3] = None

    def launch_env(self):
        env = os.environ.copy()
        env.pop('M6_FC_VOLATILE', None)
        if self.rows:
            env['M6_FC_VOLATILE'] = '1'
        return env

os.umask(0o077)
home = Path.home()
base = Path('/opt/sogou')
run = Path(os.environ['XDG_RUNTIME_DIR']) / 'm6-sogou'
run.mkdir(mode=0o700, exist_ok=True)
pref = home / '.config' / 'm6-input-method'
ready = run/'ready'
service_ready = run/'fcitx'/'service-ready'
lock = (run/'daemon.lock').open('a+')
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit(0)
pidfile = run/'daemon.pid'
pidfile.write_text(str(os.getpid()) + '\n')
stopping = False
def stop(*_):
    global stopping
    stopping = True
signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
signal.signal(signal.SIGHUP, signal.SIG_IGN)
dev = sp.DEVNULL
def spawn(args, env=None):
    return sp.Popen(args, stdin=dev, stdout=dev, stderr=dev, env=env)
def end(child):
    if child is None or child.poll() is not None:
        return
    child.terminate()
    try:
        child.wait(2)
    except sp.TimeoutExpired:
        child.kill()
        child.wait()
def until(file, child, seconds=8):
    deadline = time.monotonic() + seconds
    while not stopping and time.monotonic() < deadline:
        if child.poll() is not None:
            return False
        if file.exists():
            return True
        time.sleep(.08)
    return False
def default():
    return not pref.exists() or pref.read_text().strip() != 'libpinyin'
def current():
    try:
        return sp.check_output(['ibus','engine'], stderr=dev,timeout=1.5).decode().strip()
    except (sp.SubprocessError, UnicodeError):
        return ''
def select(name):
    try:
        return sp.run(['gdbus','call','--address',os.environ['IBUS_ADDRESS'],
                       '--dest','org.freedesktop.IBus','--object-path','/org/freedesktop/IBus',
                       '--method','org.freedesktop.IBus.SetGlobalEngine',name],
                       stdout=dev,stderr=dev,timeout=3).returncode == 0
    except sp.TimeoutExpired:
        return False

def session_engine101():
    import hashlib
    official = base/'engine.py'
    fixed = base/'engine101.py'
    try:
        for path, expected in ((official,'428dbda788bcee894856399862868be9452473e50926a843b96ec2dbfccd0615'),(fixed,'082ee666922e73a5d05afc29925cb6cbf7d03bf9476464809e6fc836d5ac0508')):
            st=path.lstat()
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_mode & 0o022
                    or not st.st_mode & 0o111 or hashlib.sha256(path.read_bytes()).hexdigest()!=expected):
                return official
    except OSError:
        return official
    return fixed

def session_live():
    return (Path(os.environ['XDG_RUNTIME_DIR']) / os.environ['WAYLAND_DISPLAY']).is_socket() and (Path(os.environ['XDG_RUNTIME_DIR']) / 'ibus-r5s').is_socket()
def status(value):
    (run/'state').write_text(value+'\n')
def is_ready():
    return ready.is_file() and service_ready.is_file()
box = engine = wayland = None
settings = FcitxSettings(home/'.local/share/m6-sogou/profile/.config/fcitx', run/'fc-prefs')
failures = 0
try:
    status("starting")
    panel = run/'panel.pid'
    for _ in range(7):
        if panel.is_file():
            break
        time.sleep(.05)
    integrated = False
    if panel.is_file():
        p = panel.read_text().strip()
        if p.isdecimal():
            try:
                integrated = b'--enable-wayland-im' in (Path('/proc')/p/'cmdline').read_bytes().split(b'\0')
            except OSError:
                pass
    if not integrated and Path('/usr/lib/ibus/ibus-wayland').exists():
        wayland = spawn(['/usr/lib/ibus/ibus-wayland'])
    while not stopping and failures < 3 and session_live():
        start = time.monotonic()
        ready.unlink(missing_ok=True)
        service_ready.unlink(missing_ok=True)
        ready_for_session = False
        box = spawn([base/'box'], settings.launch_env())
        if until(service_ready,box,240):
            engine = spawn([session_engine101()])
            if until(ready,engine,35):
                ready_for_session = True
                status("ready")
                if default() and not (run/'english').exists():
                    for delay in (0, .5, 1.5):
                        if delay:time.sleep(delay)
                        if stopping or not default() or (run/'english').exists():break
                        if select("m6-sogou") and current()=="m6-sogou":break
                while not stopping and session_live() and engine.poll() is None and box.poll() is None:
                    if wayland is not None and wayland.poll() is not None:
                        wayland = None
                    time.sleep(1)
                    settings.save()
        failed = not stopping and session_live()
        if failed:
            status("retrying")
            if not (run/'english').exists() and current() in ('', 'm6-sogou', 'xkb:us::eng'):
                select('libpinyin')
        end(engine)
        end(box)
        ready.unlink(missing_ok=True)
        service_ready.unlink(missing_ok=True)
        if not failed:
            break
        failures = 1 if ready_for_session and time.monotonic() - start > 90 else failures + 1
        time.sleep(1)
    if failures >= 3 and not stopping:
        status('fallback')
        if not (run/'english').exists():
            select('libpinyin')
        sp.run(['notify-send', '输入法', '搜狗暂时不可用，已保留系统拼音。'], stdout=dev, stderr=dev, timeout=4)
finally:
    if session_live() and current() == 'm6-sogou':
        select('libpinyin')
    for p in (engine,box,wayland):
        end(p)
    if settings.rows:
        settings.save()
        time.sleep(.08)
        settings.save()
    for f in (ready,service_ready,pidfile):
        f.unlink(missing_ok=True)
    if stopping:
        status('stopped')
