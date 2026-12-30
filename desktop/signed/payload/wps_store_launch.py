#!/usr/bin/python3 -IB
"""S800 launch bridge. No per-user service and no startup process."""
from pathlib import Path
from urllib.parse import urlsplit,unquote
import os,re,sys,subprocess as sp,stat
STORE=Path(__file__).resolve().parent
BASE=Path('/opt/s800-office')
sys.path[:0]=[str(STORE),'/opt/miniai-store']
import native_install,runtime17
import engine as store_engine
store_engine.compatible(store_engine.ni.meta('s800-wps'))
TREE=store_engine.ni.wps_tree(store_engine.ni.current('s800-wps'))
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
def focus_home46(api,home,run,ticket,rows,view,still_active=None):
    """Use the existing monitor's XWayland remap only for a buried login dialog."""
    api['notify_window'](view)
    if len(rows)!=3 or not view.dialog or not view.parent or view.active:return
    if api['choose'](rows)!=view or not any(v.wid==view.parent and v.modal for v in rows):return
    import time,ctypes as c
    time.sleep(.20)
    def buried():
        if api['current'](home,run,ticket)!=ticket:return False
        latest=api['views'](ticket)
        return (len(latest)==3 and api['choose'](latest)==view and
                latest[-1].wid!=view.wid and any(v.wid==view.parent and v.modal for v in latest))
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
        if still_active and not still_active():return
        x.XUnmapWindow(display,view.wid)
        x.XSync(display,0)
        try:time.sleep(.06)
        finally:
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
            if not (node/'exe').samefile(TREE/Path(api['APP']).relative_to('/opt')):return None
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
    api=runpy.run_path(str(STORE/'wps_store_recovery.py'))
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

def focus_writer82(host,birth):
    """Reattach Qt's input context only for WPS's orphaned editor focus."""
    import ctypes as c, os, runpy, select, time
    from pathlib import Path
    api=runpy.run_path(str(Path(__file__).with_name('wps_store_recovery.py')))
    home,run=api['start']()
    broker=os.pidfd_open(host)
    if api['info'](host)[3]!=birth:return
    x=c.CDLL('libX11.so.6')
    def fn(name,result,*types):
        f=getattr(x,name)
        f.argtypes=list(types)
        f.restype=result
        return f
    p,w,n=c.c_void_p,c.c_ulong,c.c_int
    # A child may disappear between two X requests. Never retry a stale ID.
    handler=c.CFUNCTYPE(n,p,p)(lambda *unused:0)
    fn('XSetErrorHandler',p,p)(handler)
    d=fn('XOpenDisplay',p,c.c_char_p)(None)
    if not d:return
    root=fn('XDefaultRootWindow',w,p)(d)
    connection=fn('XConnectionNumber',n,p)(d)
    pending=fn('XPending',n,p)
    event=fn('XNextEvent',n,p,p)
    focus=fn('XGetInputFocus',n,p,p,p)
    send=fn('XSendEvent',n,p,w,n,c.c_long,p)
    class ClientMessage(c.Structure):
        _fields_=[('type',n),('serial',w),('sent',n),('display',p),('window',w),
                  ('msg',w),('format',n),('data',c.c_long*5),('padding',c.c_long*18)]
    sync=fn('XSync',n,p,n)
    tree=fn('XQueryTree',n,p,w,p,p,p,p)
    free=fn('XFree',n,p)
    prop=fn('XGetWindowProperty',n,p,w,w,c.c_long,c.c_long,n,w,p,p,p,p,p)
    intern=fn('XInternAtom',w,p,c.c_char_p,n)
    keys=('WM_CLASS','WM_CLIENT_LEADER','_NET_WM_PID','_NET_ACTIVE_WINDOW',
          'WM_STATE','_NET_WM_WINDOW_TYPE','_NET_WM_WINDOW_TYPE_NORMAL',
          'WM_TRANSIENT_FOR','_NET_CLIENT_LIST_STACKING','_NET_WM_STATE',
          '_NET_WM_STATE_MODAL','_NET_WM_STATE_HIDDEN')
    atoms={k:intern(d,k.encode(),0) for k in keys}
    def get(win,key):
        data=p()
        count,kind,extra,fmt=w(),w(),w(),n()
        if prop(d,win,atoms[key],0,256,0,0,c.byref(kind),c.byref(fmt),
                c.byref(count),c.byref(extra),c.byref(data)) or not data.value:return ()
        try:
            if extra.value:return ()
            if fmt.value==8:return c.string_at(data,count.value)
            if fmt.value==32:return tuple(c.cast(data,c.POINTER(w))[:count.value])
            return ()
        finally:free(data)
    def parent(win):
        pp,rr,children,count=w(),w(),p(),n()
        if not tree(d,win,c.byref(rr),c.byref(pp),c.byref(children),c.byref(count)):return 0
        if children.value:free(children)
        return pp.value
    def current():
        win,how=w(),n()
        focus(d,c.byref(win),c.byref(how))
        return win.value
    office=b'wpsoffice\0wpsoffice\0'
    normal=atoms['_NET_WM_WINDOW_TYPE_NORMAL']
    excluded={atoms['_NET_WM_STATE_MODAL'],atoms['_NET_WM_STATE_HIDDEN']}
    # On a click the WPS container receives focus, but may omit XEMBED_FOCUS_IN.
    # Let the client retain real X focus. Only notify its own mapped embedded editor.
    def visible(win):
        attr=(n*80)()
        return attributes(d,win,attr) and attr[23]==2
    attributes=fn('XGetWindowAttributes',n,p,w,p)
    xembed=intern(d,b'_XEMBED',0)
    atoms['_XEMBED_INFO']=intern(d,b'_XEMBED_INFO',0)
    def children(win):
        pp,rr,kids,count=w(),w(),p(),n()
        if not tree(d,win,c.byref(rr),c.byref(pp),c.byref(kids),c.byref(count)):return ()
        if not kids.value:return ()
        try:
            if not 0<count.value<=12:return ()
            return tuple(c.cast(kids,c.POINTER(w))[:count.value])
        finally:free(kids)
    def target(cur,active):
        if cur in (0,1,root) or cur!=active or get(cur,'WM_CLASS')!=office:return
        if get(cur,'WM_STATE') not in ((),(0,0)) or get(cur,'WM_TRANSIENT_FOR'):return
        pid,leader=get(cur,'_NET_WM_PID'),get(cur,'WM_CLIENT_LEADER')
        if len(pid)!=1 or pid[0]<2 or len(leader)!=1 or not leader[0]:return
        kids=children(cur)
        if len(kids)!=1:return
        editor=kids[0]
        if get(editor,'WM_CLASS') not in (b'wps\0wps\0',b'et\0et\0'):return
        if get(editor,'_XEMBED_INFO')!=(0,1) or not visible(editor):return
        if get(editor,'WM_TRANSIENT_FOR') or get(editor,'WM_STATE'):return
        if normal not in get(editor,'_NET_WM_WINDOW_TYPE'):return
        stack=get(root,'_NET_CLIENT_LIST_STACKING')
        if not stack:return
        win=cur
        for depth in range(7):
            if win in (0,1,root) or not visible(win):return
            if (get(win,'WM_CLASS')!=office or get(win,'WM_CLIENT_LEADER')!=leader or
                    get(win,'_NET_WM_PID')!=pid or get(win,'WM_TRANSIENT_FOR')):return
            if win in stack:
                if depth<2 or win!=stack[-1] or get(win,'WM_STATE')[:1]!=(1,):return
                if normal not in get(win,'_NET_WM_WINDOW_TYPE'):return
                if excluded.intersection(get(win,'_NET_WM_STATE')):return
                return editor,pid[0]
            if get(win,'WM_STATE') not in ((),(0,0)):return
            win=parent(win)

    # Pin the verified WPS process as well as the sandbox. Reusing these
    # descriptors keeps /proc walks out of the click-to-type path.
    pinned=None
    def ours(pid):
        nonlocal pinned
        if pinned:
            if not select.select([pinned[1]],[],[],0)[0]:return pinned[0]==pid
            os.close(pinned[1])
            pinned=None
        ticket=api['current'](home,run)
        if not ticket or ticket[:2]!=(host,birth):return False
        try:
            fd=os.pidfd_open(ticket.process)
            try:
                proc,_,_,stamp=api['info'](ticket.process)
                if stamp!=ticket.started or api['private_pid'](proc)!=pid:return False
                pinned=pid,fd
            finally:
                if not pinned:os.close(fd)
            return True
        except (OSError,ValueError,StopIteration):return False

    # A transient can be in the X11 stack but lack a Wayland surface. The
    # foreground editor then waits for an invisible, modal dialog. Restrict
    # recovery to the same verified WPS sandbox. No titles or text are read.
    def xclients(disp,ids):
        import ctypes as c
        cc=c.CDLL('libX11-xcb.so.1')
        cr=c.CDLL('libxcb-res.so.0')
        libc=c.CDLL(None)
        u,p=c.c_uint32,c.c_void_p
        class Spec(c.Structure):
            _fields_=[('client',u),('mask',u)]
        class Cookie(c.Structure):
            _fields_=[('sequence',u)]
        class Iterator(c.Structure):
            _fields_=[('data',p),('rem',c.c_int),('index',c.c_int)]
        def fn(lib,name,out,*args):
            a=getattr(lib,name);a.restype=out;a.argtypes=args;return a
        conn=fn(cc,'XGetXCBConnection',p,p)(disp)
        if not conn:return ()
        query=fn(cr,'xcb_res_query_client_ids',Cookie,p,u,p)
        reply=fn(cr,'xcb_res_query_client_ids_reply',p,p,Cookie,p)
        items=fn(cr,'xcb_res_query_client_ids_ids_iterator',Iterator,p)
        size=fn(cr,'xcb_res_client_id_value_value_length',c.c_int,p)
        value=fn(cr,'xcb_res_client_id_value_value',c.POINTER(u),p)
        free=fn(libc,'free',None,p)
        result=[]
        for wid in ids:
            err=p()
            spec=Spec(wid,2)
            cookie=query(conn,1,c.byref(spec))
            data=reply(conn,cookie,c.byref(err))
            try:
                if not data or err.value:return ()
                it=items(data)
                if it.rem!=1 or not it.data or size(it.data)!=1:return ()
                got=value(it.data)
                if not got or got[0]<2:return ()
                result.append(got[0])
            finally:
                if data:free(data)
                if err.value:free(err)
        return tuple(result)
    def owner_ids(ids):
        try:
            return xclients(d,ids)
        except (AttributeError,OSError,ValueError,OverflowError):
            return ()
    def wm_ready():
        wm=get(root,'_NET_SUPPORTING_WM_CHECK')
        return (len(wm)==1 and wm[0]>1 and get(wm[0],'_NET_SUPPORTING_WM_CHECK')==wm and
                get(wm[0],'_NET_WM_NAME')==b'wlroots wm')
    def client_list():
        # Missing, non-window, truncated, empty or malformed never means
        # that a client is absent. Only trust a complete, typed property.
        data=p()
        count,kind,extra,fmt=w(),w(),w(),n()
        code=prop(d,root,atoms['_NET_CLIENT_LIST'],0,512,0,33,c.byref(kind),c.byref(fmt),
                  c.byref(count),c.byref(extra),c.byref(data))
        try:
            if (code or not data.value or kind.value!=33 or fmt.value!=32 or
                    extra.value or not 1<=count.value<=512):
                return ()
            return tuple(c.cast(data,c.POINTER(w))[:count.value])
        finally:
            if data.value:free(data)
    def owner_window(window, pid, leader):
        return (visible(window) and get(window,'WM_CLASS')==office and
                get(window,'_NET_WM_PID')==pid and
                get(window,'WM_CLIENT_LEADER')==leader and not get(window,'WM_TRANSIENT_FOR'))
    def embedded_editor(window,dialog):
        # The pinned desktop build has at most two levels of XEmbed
        # containers below the active tab. Never walk unrelated windows.
        kind=get(dialog,'WM_CLASS')
        leader=get(dialog,'WM_CLIENT_LEADER')
        pid=get(dialog,'_NET_WM_PID')
        if kind not in (b'wps\0wps\0',b'et\0et\0',b'wpp\0wpp\0'):return
        if len(pid)!=1 or pid[0]<=1 or len(leader)!=1 or leader[0]<=1:return
        direct=children(window)
        if len(direct)>4:return
        matches=[]
        for child in direct:
            if not visible(child):continue
            if get(child,'WM_CLASS')==office:
                if not owner_window(child,get(window,'_NET_WM_PID'),get(window,'WM_CLIENT_LEADER')):continue
                group=children(child)
            else:
                group=(child,)
            for inner in group:
                if not visible(inner) or get(inner,'WM_CLASS')!=kind:continue
                if (get(inner,'WM_CLIENT_LEADER')==leader and get(inner,'_NET_WM_PID')==pid and
                    get(inner,'_XEMBED_INFO')==(0,1) and not get(inner,'WM_STATE') and
                    not get(inner,'WM_TRANSIENT_FOR') and normal in get(inner,'_NET_WM_WINDOW_TYPE')):
                    matches.append(inner)
        if len(matches)==1:return matches[0],kind.split(b'\0')[0].decode('ascii'),pid[0]
    def modal_match(cur,active):
        if (len(active)!=1 or cur in (0,1,root) or active[0] in (0,1,root) or
                get(active[0],'WM_CLASS')!=office):return
        tab=active[0]
        if cur!=tab and parent(cur)!=tab:return
        stack=get(root,'_NET_CLIENT_LIST_STACKING')
        if not stack:return
        clients=client_list()
        if not clients or len(stack)>160:return
        missing=[item for item in stack if item not in clients]
        if not missing or len(missing)>6:return
        # A missing dialog can be immediately above its owner on restack.
        # Never look through an unrelated window. Verify the exact pair below.
        top_missing=stack[-1] if stack[-1] not in clients else None
        if top_missing is not None:
            if len(stack)<2 or stack[-2] not in clients:return
            main=stack[-2]
        else:
            main=stack[-1]
        if not wm_ready():return
        leader=get(main,'WM_CLIENT_LEADER')
        pid=get(main,'_NET_WM_PID')
        if len(pid)!=1 or pid[0]<=1 or len(leader)!=1 or leader[0]<=1:return
        if (not owner_window(main,pid,leader) or get(main,'WM_STATE')[:1]!=(1,) or
                normal not in get(main,'_NET_WM_WINDOW_TYPE') or
                excluded.intersection(get(main,'_NET_WM_STATE'))):return
        node=tab
        for _ in range(6):
            if node==main:break
            if node in (0,1,root) or not owner_window(node,pid,leader):return
            node=parent(node)
        if node!=main:return
        modals=[item for item in stack if item!=main and get(item,'WM_TRANSIENT_FOR')==(main,)
                and atoms['_NET_WM_STATE_MODAL'] in get(item,'_NET_WM_STATE') and visible(item)]
        if len(modals)!=1 or modals[0] not in missing:return
        item=modals[0]
        if top_missing is not None and top_missing!=item:return
        if (parent(item)!=root or get(item,'WM_STATE')[:1]!=(1,) or
                get(item,'_NET_WM_WINDOW_TYPE')[:1]!=(atoms['_NET_WM_WINDOW_TYPE_DIALOG'],) or
                get(item,'_NET_WM_STATE')!=(atoms['_NET_WM_STATE_MODAL'],)):return
        if tab==main:
            if cur!=main:return
            pick=tab_of(main,item,pid,leader)
            if not pick:return
            tab,match=pick
        else:
            match=embedded_editor(tab,item)
        if match:return (main,tab,cur,item,pid[0],*match)
    def same_editor(match):
        main,tab,cur,item,host_pid,editor,kind,local_pid=match
        if not ours(host_pid):return False
        ids=owner_ids([main,tab,cur,item,editor])
        if len(ids)!=5 or not(ids[0]==ids[1]==ids[2] and ids[3]==ids[4]):return False
        try:
            proc,comm,ppid,stamp=api['info'](ids[3])
            main_proc,who,supervisor,started=api['info'](ids[0])
            sup,super_name,outer,_=api['info'](supervisor)
            return (comm=='('+kind+')' and who=='(wpsoffice)' and ppid==supervisor and outer==host and
                    super_name=='(perl)' and api['private_pid'](sup)==1 and
                    api['private_pid'](proc)==local_pid and api['private_pid'](main_proc)==host_pid and
                    (proc/'ns/pid').samefile(main_proc/'ns/pid') and
                    (proc/'exe').samefile(api['TREE']/('kingsoft/wps-office/office6/'+kind)) and
                    not select.select([broker,pinned[1]],[],[],0)[0])
        except (OSError,ValueError,IndexError,StopIteration):
            return False
    def restore_dialog(match):
        if not same_editor(match):return False
        if modal_match(current(),get(root,'_NET_ACTIVE_WINDOW'))!=match:return False
        main,tab,cur,item=match[:4]
        # tab_of resolves an embedded editor without changing the active XID.
        # Match the actual focus path a second time, including the host case.
        expected=main if cur==main else tab
        clients=client_list()
        if (not clients or main not in clients or item in clients or
                not visible(item) or get(item,'WM_TRANSIENT_FOR')!=(main,) or
                get(root,'_NET_ACTIVE_WINDOW')!=(expected,) or current()!=cur):
            return False
        unmap(d,item)
        remap(d,item)
        sync(d,0)
        return True
    unmap=fn('XUnmapWindow',n,p,w)
    remap=fn('XMapRaised',n,p,w)
    for key in ('_NET_CLIENT_LIST','_NET_SUPPORTING_WM_CHECK','_NET_WM_NAME',
                '_NET_WM_WINDOW_TYPE_DIALOG'):
        atoms[key]=intern(d,key.encode(),0)
    # On this build the sign-in panel may be a sibling NORMAL window.
    # Match the fixed Qt frame, its inset web view and its controls. Never
    # trust geometry alone, process numbers inside different sandboxes can match.
    def box95(win):
        attr=(n*80)()
        if attributes(d,win,attr) and attr[23]==2:return tuple(attr[:4])
        return ()
    def covered95(cur,active):
        if cur in (0,1,root) or active!=(cur,):return
        stack=get(root,'_NET_CLIENT_LIST_STACKING')
        if len(stack)<2 or stack[-1]!=cur or get(cur,'WM_CLASS')!=office:return
        pid=get(cur,'_NET_WM_PID')
        leader=get(cur,'WM_CLIENT_LEADER')
        if len(pid)!=1 or len(leader)!=1 or not leader[0]:return
        def managed(i):
            return (get(i,'WM_CLASS')==office and get(i,'_NET_WM_PID')==pid and
                    get(i,'WM_CLIENT_LEADER')==leader and get(i,'WM_STATE')[:1]==(1,) and
                    atoms['_NET_WM_STATE_HIDDEN'] not in get(i,'_NET_WM_STATE') and visible(i))
        if not managed(cur) or not managed(stack[-2]):return
        panel=stack[-2]
        def is_dialog(i):
            return atoms['_NET_WM_WINDOW_TYPE_DIALOG'] in get(i,'_NET_WM_WINDOW_TYPE')
        # Older login UI: shell -> modal overlay -> actual dialog.
        branch=None
        for item in stack[-3:-1]:
            if not is_dialog(item) or not managed(item):continue
            pr=get(item,'WM_TRANSIENT_FOR')
            if len(pr)!=1 or pr[0] not in stack[-3:] or not managed(pr[0]):continue
            if get(pr[0],'WM_TRANSIENT_FOR') and atoms['_NET_WM_STATE_MODAL'] in get(pr[0],'_NET_WM_STATE'):
                base=get(pr[0],'WM_TRANSIENT_FOR')
                if (len(base)==1 and {base[0],pr[0],item}==set(stack[-3:]) and
                        managed(base[0]) and not get(base[0],'WM_TRANSIENT_FOR')):
                    branch=(base[0],pr[0],item)
                    break
            elif (pr==(cur,) and item==panel and not get(cur,'WM_TRANSIENT_FOR') and
                  atoms['_NET_WM_STATE_MODAL'] in get(item,'_NET_WM_STATE')):
                branch=(cur,item)
        if branch is None:
            if not all(owner_window(i,pid,leader) and normal in get(i,'_NET_WM_WINDOW_TYPE')
                       for i in (cur,panel)):return
            shell,frame=box95(cur),box95(panel)
            if not shell or frame[2:]!=(800,600) or shell[2]<900 or shell[3]<620:return
            if any(abs(2*(shell[k]-frame[k])+shell[k+2]-frame[k+2])>10 for k in (0,1)):return
            kids=children(panel)
            if len(kids)!=2 or not all(owner_window(i,pid,leader) for i in kids):return
            shape={box95(i):i for i in kids}
            inset=shape.get((1,1,798,598))
            if not inset or (698,0,102,40) not in shape:return
            if not any(box95(k)==(0,0,800,600) and owner_window(k,pid,leader) for k in children(inset)):return
            branch=(cur,panel)
        if not ours(pid[0]):return
        clients=client_list()
        if not all(i in clients for i in branch):return
        ids=owner_ids(branch)
        if len(ids)!=len(branch) or len(set(ids))!=1:return
        ticket=api['current'](home,run)
        if not ticket or ticket[:2]!=(host,birth) or ids[0]!=ticket.process:return
        return cur,branch,ticket
    pending95=None
    raised95=None
    count95=0
    due95=0.0
    def poll95(cur,active):
        nonlocal pending95,raised95,count95,due95
        now=time.monotonic()
        match=covered95(cur,active)
        if not match:
            pending95=None
            due95=0.0
            if raised95 and raised95 not in get(root,'_NET_CLIENT_LIST_STACKING'):
                raised95=None
            return
        main,branch,ticket=match
        item=branch[-1]
        if item!=raised95:
            raised95=item
            count95=0
        if count95>=2:
            due95=0.0
            return
        if match!=pending95:
            pending95=match
            due95=now+.14
            return
        if now<due95:return
        pending95=None
        due95=0.0
        if covered95(current(),get(root,'_NET_ACTIVE_WINDOW'))!=match:return
        if len(branch)==3:
            rows=api['views'](ticket)
            view=api['choose'](rows)
            if len(rows)!=3 or not view or view.wid!=item:return
            if covered95(current(),get(root,'_NET_ACTIVE_WINDOW'))!=match:return
            focus_home46(api,home,run,ticket,rows,view,
                         lambda:covered95(current(),get(root,'_NET_ACTIVE_WINDOW'))==match)
        else:
            api['notify_window'](api['View'](item,0,0,False,False,False,False))
        count95+=1
    pending_dialog=None
    blocked_dialog=None
    attempts=0
    check_after=0.0
    def poll_dialog(cur,active):
        nonlocal pending_dialog,check_after,blocked_dialog,attempts
        check_after=0.0
        match=modal_match(cur,active)
        if not match:
            pending_dialog=None
            # A real, managed dialog ends the incident. WPS can reuse its XID.
            # Losing focus or minimizing alone must not reset the retry limit.
            if blocked_dialog is not None and blocked_dialog in client_list():
                blocked_dialog=None
                attempts=0
            return
        if match[3]!=blocked_dialog:
            blocked_dialog=match[3]
            attempts=0
        if attempts>=2:return
        now=time.monotonic()
        if not pending_dialog or match!=pending_dialog[0]:
            pending_dialog=(match,now)
            check_after=now+.24
            return
        if now-pending_dialog[1]<.24:
            check_after=pending_dialog[1]+.24
            return
        pending_dialog=None
        if restore_dialog(match):
            # An owner check or a focus race that prevented any action is
            # not a remap. Retain the two-remap cap for each missing dialog.
            attempts+=1
            check_after=now+.18
    class PropertyChange(c.Structure):
        _fields_=[('type',n),('serial',w),('sent',n),('display',p),('window',w),
                  ('atom',w),('time',w),('state',n)]
    def stack_probe(ev,deadline,confirm):
        # Keep the earliest wake-up. A burst of restacks must not keep
        # rescheduling a pending confirmation, or cause a scan per event.
        if (ev.window!=root or ev.sent or ev.state!=0 or
                ev.atom!=atoms['_NET_CLIENT_LIST_STACKING'] or confirm):
            return deadline
        return min(deadline,time.monotonic()+.035)
    next_dialog=0.0

    # When closing a modal, WPS sometimes returns focus to its top-level
    # shell instead of to the tab. Remember only a verified, foreground
    # modal. Never act on an arbitrary shell focus (ribbon, home, etc).
    def tab_of(main,dialog,pid,leader):
        # Pinned single-document host: frame, stack, active tab.
        nodes=(main,)
        for _ in range(3):
            nodes=tuple(k for base in nodes for k in children(base)
                        if owner_window(k,pid,leader) and
                        not get(k,'WM_STATE') and normal in get(k,'_NET_WM_WINDOW_TYPE'))
            if not nodes or len(nodes)>4:return
        hits=[]
        for node in nodes:
            match=embedded_editor(node,dialog)
            if match:hits.append((node,match))
        if len(hits)==1:return hits[0]
    def remember_modal(item):
        if get(item,'WM_CLASS') not in (b'wps\0wps\0',b'et\0et\0'):return
        if (parent(item)!=root or not visible(item) or
                get(item,'WM_STATE')[:1]!=(1,) or
                get(item,'_NET_WM_WINDOW_TYPE')[:1]!=(atoms['_NET_WM_WINDOW_TYPE_DIALOG'],) or
                set(get(item,'_NET_WM_STATE'))!={atoms['_NET_WM_STATE_MODAL'],focused}):return
        base=get(item,'WM_TRANSIENT_FOR')
        if len(base)!=1 or not wm_ready():return
        main=base[0]
        stack=get(root,'_NET_CLIENT_LIST_STACKING')
        clients=client_list()
        if (not clients or stack[-2:]!=(main,item) or main not in clients or item not in clients or
                get(main,'WM_STATE')[:1]!=(1,) or normal not in get(main,'_NET_WM_WINDOW_TYPE') or
                excluded.intersection(get(main,'_NET_WM_STATE'))):return
        pid=get(main,'_NET_WM_PID')
        leader=get(main,'WM_CLIENT_LEADER')
        if (len(pid)!=1 or len(leader)!=1 or pid[0]<=1 or leader[0]<=1 or
                not owner_window(main,pid,leader)):return
        pick=tab_of(main,item,pid,leader)
        if not pick:return
        tab,app=pick
        match=(main,tab,main,item,pid[0],*app)
        if same_editor(match):return match
    def return_target(match):
        main,tab,_,item,pid,editor,kind,inner=match
        stack=get(root,'_NET_CLIENT_LIST_STACKING')
        clients=client_list()
        if (not stack or stack[-1]!=main or main not in clients or item in stack or
                item in clients or visible(item) or not wm_ready() or
                get(main,'WM_STATE')[:1]!=(1,) or get(main,'_NET_WM_STATE')!=(focused,) or
                normal not in get(main,'_NET_WM_WINDOW_TYPE')):return
        if any(k!=main and get(k,'WM_TRANSIENT_FOR')==(main,) and visible(k) for k in stack):return
        leader=get(main,'WM_CLIENT_LEADER')
        if len(leader)!=1 or not owner_window(main,(pid,),leader):return
        if tab_of(main,editor,(pid,),leader)!=(tab,(editor,kind,inner)):return
        # The dialog no longer exists. Reconfirm the same live editor and
        # the verified host without trusting the former dialog's XID.
        if not same_editor((main,tab,main,editor,pid,editor,kind,inner)):return
        if (current()!=main or get(root,'_NET_ACTIVE_WINDOW')!=(main,) or
                get(root,'_NET_CLIENT_LIST_STACKING')[-1:]!=(main,) or
                not visible(editor) or select.select([broker,pinned[1]],[],[],0)[0]):return
        return editor
    def deliver_embed(editor):
        msg=ClientMessage()
        msg.type=33
        msg.display=d
        msg.window=editor
        msg.msg=xembed
        msg.format=32
        msg.data[1]=4  # XEMBED_FOCUS_IN, XEMBED_FOCUS_CURRENT
        send(d,editor,0,0,c.byref(msg))
        sync(d,0)
    focused=intern(d,b'_NET_WM_STATE_FOCUSED',0)
    returning=None
    return_at=0.0
    def observe_return(cur,active,changed):
        nonlocal returning,return_at,last_delivery
        if not returning and not changed:return
        if returning:
            main,_,_,item=returning[:4]
            if active==(item,) and not return_at:return
            if active==(main,) and cur==main:
                tick=time.monotonic()
                if not return_at:
                    return_at=tick+.032
                    return
                if tick<return_at:return
                prev,stamp=returning,return_at
                returning,return_at=None,0.0
                if tick-stamp>.24:return
                dest=return_target(prev)
                if dest:
                    deliver_embed(dest)
                    last_delivery=(dest,time.monotonic())
                return
            returning,return_at=None,0.0
        if len(active)==1 and cur==active[0] and cur not in (0,1,root):
            returning=remember_modal(cur)

    # Only watch property changes and focus transitions. Never subscribe
    # to key events or inspect document contents. Exit with the sandbox.
    listen=fn('XSelectInput',n,p,w,c.c_long)
    listen(d,root,1<<22)
    buf=(c.c_long*24)()
    last=None
    watched=0
    retry=0
    last_delivery=(0,0)
    while True:
        delay=.012 if retry else .5
        wake=min(next_dialog,check_after) if check_after else next_dialog
        if due95:wake=min(wake,due95)
        if return_at:wake=min(wake,return_at)
        delay=min(delay,max(0.0,wake-time.monotonic()))
        ready=select.select([broker,connection],[],[],0 if pending(d) else delay)[0]
        if broker in ready:return
        changed=False
        while pending(d):
            event(d,c.byref(buf))
            event_type=c.cast(buf,c.POINTER(n))[0]
            if event_type in (9,10):changed=True
            elif event_type==28:
                change=PropertyChange.from_buffer(buf)
                next_dialog=stack_probe(change,next_dialog,check_after)
        cur=current()
        active=get(root,'_NET_ACTIVE_WINDOW')
        # Do not wait for a FocusIn when an invisible dialog prevented one.
        # Coalesce restacks, retain a .5 s fallback and a 240 ms confirmation.
        tick=time.monotonic()
        if tick>=next_dialog or (due95 and tick>=due95):poll95(cur,active)
        if tick>=next_dialog or (check_after and tick>=check_after):
            next_dialog=tick+.5
            poll_dialog(cur,active)
        observe_return(cur,active,(cur,active)!=last or changed)
        if (cur,active)==last and not changed and not retry:continue
        if (cur,active)!=last or changed:retry=0
        last=cur,active
        if len(active)!=1 or active[0] in (0,1,root):continue
        act=active[0]
        if get(act,'WM_CLASS')!=office:continue
        if act!=watched:
            if watched:listen(d,watched,0)
            listen(d,act,1<<21)
            watched=act
        if cur!=act:
            retry=retry+1 if retry<3 else 0
            continue
        retry=0
        match=target(cur,act)
        if not match:continue
        editor,pid=match
        if not ours(pid):continue
        if last_delivery[0]==editor and time.monotonic()-last_delivery[1]<.018:continue
        if (current()!=cur or get(root,'_NET_ACTIVE_WINDOW')!=active or
                parent(editor)!=cur or select.select([broker,pinned[1]],[],[],0)[0]):continue
        deliver_embed(editor)
        last_delivery=(editor,time.monotonic())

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
                # The stacking list ends at the frontmost window. Do not
                # start another hub when several documents are already open.
                api['notify_window'](rows[-1])
                return True
            if age(ticket.started)>=9 or time.monotonic()>=end:
                if age(ticket.started)<30 and not seen_home46(api,run,ticket):return True
                return False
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
    check(tokens and tokens[0] in ('wpsoffice','wps','et','wpp','wpspdf'),'未识别的应用')
    name=tokens[0]
    chat=name in ('wechat','qq')
    check(len(tokens)<=33 and (not chat or len(tokens)==1),'请从程序中选择文件')
    app=name if chat else 'kingsoft'
    gui={'wechat':'/opt/wechat/wechat','qq':'/opt/QQ/qq'}.get(name,'/opt/kingsoft/wps-office/office6/'+name)
    check((TREE/Path(gui).relative_to('/opt')).is_file() and (BASE/'release.json').is_file(),'安装文件不完整')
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
          '--ro-bind',IMAGE,'/','--ro-bind',TREE,'/opt','--dev','/dev','--proc','/proc','--ro-bind','/sys','/sys',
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
        # WPS honors even a weak Chinese prepend ahead of explicit document
        # fonts. Preserve generic aliases without overriding named typefaces.
        args+=['--ro-bind',STORE/'wps-zh90.conf','/etc/fonts/conf.d/65-m6-zh.conf']
        env.update(XDG_SESSION_TYPE='x11',LD_PRELOAD='/usr/lib/aarch64-linux-gnu/libfreetype.so.6:/usr/lib/aarch64-linux-gnu/libm.so.6:/usr/lib/aarch64-linux-gnu/libstdc++.so.6')
        env.pop('WAYLAND_DISPLAY',None)
        # The Qt5 IBus plugin normally looks up a host PID and machine-id
        # inside the private PID namespace. Use the session IBus portal.
        # Qt 5.12 dispatches CommitText through its event loop. Blocking in
        # filterEvent allowed Return/Tab to beat an already committed word
        # when XCB had more key events pending. Keep the focus watcher below.
        env.update(QT_IM_MODULE='ibus',IBUS_USE_PORTAL='1',QT_XCB_NO_MITSHM='1',IBUS_ENABLE_SYNC_MODE='0',
                   QT_OPENGL='software',QT_QUICK_BACKEND='software',
                   QTWEBENGINE_CHROMIUM_FLAGS='--disable-gpu --disable-gpu-compositing')
        import socket,fcntl,time
        with (state/'starting').open('a+') as guard:
            fcntl.flock(guard,fcntl.LOCK_EX)
            prefs=profile/'.config/Kingsoft'
            if not prefs.exists():
                try:
                    with (private(prefs)/'Office.conf').open('xb') as first:
                        first.write(b'[6.0]\ncommon\\do_not_detect_file_association_while_startup=true\n')
                except FileExistsError:pass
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
                policy=runpy.run_path(str(STORE/'wps_store_requests.py'))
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
            try:
                sp.Popen([sys.executable,'-IB',str(Path(__file__).resolve()),'--watch-writer82',
                          str(os.getpid()),Path('/proc/self/stat').read_text().split()[21]],
                         stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,close_fds=True)
            except OSError:pass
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
    if len(sys.argv)==4 and sys.argv[1]=='--watch-writer82':
        try:focus_writer82(*map(int,sys.argv[2:]))
        except (OSError,ValueError,RuntimeError,IndexError,AttributeError):pass
        sys.exit(0)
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
