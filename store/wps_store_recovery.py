#!/usr/bin/python3 -IB
"""WPS session recovery for S800. Runs only on demand. No title or document access."""
from pathlib import Path
from typing import NamedTuple
import ctypes as c
import os,re,runpy,signal,stat,subprocess as sp,sys,time

NAME='cn.tsingwin.S800.WPSRecovery'
OFFICE=Path('/opt/s800-office')
IMAGE=OFFICE/'runtime'
sys.path[:0]=[str(Path(__file__).resolve().parent),'/opt/miniai-store']
import native_install as ni
TREE=ni.wps_tree(ni.current('s800-wps'))
APP='/opt/kingsoft/wps-office/office6/wpsoffice'
SCRIPT='/usr/local/bin/office-session.pl'
PROC=Path('/proc')
class Session(NamedTuple):
    host:int
    launch:int
    supervisor:int
    birth:int
    process:int
    started:int

def valid(ok):
    if not ok:raise ValueError('invalid local WPS session')
def start():
    valid(os.getuid()==os.geteuid()==1000)
    home,run,_,display,x,_,test=runpy.run_path(str(OFFICE/'launch.py'))['desktop']()
    valid((test and x!=':0') or (not test and x in (':0',':0.0') and not os.environ.get('WLR_BACKENDS')))
    os.environ.update(DISPLAY=x,WAYLAND_DISPLAY=display,GDK_BACKEND='wayland',XDG_SESSION_TYPE='wayland',
                      LANG='zh_CN.UTF-8',LANGUAGE='zh_CN:zh')
    return home,run
def info(pid):
    p=PROC/str(pid)
    valid(pid>1 and p.stat().st_uid==1000)
    a=(p/'stat').read_text().split()
    valid(int(a[0])==pid and a[2] not in ('X','Z'))
    return p,a[1],int(a[3]),int(a[21])
def private_pid(p):
    fields=next(s.split()[1:] for s in (p/'status').read_text().splitlines() if s.startswith('NSpid:'))
    return int(fields[-1]) if len(fields)>1 else 0
def foreground_candidates(supervisor):
    for pid,stamp in children(supervisor,'wpsoffice'):
        try:
            p=PROC/str(pid)
            args=(p/'cmdline').read_bytes().split(b'\0')
            if (private_pid(p)>1 and args[0]==APP.encode() and
                not any(k.startswith(b'--type=') or (k.startswith(b'/opt/kingsoft/') and k.endswith(b'.so'))
                        for k in args[1:])):
                yield stamp,pid
        except (OSError,IndexError,StopIteration,ValueError):pass
def children(parent,name):
    for p in PROC.glob('[0-9]*'):
        try:
            if p.stat().st_uid!=1000 or (p/'comm').read_text().strip()!=name:continue
            d,comm,ppid,stamp=info(int(p.name))
            if comm=='('+name+')' and ppid==parent:yield int(d.name),stamp
        except (ValueError,OSError,IndexError):pass
def owned(p):
    return p.stat().st_uid==1000 and p.resolve()==p and not p.stat().st_mode&0o077
def current(home,run,previous=None):
    try:
        marker=run/'s800-kingsoft/broker'
        profile=home/'.local/share/s800-office/kingsoft'
        valid(owned(marker.parent) and owned(marker) and stat.S_ISREG(marker.lstat().st_mode)
              and marker.stat().st_size<=80 and owned(profile))
        host,launch=map(int,marker.read_text().split())
        if previous:valid((host,launch)==previous[:2])
        h,comm,_,stamp=info(host)
        valid(stamp==launch and comm=='(bwrap)' and (h/'exe').samefile('/usr/bin/bwrap'))
        args=(h/'cmdline').read_bytes().split(b'\0')
        valid(bytes(profile) in args and SCRIPT.encode() in args and b'--unshare-pid' in args)
        (supervisor,birth),=children(host,'perl')
        # Closing and reopening quickly can produce a second main process
        # before the old one has fully exited. Invalidate any earlier permit.
        started,pid=max(foreground_candidates(supervisor))
        if previous:valid(previous[2:]==(supervisor,birth,pid,started))
        d,kind,ppid,t=info(supervisor)
        valid((kind,ppid,t)==('(perl)',host,birth) and private_pid(d)==1 and
              (d/'exe').samefile(IMAGE/'usr/bin/perl') and (d/'cmdline').read_bytes().split(b'\0')[:2]==
              [b'/usr/bin/perl',SCRIPT.encode()])
        f,kind,ppid,t=info(pid)
        valid((kind,ppid,t)==('(wpsoffice)',supervisor,started) and private_pid(f)>1 and
              (f/'exe').samefile(TREE/Path(APP).relative_to('/opt')) and (f/'cmdline').read_bytes().split(b'\0',1)[0]==APP.encode())
        valid((d/'ns/pid').samefile(f/'ns/pid') and not (h/'ns/pid').samefile(f/'ns/pid'))
        return Session(host,launch,supervisor,birth,pid,started)
    except (OSError,ValueError,IndexError,StopIteration):return None

def counters(session):
    p=PROC/str(session.process)
    fields=(p/'task'/p.name/'stat').read_text().split()
    valid(int(fields[21])==session.started)
    io=dict(row.split(': ') for row in (p/'io').read_text().splitlines())
    return (time.monotonic(), int(fields[13])+int(fields[14]),
            *(int(io[k]) for k in ('syscr','syscw','rchar','wchar','write_bytes')))
def stalled(a,b,hz):
    dt,ticks,r,w,rb,wb,disk=[y-x for x,y in zip(a,b)]
    return (hz>0 and .7<=dt<=3.5 and ticks>=.75*dt*hz and r>=2000*dt and
            0.93*r<=w<=32.07*r and abs(w-round(w/r)*r)<.07*r and disk==0 and
            abs(rb-8*r)<.15*r and abs(wb-8*w)<.15*w)

class View(NamedTuple):
    wid:int
    parent:int
    leader:int
    modal:bool
    active:bool
    closable:bool
    dialog:bool
def props(wid,*keys):
    selector=['-id',hex(wid)] if wid else ['-root']
    return sp.check_output(['/opt/miniai-fix82/xprop',*selector,*keys],text=True,errors='replace',
                           stderr=sp.DEVNULL,timeout=1.0)
def views(ticket=None):
    # Only WM class, protocol and focus metadata. No title, pixmaps or text.
    def ids(s):return [int(x,16) for x in re.findall(r'0x[0-9a-f]+',s)]
    found=[]
    try:
        local=private_pid(PROC/str(ticket.process)) if ticket else 0
        if local<2:return []
        listing=ids(props(None,'_NET_CLIENT_LIST_STACKING')) or ids(props(None,'_NET_CLIENT_LIST'))
        active=ids(props(None,'_NET_ACTIVE_WINDOW'))
        if len(listing)>96:return []
        for w in listing:
            try:
                fields=props(w,'WM_CLASS','WM_TRANSIENT_FOR','_NET_WM_STATE','WM_PROTOCOLS','WM_CLIENT_LEADER','_NET_WM_PID','_NET_WM_WINDOW_TYPE')
            except sp.CalledProcessError:continue
            if not re.search(r'(?im)^WM_CLASS\(STRING\) = "(?:wpsoffice|wps|et|wpp|wpspdf|kingsoft)", "(?:wpsoffice|wps|et|wpp|wpspdf|kingsoft)"$',fields):continue
            if not re.search(r'(?m)^_NET_WM_PID\(CARDINAL\) = '+str(local)+r'$',fields):continue
            def one(field):
                match=re.search(r'(?m)^'+field+r'\(WINDOW\).*?(0x[0-9a-f]+)',fields)
                return int(match[1],16) if match else 0
            found.append(View(w,one('WM_TRANSIENT_FOR'),one('WM_CLIENT_LEADER'),
                '_NET_WM_STATE_MODAL' in fields,w in active,'WM_DELETE_WINDOW' in fields,'_NET_WM_WINDOW_TYPE_DIALOG' in fields))
    except (OSError,ValueError,sp.SubprocessError):return []
    return found

def choose(rows,nested_only=False):
    """Never choose a random document or a covered parent."""
    if not rows or not rows[0].leader or len({q.leader for q in rows})!=1:return
    top=[v for v in rows if not v.parent]
    if len(top)!=1:return
    v=top[0]
    for _ in range(len(rows)-1):
        kids=[child for child in rows if child.parent==v.wid and child.dialog]
        if len(kids)!=1:return
        v=kids[0]
    if nested_only and (len(rows)!=3 or not any(i.active and i.modal and i.wid==v.parent for i in rows)):return
    return v

def notify_window(v,close=False):
    # ICCCM close requests are cancelable and keep the application's own
    # save prompts. Only the separate, confirmed button can end a process.
    if not v or (close and not v.closable):return False
    x=c.CDLL('libX11.so.6')
    ptr,word,num=c.c_void_p,c.c_ulong,c.c_int
    class Event(c.Structure):
        _fields_=[('type',num),('serial',word),('send_event',num),('display',ptr),
                  ('window',word),('message_type',word),('format',num),
                  ('data',c.c_long*5),('padding',word*14)]
    def fn(name,result,*types):
        f=getattr(x,name);f.argtypes=list(types);f.restype=result
        return f
    d=fn('XOpenDisplay',ptr,c.c_char_p)(None)
    if not d:return False
    try:
        def atom(name):return fn('XInternAtom',word,ptr,c.c_char_p,num)(d,name.encode(),1)
        event=Event()
        event.type=33;event.display=d;event.window=v.wid;event.format=32
        event.message_type=atom('WM_PROTOCOLS' if close else '_NET_ACTIVE_WINDOW')
        event.data[0]=atom('WM_DELETE_WINDOW') if close else 2
        if not event.message_type or not event.data[0]:return False
        dest=v.wid if close else fn('XDefaultRootWindow',word,ptr)(d)
        mask=0 if close else (1<<20)|(1<<19)
        return bool(fn('XSendEvent',num,ptr,word,num,word,ptr)(d,dest,0,mask,c.byref(event)))
    finally:fn('XCloseDisplay',num,ptr)(d)

def end_session(home,run,session,approved):
    # Bind to the same private WPS broker, never signal a stale/reused PID.
    # Its PID 1 exits on TERM and the kernel tears down this namespace only.
    valid(approved is True and session and current(home,run,session)==session)
    fd=os.pidfd_open(session.supervisor)
    try:
        valid(current(home,run,session)==session)
        signal.pidfd_send_signal(fd,signal.SIGTERM)
    finally:os.close(fd)

def client_ids(raw):
    """The two XWM lists must be complete, unique and unambiguous."""
    lines=raw.splitlines()
    if len(lines)!=2:return None
    both=[]
    for key,line in zip(('_NET_CLIENT_LIST','_NET_CLIENT_LIST_STACKING'),lines):
        prefix=key+'(WINDOW): window id # '
        if not line.startswith(prefix):return None
        data=line[len(prefix):].strip()
        if not data:
            both.append(set())
            continue
        ids=data.split(',')
        if len(ids)>96 or not all(re.fullmatch(r'0x[0-9a-fA-F]{1,8}',v.strip()) for v in ids):return None
        values={int(v.strip(),16) for v in ids}
        if 0 in values or len(values)!=len(ids):return None
        both.append(values)
    return both[0] if both[0]==both[1] else None

def clear_windows():
    # Unknown, partial, duplicated and changing observations block the shortcut.
    def snapshot():return client_ids(props(None,'_NET_CLIENT_LIST','_NET_CLIENT_LIST_STACKING'))
    windows=snapshot()
    if windows is None:return False
    until=time.monotonic()+1.25
    for wid in windows:
        if time.monotonic()>=until:return False
        fields=props(wid,'WM_CLASS')
        match=re.fullmatch(r'WM_CLASS\(STRING\) = "([^"\r\n]+)", "([^"\r\n]+)"\n?',fields)
        if not match or any(re.match(r'(?i)^(?:wpsoffice|wps|wpp|et|wpspdf|kingsoft)(?:$|[-_. ])',v)
                            for v in match.groups()):return False
    return time.monotonic()<until and snapshot()==windows

# Only a previous start centre that remained behind after all windows
# disappeared qualifies. This is an indication, never permission to signal.
def closed_center(home,run,ticket):
    try:
        if not ticket or current(home,run,ticket)!=ticket:return False
        if list(foreground_candidates(ticket.supervisor))!=[(ticket.started,ticket.process)]:return False
        for app in ('wps','et','wpp','wpspdf'):
            if next(children(ticket.supervisor,app),None):return False
        p=PROC/str(ticket.process)
        if (p/'cmdline').read_bytes()!=APP.encode()+b'\0/prometheus\0':return False
        if time.clock_gettime(time.CLOCK_BOOTTIME)-ticket.started/os.sysconf('SC_CLK_TCK')<22:return False
        if (p/'wchan').read_text().strip() not in ('futex_wait_queue','futex_wait_queue_me','futex_wait'):return False
        # Require a readable complete XWM client list. Missing properties,
        # too many clients or any WPS window including a minimised one
        # invalidate the shortcut. Never read window titles.
        if not clear_windows():return False
        return current(home,run,ticket)==ticket
    except (OSError,ValueError,IndexError,StopIteration,sp.SubprocessError,KeyError):
        return False

def quiet_center(home,run,ticket):
    try:
        if not closed_center(home,run,ticket):return False
        a=counters(ticket)
        time.sleep(.47)
        b=counters(ticket)
        return a[1:]==b[1:] and closed_center(home,run,ticket)
    except (OSError,ValueError,IndexError,KeyError):return False

def release_center(home,run,ticket,approved):
    # A deliberate confirmation is still required, even after two idle
    # samples. Serialize against the regular launcher and target only the
    # verified application PID, never a process name or its PID namespace.
    import fcntl
    valid(approved is True and quiet_center(home,run,ticket))
    lock=run/'s800-kingsoft/starting'
    valid(owned(lock) and stat.S_ISREG(lock.lstat().st_mode))
    guard=os.open(lock,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        valid(os.path.samestat(lock.lstat(),os.fstat(guard)))
        fd=os.pidfd_open(ticket.process)
        try:
            valid(closed_center(home,run,ticket))
            signal.pidfd_send_signal(fd,signal.SIGTERM)
        except BaseException:
            os.close(fd)
            raise
    finally:os.close(guard)
    # A new WPS launch may now acquire the lock. Wait on the old PID only,
    # never infer success merely because a new session was created.
    import select
    try:
        poller=select.poll()
        poller.register(fd,select.POLLIN)
        return any(mask & select.POLLIN for _,mask in poller.poll(2300))
    finally:os.close(fd)

def offer_center(process,birth):
    home,run=start()
    ticket=current(home,run)
    if not ticket or ticket[-2:]!=(process,birth) or not quiet_center(home,run,ticket):return 0
    # A single, unobtrusive actionable desktop notification. No window
    # is created and no process is touched if the notice is ignored.
    if os.environ.get('WLR_BACKENDS')=='headless':
        print('QA WPS closed session verified',flush=True)
    try:
        result=sp.run(['/usr/bin/notify-send','--app-name=WPS 窗口恢复','-t','11000',
            '-A','default=查看后台','WPS 窗口已关闭，后台仍未退出',
            '点击查看后台状态。也可以稍后从开始菜单打开“WPS 窗口恢复”。'],
            capture_output=True,text=True,timeout=16)
        if result.returncode or result.stdout.strip()!='default':return 0
        if not closed_center(home,run,ticket):return 0
        return gui(False,previous=ticket)
    except (OSError,sp.SubprocessError):return 0

CSS=b"""
window.recover { background: #f8f9fc; color:#17203a; }
.recover .lead { font-size:19px; font-weight:700; color:#131c32; }
.recover .brand { color: #6b49b5; font-size:12px; font-weight:600; }
.recover .detail { font-size:14px; color:#4e596e; }
.recover .warning { color: #983622; }
.recover .footer { background-color:#eff1f7; border-top:1px solid #e1e5ee; }
.recover button { border-radius:7px; min-height:32px; background-image:none;
    background-color:#fff; box-shadow:none; border:1px solid #d0d7e4; color:#202c46;
    padding:0 15px; font-size:14px; }
.recover button:hover { background-color:#f9f6ff; border-color:#9d87d1; }
.recover button:active { background-color:#ede9fa; }
.recover button.primary { background-color:#6846b3; color:white; border-color:#6846b3; }
.recover button.primary:hover { background-color:#7957c7; }
.recover button.risk { color:#af361f; }
.recover button.final { color:white; background-color:#b32720; border-color:#b32720; }
.recover button.final:disabled { background-color:#e2e5ec; border-color:#e2e5ec; color:#83899b; }
"""
def gui(automatic,previous=None):
    home,run=start()
    import gi
    gi.require_version('Gtk','3.0')
    from gi.repository import GLib,Gio,Gtk,Gdk,Pango
    GLib.set_prgname(NAME)
    GLib.set_application_name('WPS 窗口恢复')
    app=Gtk.Application(application_id=NAME,flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
    def launch(app):
        old=app.get_active_window()
        if old:
            if not automatic:old.present()
            return
        ticket=current(home,run)
        if previous and (previous!=ticket or not closed_center(home,run,ticket)):return
        if automatic:
            if ticket is None:return
            def busy():
                a=counters(ticket)
                time.sleep(.84)
                return (current(home,run,ticket)==ticket and
                        stalled(a,counters(ticket),os.sysconf('SC_CLK_TCK')))
            try:
                if not busy():return
                # Try to foreground an obstructed dialog only while its direct
                # parent is active. Do not interrupt a different application.
                nested_view=choose(views(ticket),True)
                if nested_view and current(home,run,ticket)==ticket:
                    notify_window(nested_view)
                    if not busy():return
            except (OSError,ValueError,IndexError,KeyError):return
        target=Gtk.ApplicationWindow(application=app,title='WPS 窗口恢复')
        target.set_position(Gtk.WindowPosition.CENTER)
        target.set_resizable(False)
        target.set_default_size(476,-1)
        target.set_icon_from_file('/opt/m6-shell/icons/taskmgr.svg')
        target.get_style_context().add_class('recover')
        sheet=Gtk.CssProvider()
        sheet.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(target.get_screen(),sheet,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION+1)
        if automatic:
            target.set_focus_on_map(False)
            target.set_urgency_hint(True)
        outer=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        target.add(outer)
        def alive():return bool(ticket) and current(home,run,ticket)==ticket
        done=[False]
        untouched=[automatic]
        def exit_page(*_):
            done[0]=True
            target.destroy()
        def key(_w,event):
            untouched[0]=False
            if event.keyval==Gdk.KEY_Escape:exit_page();return True
            return False
        target.connect('key-press-event',key)
        target.connect('destroy',lambda *_:done.__setitem__(0,True))
        def label(box,text,style):
            w=Gtk.Label(label=text,xalign=0)
            w.set_line_wrap(True)
            w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            w.set_max_width_chars(32)
            w.get_style_context().add_class(style)
            box.pack_start(w,False,False,0)
        def button(box,caption,run,style):
            w=Gtk.Button(label=caption)
            if style:w.get_style_context().add_class(style)
            def invoke(*_):
                untouched[0]=False
                run()
            w.connect('clicked',invoke)
            box.pack_start(w,False,False,0)
            return w
        def show(mode='normal'):
            if done[0]:return
            for child in outer.get_children():child.destroy()
            main=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=11)
            main.set_border_width(24)
            outer.pack_start(main,True,True,0)
            label(main,'运行与恢复','brand')
            bar=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=9)
            bar.get_style_context().add_class('footer')
            actions=Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,spacing=9)
            actions.set_border_width(16)
            bar.pack_end(actions,False,False,0)
            outer.pack_end(bar,False,False,0)
            if mode in ('absent','changed','finished','released','blocked','closing'):
                states={
                  'absent':('没有检测到 WPS 主窗口','如果 WPS 正在启动，请稍后再试。'),
                  'changed':('原来的 WPS 会话已结束','可以从开始菜单重新打开 WPS。'),
                  'released':('原来的 WPS 启动中心已退出','其他应用和新打开的 WPS 窗口不受影响。'),
                  'finished':('已结束本次 WPS 会话','需要继续工作时，请重新打开 WPS。'),
                  'blocked':('未能核实当前会话','为保护文档，本次操作已停止。请重新打开窗口恢复工具。'),
                  'closing':('已请求 WPS 正常关闭','如果出现保存提示，请先处理文档。关闭一个弹窗后，主窗口可能仍然打开。')}
                title,body=states[mode]
                label(main,title,'lead')
                label(main,body,'detail')
                if mode=='closing':
                    button(actions,'返回处理',lambda:show('normal' if alive() else 'changed'),None)
                safe=button(actions,'知道了',exit_page,'primary')
            elif mode in ('background','confirm_background'):
                label(main,'WPS 窗口已关闭，后台仍未退出','lead')
                if mode=='background':
                    label(main,'可以继续等待，也可以在确认工作已保存后结束这个后台进程。再次打开的窗口会受到保护。','detail')
                    button(actions,'结束后台…',lambda:show('confirm_background'),'risk')
                    safe=button(actions,'继续等待',exit_page,'primary')
                else:
                    label(main,'请确认所有文档已保存。未完成的后台同步可能中断。','warning')
                    check=Gtk.CheckButton(label='我已确认文档已保存，可以结束后台')
                    main.pack_start(check,False,False,2)
                    safe=button(actions,'取消',lambda:show('background'),None)
                    def confirm_closed():
                        if not check.get_active():return
                        for child in actions.get_children():child.set_sensitive(False)
                        check.set_sensitive(False)
                        def finished(ok):
                            if done[0]:return False
                            show('released' if ok else 'blocked')
                            return False
                        def work():
                            try:ok=release_center(home,run,ticket,True)
                            except (OSError,ValueError,AttributeError):ok=False
                            GLib.idle_add(finished,ok)
                        import threading
                        threading.Thread(target=work,daemon=True).start()
                    yes=button(actions,'结束后台',confirm_closed,'final')
                    yes.set_sensitive(False)
                    check.connect('toggled',lambda w:yes.set_sensitive(w.get_active()))
            elif mode=='confirm':
                label(main,'要结束所有 WPS 窗口吗？','lead')
                label(main,'本次 WPS 会话中的文字、表格、演示和 PDF 窗口都会关闭。未保存的修改会丢失。','warning')
                check=Gtk.CheckButton(label='我已保存工作，或同意放弃未保存的修改')
                main.pack_start(check,False,False,2)
                safe=button(actions,'取消',lambda:show('normal'),None)
                def finish():
                    if not check.get_active():return
                    if not alive():show('changed');return
                    try:
                        end_session(home,run,ticket,check.get_active())
                    except (OSError,ValueError,AttributeError):
                        show('blocked');return
                    for child in actions.get_children():child.set_sensitive(False)
                    check.set_sensitive(False)
                    def confirm():
                        if not done[0]:show('blocked' if alive() else 'finished')
                        return False
                    GLib.timeout_add(1200,confirm)
                yes=button(actions,'结束 WPS',finish,'final')
                yes.set_sensitive(False)
                check.connect('toggled',lambda w:yes.set_sensitive(w.get_active()))
            else:
                label(main,'WPS 暂时没有响应' if automatic else '管理 WPS 窗口','lead')
                lead='检测到 WPS 反复处理启动请求。请先处理登录提示。' if automatic else ''
                if mode=='many':
                    lead='当前有多个窗口或弹窗，无法确定要关闭哪一个。'
                label(main,lead+'可先找回被挡住的对话框，或请求正常关闭。若 WPS 仍无响应，结束前请确认工作已保存。','detail')
                def normal(close):
                    if not alive():show('changed');return
                    selected=choose(views(ticket))
                    if not selected or not alive() or not notify_window(selected,close):
                        show('many');return
                    if close:show('closing')
                    else:exit_page()
                button(actions,'结束 WPS…',lambda:show('confirm'),'risk')
                button(actions,'请求关闭',lambda:normal(True),None)
                button(actions,'找回窗口',lambda:normal(False),None)
                safe=button(actions,'再等等' if automatic else '返回',exit_page,'primary')
            target.show_all()
            safe.grab_focus()
        show('background' if not automatic and closed_center(home,run,ticket) else 'normal' if ticket else 'absent')
        if automatic:
            # The original condition often clears as soon as the login
            # prompt is answered. Retire only an untouched automatic hint,
            # never a manual recovery or pending termination confirmation.
            observation=[None,0]
            def confirm_health():
                if done[0] or not untouched[0]:return False
                try:
                    if not alive():exit_page();return False
                    point=counters(ticket)
                    old=observation[0]
                    observation[0]=point
                    if old and .7<=point[0]-old[0]<=3.5:
                        hz=os.sysconf('SC_CLK_TCK')
                        calm=point[1]-old[1]<.25*hz*(point[0]-old[0])
                        observation[1]=observation[1]+1 if calm else 0
                    else:observation[1]=0
                    if observation[1]>=2:exit_page();return False
                except (OSError,IndexError,ValueError,KeyError):return False
                return True
            GLib.timeout_add(1250,confirm_health)
    app.connect('activate',launch)
    return app.run([sys.argv[0]])

if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--background' and all(x.isdecimal() for x in sys.argv[2:]):
        sys.exit(offer_center(*map(int,sys.argv[2:])))
    if sys.argv[1:] not in (['--automatic'],['--manual']):sys.exit(2)
    sys.exit(gui(sys.argv[1]=='--automatic'))
