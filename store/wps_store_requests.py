"""Serialize existing WPS requests while its modal startup is being handled.
Only window-manager metadata is used. Preserve the user's choice in every dialog.
"""
from pathlib import Path
import ctypes as c
import fcntl,hashlib,os,runpy,select,stat,subprocess,time

RECOVERY=Path(__file__).resolve().with_name('wps_store_recovery.py')
HELP='请先处理 WPS 提示，再重新打开。'
GONE='原来的 WPS 窗口已关闭。请重新打开文件。'

def samefile(path):
    now=path.stat()
    if not stat.S_ISREG(now.st_mode) or path.resolve()!=path:
        raise RuntimeError('文件位置已变更，请重新打开。')
    return now.st_dev,now.st_ino,now.st_mtime_ns,now.st_size

def unresolved(rows):
    # Xwayland sometimes removes MODAL while the nested dialog is out of
    # focus. The transient -> shade -> main chain still identifies it.
    parents={w.wid for w in rows}
    return any(w.modal or (w.dialog and w.parent in parents) for w in rows)

def target(api,rows):
    preferred=api['choose'](rows)
    if preferred:return preferred
    # Do not arbitrarily choose a document. If ambiguous restore only the
    # single topmost modal window, or the previously active WPS window.
    modal=[r for r in rows if r.modal]
    if modal:return modal[-1]
    return next((r for r in rows if r.active),None)

class WindowEvents:
    """Wake only on a window change. Never subscribe to key or pointer input."""
    def __init__(self,display):
        lib=c.CDLL('libX11.so.6')
        V=c.c_void_p;I=c.c_int;U=c.c_ulong
        def func(name,ret,*args):
            f=getattr(lib,name);f.restype=ret;f.argtypes=list(args)
            return f
        self.close=func('XCloseDisplay',I,V)
        self.pending=func('XPending',I,V)
        self.next=func('XNextEvent',I,V,V)
        self.buf=(c.c_long*24)()
        self.d=func('XOpenDisplay',V,c.c_char_p)(display.encode())
        if not self.d:raise RuntimeError(HELP)
        self.fd=func('XConnectionNumber',I,V)(self.d)
        root=func('XDefaultRootWindow',U,V)(self.d)
        func('XSelectInput',I,V,U,c.c_long)(self.d,root,1<<22)
        func('XSync',I,V,I)(self.d,0)
    def wait(self,deadline):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise RuntimeError(HELP)
        if not self.pending(self.d):
            select.select([self.fd],[],[],min(2.2,remaining))
        # Coalesce property bursts and allow an unmap/remap to complete.
        if self.pending(self.d):
            time.sleep(.13)
            for _ in range(128):
                if not self.pending(self.d):break
                self.next(self.d,self.buf)
    def finish(self):
        self.close(self.d)

def request(home,run,display,host,birth,action,sources,guard,*,limit=90.0):
    api=runpy.run_path(str(RECOVERY))
    if api['start']()!=(home,run) or os.environ.get('DISPLAY')!=display:
        raise RuntimeError(HELP)
    ticket=api['current'](home,run)
    now=time.monotonic
    launch_seconds=lambda stamp:time.clock_gettime(time.CLOCK_BOOTTIME)-stamp/os.sysconf('SC_CLK_TCK')
    # A second launch may beat the sandbox's exec(). Do not deliver the
    # second request to a partially initialized instance.
    while ticket is None and launch_seconds(birth)<2.5:
        time.sleep(.09)
        ticket=api['current'](home,run)
    if not ticket:return False  # standalone PDF session or a closing broker
    if ticket[:2]!=(host,birth):raise RuntimeError(GONE)
    def inspect():
        if api['current'](home,run,ticket)!=ticket:raise RuntimeError(GONE)
        return api['views'](ticket)
    def focus(rows):
        view=target(api,rows)
        if view and api['current'](home,run,ticket)==ticket:
            api['notify_window'](view)
    rows=inspect()
    if action=='wpsoffice' and not sources:
        if rows:
            if target(api,rows):
                focus(rows)
                return True
            if unresolved(rows):raise RuntimeError(HELP)
            return False
        # While the first process is booting, no X window may exist yet.
        # Validate the command: an intentional new session after the old
        # window closed must still be able to start.
        if launch_seconds(ticket.started)<9:
            for _ in range(24):
                time.sleep(.09)
                rows=inspect()
                if rows:
                    focus(rows)
                    return True
            if launch_seconds(ticket.started)<9:return True
        return False
    if rows and not unresolved(rows) and launch_seconds(ticket.started)>2.5:
        return False
    originals=[samefile(p) for p in sources]
    if sources:
        # Keep an identical document from being queued twice during a
        # prompt. A non-writing POSIX range lock on the existing private
        # startup fd survives dropping flock and is gone on exit, even if
        # this process crashes. Distinct source paths remain independent.
        key=repr((ticket[:2],action,tuple(map(str,sources)),originals)).encode('utf8','surrogateescape')
        slot=int.from_bytes(hashlib.sha256(key).digest()[:7],'little')+1
        try:fcntl.lockf(guard,fcntl.LOCK_EX|fcntl.LOCK_NB,1,slot)
        except BlockingIOError:
            focus(rows)
            return True
    end=now()+limit
    events=WindowEvents(display)
    announced=False
    try:
        # The caller normally holds the broker startup lock. A document
        # waiting on user input must not prevent another icon activation.
        while True:
            rows=inspect()
            if rows and not unresolved(rows) and launch_seconds(ticket.started)>=2.5:
                if announced:time.sleep(.16)
                rows=inspect()
                if rows and not unresolved(rows):
                    if [samefile(p) for p in sources]!=originals:
                        raise RuntimeError('文件已变更，请重新打开。')
                    return False
            if not rows and launch_seconds(ticket.started)>10 and not announced:
                return False
            if now()>=end:raise RuntimeError(HELP)
            if unresolved(rows) and not announced:
                announced=True
                focus(rows)
                msg='处理完 WPS 提示后将继续打开文档。' if sources else '处理完 WPS 提示后将继续新建文档。'
                try:
                    subprocess.run(['/usr/bin/notify-send','-t','3600','WPS 正在等待确认',msg],
                        timeout=1.2,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
                except (OSError,subprocess.TimeoutExpired):pass
            fcntl.flock(guard,fcntl.LOCK_UN)
            try:
                if announced:events.wait(end)
                else:time.sleep(.18)
            finally:
                fcntl.flock(guard,fcntl.LOCK_EX)
    finally:events.finish()
