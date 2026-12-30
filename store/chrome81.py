"""Desktop integration for the verified Google Chrome 159 miniapp."""
import os
import fcntl
from pathlib import Path
import time
import socket
import subprocess
from vendor_workspace import bridge, private, ours, check, base, image, desk, rdir


def primary_instances(profile):
    """Find main processes with this exact sandbox home, ignoring helpers."""
    roots = []
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if proc.stat().st_uid != os.getuid() or (proc/'comm').read_text().strip() != 'chrome':
                continue
            # Only match a main process directly launched in our bwrap
            # sandbox. No URL, command line or profile content is needed.
            parent = Path('/proc')/(proc/'stat').read_text().split()[3]
            if (parent/'comm').read_text().strip() != 'bwrap':
                continue
            if (proc/'root/home/m6').samefile(profile):
                roots.append(proc)
        except (FileNotFoundError, ProcessLookupError, PermissionError, NotADirectoryError, IndexError):
            continue
    return roots


def activate(display):
    """Raise an existing Chrome window without sending a new-window request."""
    os.environ.update(WAYLAND_DISPLAY=display, GDK_BACKEND='wayland')
    import gi
    gi.require_version('Gtk', '3.0')
    gi.require_version('Libxfce4windowing', '0.0')
    from gi.repository import Libxfce4windowing as X, GLib, Gtk, Gdk
    Gtk.init([])
    screen = X.Screen.get_default()
    end = time.monotonic() + 3.25
    while time.monotonic() < end:
        while GLib.MainContext.default().iteration(False):
            pass
        for w in screen.get_windows():
            if 'google-chrome' not in (w.get_class_ids() or []):
                continue
            if w.is_minimized():
                w.set_minimized(False)
            w.activate(screen.get_seats()[0] if screen.get_seats() else None, Gtk.get_current_event_time())
            Gdk.Display.get_default().flush()
            return True
        time.sleep(0.015)
    return False


def launch(urls):
    home, run, bus, wayland, display, x11, _ = bridge['desktop']()
    chrome = home/'.local/share/miniai-store/google-chrome/chrome-159.0.8154.112-1'
    if not (chrome/'chrome').is_file():
        return  # let the signed app handle first-time installation
    check(all(url.startswith(('http://', 'https://')) for url in urls), '链接格式不支持')
    profile = private(home/'.local/share/tsingwin-google-chrome')
    # Chromium creates a per-profile singleton under /tmp. Separate tmpfs
    # instances could not communicate, then each considered the other stale.
    shared = private(Path('/tmp')/'m6-google-1000')
    # The lock is private to this login and automatically released on exec.
    # For back-to-back clicks, allow the freshly exec'd sandbox to appear.
    gate = private(run/'m6-chrome-launch')
    lock = os.open(gate, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    fcntl.flock(lock, fcntl.LOCK_EX)
    recent = gate/'starting'
    live = primary_instances(profile)
    if not live and recent.is_file() and abs(time.time()-recent.lstat().st_mtime) < 2.0:
        for _ in range(24):
            time.sleep(0.025)
            live = primary_instances(profile)
            if live:
                break
    if live and not urls:
        if activate(wayland):
            raise SystemExit(0)
        if primary_instances(profile):
            subprocess.run(['notify-send', 'Google Chrome', '浏览器正在启动，请稍候。'],
                           timeout=3, check=False)
            raise SystemExit(0)
        live = []
    for proc in live:
        try:
            same = (proc/'root/tmp').samefile(shared)
        except (FileNotFoundError, ProcessLookupError):
            continue
        if not same:
            subprocess.run(['notify-send', 'Google Chrome', '请先正常退出旧版浏览器，再打开链接。'],
                           timeout=3, check=False)
            raise SystemExit(1)
    downloads = home/'下载'
    check(downloads.is_dir() and ours(downloads), '下载目录异常')
    ibus = run/'ibus-r5s'
    # Expose only file manager operations, never the whole session bus.
    proxy = run/('chrome-files-%d' % os.getpid())
    sync, peer = socket.socketpair()
    with peer:
        worker = subprocess.Popen([
            base/'xdg-dbus-proxy', '--fd='+str(peer.fileno()), 'unix:path='+str(bus),
            proxy, '--filter', '--see=org.freedesktop.IBus', '--see=org.freedesktop.portal.IBus',
            '--call=org.freedesktop.FileManager1=org.freedesktop.FileManager1.ShowItems',
            '--call=org.freedesktop.FileManager1=org.freedesktop.FileManager1.ShowFolders',
            '--call=org.xfce.FileManager=org.xfce.FileManager.Launch'
        ], pass_fds=(peer.fileno(),))
    sync.settimeout(6)
    check(sync.recv(1) and worker.poll() is None and proxy.is_socket(), '文件管理器未就绪')
    sync.set_inheritable(True)
    args = ['/usr/bin/bwrap', '--sync-fd', str(sync.fileno()), '--ro-bind', image, '/',
            '--dev', '/dev', '--proc', '/proc', '--unshare-pid', '--tmpfs', '/sys',
            '--ro-bind', '/sys/devices/system/cpu', '/sys/devices/system/cpu',
            '--tmpfs', '/opt', '--tmpfs', '/run', '--bind', shared, '/tmp', '--tmpfs', '/dev/shm',
            '--bind', profile, desk, '--ro-bind', chrome, '/opt/google/chrome',
            '--ro-bind', '/etc/resolv.conf', '/etc/resolv.conf',
            '--ro-bind', '/usr/share/fonts', '/usr/share/fonts',
            '--ro-bind', x11, x11, '--ro-bind', proxy, rdir/'bus',
            '--ro-bind', image/'usr/local/bin/xdg-open', '/usr/bin/xdg-open',
            '--bind', downloads, desk/'下载', '--bind', downloads, desk/'Downloads']
    for path in (ibus, run/'pulse/native'):
        if path.is_socket() and ours(path):
            args += ['--ro-bind', path, path]
    env = dict(HOME=str(desk), USER='m6', LOGNAME='m6', PATH='/usr/local/bin:/usr/bin:/bin',
               DISPLAY=display, LANG='zh_CN.UTF-8', XDG_RUNTIME_DIR=str(rdir),
               GDK_BACKEND='x11', XDG_SESSION_TYPE='x11', XDG_CURRENT_DESKTOP='XFCE',
               DBUS_SESSION_BUS_ADDRESS='unix:path='+str(rdir/'bus'), IBUS_ENABLE_SYNC_MODE='1', GTK_IM_MODULE='ibus',
               QT_IM_MODULE='ibus', IBUS_ADDRESS='unix:path='+str(ibus), XMODIFIERS='@im=ibus',
               PULSE_SERVER='unix:path='+str(run/'pulse/native'))
    args += ['--', '/opt/google/chrome/chrome', '--no-first-run', '--no-default-browser-check',
             '--disable-background-mode', '--disable-gpu', '--ozone-platform=x11', '--gtk-version=3',
             '--lang=zh-CN', '--class=google-chrome', *urls]
    if not live:
        if not os.path.lexists(recent):
            with recent.open('xb'):
                pass
        check(recent.is_file() and ours(recent), '浏览器启动状态异常')
        os.utime(recent, follow_symlinks=False)
    os.execve(args[0], args, env)
