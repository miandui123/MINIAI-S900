#!/usr/bin/python3 -IB
"""S800 apps. The menu starts these on demand. Never starts a system service."""
import os,re,sys,subprocess as sp,runpy,fcntl
from pathlib import Path as P
from urllib.parse import urlsplit
base=P('/opt/s800-workstation')
image=base/'runtime'
office=P('/opt/s800-office')
bridge=runpy.run_path(str(office/'launch.py'))
check=bridge['check']
private=bridge['private']
ours=bridge['ours']
desk=bridge['DESK']; rdir=bridge['RUN']
vendor={
 'localsend':('LocalSend','/opt/localsend_app/localsend_app','org.localsend.localsend_app'),
 'rustdesk':('RustDesk','/usr/share/rustdesk/rustdesk','rustdesk'),
 'wemeet':('腾讯会议','/opt/wemeet/wemeetapp.sh','wemeetapp'),
 'feishu':('飞书','/usr/bin/bytedance-feishu-stable','bytedance-feishu'),
 'ding':('钉钉','/opt/apps/com.alibabainc.dingtalk/files/9.0.0-Release.261201001/com.alibabainc.dingtalk','com.alibabainc.dingtalk'),
 'netdisk':('百度网盘','/opt/baidunetdisk/baidunetdisk','baidunetdisk')}
def chrome(args):
    check(len(args)<=32,'请减少同时打开的网址数量')
    for value in args:
        check(0<len(value)<=8192 and not re.search(r'[\x00-\x1f]',value),'链接不可用')
        url=urlsplit(value)
        check((url.scheme in ('https','http') and url.netloc) or
              (url.scheme=='file' and not url.netloc and url.path.startswith('/')) or
              (not url.scheme and P(value).is_absolute() and P(value).is_file()),'不支持该类型的链接')
    os.execv('/usr/bin/chromium',['chromium','--no-first-run','--no-default-browser-check','--lang=zh-CN',
         '--ozone-platform=wayland','--enable-wayland-ime','--disable-background-mode',*args])
def existing(state,profile,display,cls):
    with (state/'launch.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        record=state/'process'
        try:
            pid,ticks=map(int,record.read_text().split())
            proc=P('/proc')/str(pid)
            match=(pid>1 and proc.stat().st_uid==1000 and int((proc/'stat').read_text().split()[21])==ticks and
                   (proc/'comm').read_text().strip() in ('bwrap','app','python3') and
                   any(k in (proc/'cmdline').read_bytes().split(b'\0') for k in
                       [os.fsencode(profile),os.fsencode(base/'app')]))
        except (OSError,ValueError,IndexError):
            match=False
        if match:
            runpy.run_path(str(office/'single.py'))['restore'](cls,pid,display)
            return True
        record.write_text(f"{os.getpid()} "+P('/proc/self/stat').read_text().split()[21])
        return False
def settings(profile):
    for d in ['.config','.cache','.local/share']:
        private(profile/d)
    for en,cn in zip(('Desktop','Documents','Downloads','Pictures','Videos','Music','Public','Templates'),bridge['DOCS']):
        path=profile/en
        if not path.exists() and not path.is_symlink():path.symlink_to(cn)
    xdg=profile/'.config/user-dirs.dirs'
    if not xdg.exists() and not xdg.is_symlink():
        with xdg.open('x') as f:
            for key,n in zip(('DESKTOP','DOCUMENTS','DOWNLOAD','PICTURES','VIDEOS','MUSIC','PUBLICSHARE','TEMPLATES'),bridge['DOCS']):
                f.write('XDG_'+key+'_DIR="$HOME/'+n+'"\n')
def filtered_bus(bus,state,args):
    # For legacy cloud software, share only notification, browser and tray services.
    # The descriptor is held by bubblewrap and closes along with the application.
    import socket
    local=state/'session-proxy'
    if local.exists() or local.is_symlink():
        check(ours(local) and local.is_socket(),'会话代理目录异常')
        local.unlink()
    fd,peer=socket.socketpair()
    worker=sp.Popen([str(base/'xdg-dbus-proxy'),'--fd='+str(peer.fileno()),'unix:path='+str(bus),
        str(local),'--filter','--talk=org.freedesktop.Notifications','--talk=org.kde.StatusNotifierWatcher',
        '--talk=cn.tsingwin.S800.OpenLink'],pass_fds=(peer.fileno(),),stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL)
    peer.close()
    fd.settimeout(3)
    check(fd.recv(1) and worker.poll() is None and local.is_socket(),'桌面会话连接失败')
    fd.set_inheritable(True)
    args.extend(['--sync-fd',str(fd.detach())])
    return local
def remote_defaults(profile):
    # A new profile always starts with the remote service off. No managed password.
    cfg=private(profile/'.config/rustdesk')/'RustDesk2.toml'
    if not cfg.exists() and not cfg.is_symlink():
        with cfg.open('x') as fp:
            fp.write("[options]\nstop-service = 'Y'\napprove-mode = 'click'\nverification-method = 'use-temporary-password'\nallow-only-conn-window-open = 'Y'\nenable-lan-discovery = 'N'\n")
def main(key,overlay):
    os.umask(0o077)
    home,run,bus,disp,x,x11,qa=bridge['desktop']()
    check(base.stat().st_uid==0 and not base.stat().st_mode&0o022 and (base==P('/opt/s800-workstation') or
        (qa and re.fullmatch(r'/opt/\.s800-apps\.[a-zA-Z0-9]{8}/out',str(base)))),'应用目录异常')
    check(key in vendor,'未知应用')
    name,exe,cls=vendor[key]
    state=private(run/('s800-tool-'+key))
    profile=private(private(home/'.local/share/s800-workstation')/key)
    if existing(state,profile,disp,cls):return
    settings(profile)
    for d in ('run','tmp'):private(state/d)
    if key=='rustdesk':remote_defaults(profile)
    args=['/usr/bin/bwrap','--new-session','--unshare-pid','--unshare-ipc',
          '--ro-bind',image,'/',*overlay,'--proc','/proc','--dev','/dev','--ro-bind','/sys','/sys',
          '--tmpfs','/dev/shm','--tmpfs','/run','--bind',state/'run',rdir,'--bind',state/'tmp','/tmp',
          '--ro-bind','/etc/resolv.conf','/etc/resolv.conf','--ro-bind','/usr/share/fonts','/usr/share/fonts/m6',
          '--bind',profile,desk,'--ro-bind',bus,rdir/'bus','--ro-bind',x11,x11,
          '--ro-bind',image/'usr/local/bin/xdg-open','/usr/bin/xdg-open']
    # Tencent's X11 preview uses MIT-SHM even with QT_X11_NO_MITSHM.
    # Isolating IPC freezes live video on this Xwayland session.
    if key=='wemeet':args.remove('--unshare-ipc')
    if key=='netdisk':
        proxy=filtered_bus(bus,state,args)
        args[args.index(bus)]=proxy
    if qa and key in ('localsend','rustdesk'):args+=['--unshare-net']
    env=dict(USER='m6',LOGNAME='m6',HOME=str(desk),SHELL='/bin/bash',PATH='/usr/local/bin:/usr/bin:/bin',
             LANG='zh_CN.UTF-8',LANGUAGE='zh_CN:zh',TZ='Asia/Shanghai',XDG_RUNTIME_DIR=str(rdir),
             XDG_CURRENT_DESKTOP='XFCE',XDG_SESSION_TYPE='x11',DBUS_SESSION_BUS_ADDRESS='unix:path='+str(rdir/'bus'),
             DISPLAY=x,BROWSER='/usr/local/bin/xdg-open',GDK_BACKEND='x11',QT_QPA_PLATFORM='xcb',
             QT_X11_NO_MITSHM='1',NO_AT_BRIDGE='1',GTK_IM_MODULE='simple',LIBGL_ALWAYS_SOFTWARE='1')
    for theme in ('S800-Pointer-A','S800-Pointer-B'):
        pt=home/'.local/share/icons'/theme
        if pt.is_dir() and pt.resolve()==pt:args.extend(['--ro-bind',pt,P('/usr/share/icons')/theme])
    if re.fullmatch('S800-Pointer-[AB]',os.environ.get('XCURSOR_THEME','')):env['XCURSOR_THEME']=os.environ['XCURSOR_THEME']
    if os.environ.get('XCURSOR_SIZE','').isdigit():env['XCURSOR_SIZE']=os.environ['XCURSOR_SIZE']
    if key=='netdisk':
        # Share a dedicated downloads folder with the file manager.
        shared=home/'下载'/'百度网盘'
        check(ours(home/'下载') and shared.resolve()==shared,'下载目录异常')
        shared.mkdir(0o700,exist_ok=True)
        check(ours(shared) and shared.is_dir(),'网盘文件夹异常')
        args.extend(['--bind',shared,desk/'下载'])
        for n in ('BaiduNetdiskDownload','baidunetdiskdownload'):
            alias=profile/n
            if not alias.is_symlink() and not alias.exists():alias.symlink_to('下载')
    for n in bridge['DOCS']:
        if key=='netdisk':continue
        if n in ('桌面','公共','模板') or (key=='rustdesk' and n!='下载'):continue
        d=home/n
        if d.is_dir() and ours(d):args.extend(['--bind',d,desk/n])
    socket=run/'ibus-r5s'
    if socket.is_socket() and ours(socket):
        args+=['--ro-bind',socket,rdir/'ibus-r5s']
        env.update(GTK_IM_MODULE='ibus',QT_IM_MODULE='ibus',IBUS_ADDRESS='unix:path='+str(rdir/'ibus-r5s'),XMODIFIERS='@im=ibus')
    meeting=key in ('wemeet','ding','feishu')
    audio=run/'pulse/native'
    if (meeting or key=='rustdesk') and audio.is_socket() and ours(audio):
        args+=['--ro-bind',audio,rdir/'pulse/native']
        env['PULSE_SERVER']='unix:'+str(rdir/'pulse/native')
    if meeting and not qa:
        for v in P('/sys/class/video4linux').glob('video[0-9]*'):
            dev=P('/dev')/v.name
            if dev.is_char_device() and os.access(dev,os.R_OK|os.W_OK) and '/usb' in str(v.resolve()) and (v/'index').read_text().strip()=='0':
                args+=['--dev-bind',dev,dev]
                if key=='wemeet':
                    info=P('/run/udev/data')/f'c{os.major(dev.stat().st_rdev)}:{os.minor(dev.stat().st_rdev)}'
                    if info.is_file() and info.resolve()==info:args+=['--ro-bind',info,info]
    cwd=desk
    opts=[]
    if key in ('netdisk','feishu'):
        env.update(ELECTRON_OZONE_PLATFORM_HINT='x11')
        opts=['--ozone-platform=x11','--lang=zh-CN','--disable-gpu']
    if key=='netdisk':
        opts=['--lang=zh-CN','--disable-gpu','--in-process-gpu']
    if key=='ding':
        cwd=P(exe).parent
        env.update(QT_PLUGIN_PATH=str(cwd),
            LD_PRELOAD='/lib/aarch64-linux-gnu/libm.so.6:./libgbm.so:./plugins/dtwebview/libcef.so')
    if key in ('localsend','rustdesk'):
        cwd=P(exe).parent
        env.update(LD_LIBRARY_PATH=str(cwd/'lib'),LP_NUM_THREADS='2')
    if key=='rustdesk':
        runpy.run_path('/opt/s800-desktop-v11/settings96.py')['configure'](args,overlay,state)
    args+=['--chdir',cwd,'--',exe,*opts]
    if not qa:
        with open(os.devnull,'r+b') as null:
            for fd in (0,1,2):os.dup2(null.fileno(),fd)
    os.execve(args[0],list(map(str,args)),env)
