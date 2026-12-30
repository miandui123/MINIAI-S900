"""Recognize only byte-exact shortcuts created by S800 Send to desktop."""
import hashlib
import json
from pathlib import Path
import runpy
from gi.repository import Gio, GLib

POLICY = "8f5f35276f196be29ebd4fda3ec6a17bc3d7787f0ba9ea3f26c957069de5d937"


# These are the managed defaults. Extra launchers made via “Send to desktop”
# come from the independently verified links.json policy.
FACTORY_APPS = {
    'wechat':'常用软件/微信', 'qq':'常用软件/QQ',
    'workbuddy':'常用软件/WorkBuddy', 'chatgpt':'常用软件/Codex',
    'ding':'常用软件/钉钉', 'feishu':'常用软件/飞书', 'wemeet':'常用软件/腾讯会议',
    'localsend':'常用软件/LocalSend 互传', 'baidu':'常用软件/百度网盘',
    'rustdesk':'常用软件/RustDesk 远程协助', 'libreoffice':'LibreOffice 办公',
    'firefox':'Firefox 浏览器', 'gimp':'常用软件/GIMP 图像编辑',
    'thunderbird':'常用软件/Thunderbird 邮件', 'pinta':'常用软件/Pinta 画图',
    'remmina':'常用软件/Remmina 远程桌面', 'keepassxc':'常用软件/KeePassXC 密码库'
}


def reconcile(home, helpers, generated, inventory):
    import os, stat
    uid = os.getuid()
    if uid != 1000 or os.geteuid() != uid or home.resolve() != home or home.stat().st_uid != uid:
        raise RuntimeError("Expected desktop user")
    stock = helpers['policy']()
    entries = [(k,'桌面/'+name+'.desktop',stock['桌面/'+name+'.desktop']) for k,name in FACTORY_APPS.items()]
    entries.extend((k,name,digest) for k,(name,_,digest) in generated.items())
    folder = home / '.local/share/s800-ui-v11/uninstalled-links'
    changes = []
    def safe_dir(p):
        return p.resolve()==p and p.is_dir() and p.stat().st_uid==uid and not p.stat().st_mode & 0o022
    def match(p,digest):
        if p.resolve()!=p or not p.is_file():
            return False
        st=p.lstat()
        if (not stat.S_ISREG(st.st_mode) or st.st_uid!=uid or st.st_nlink!=1 or
              stat.S_IMODE(st.st_mode)!=0o755 or st.st_size>100000):
            return False
        with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            return (os.path.samestat(st,os.fstat(f.fileno())) and
                    hashlib.sha256(f.read(100001)).hexdigest()==digest and
                    os.path.samestat(st,p.lstat()))
    for key,name,digest in entries:
        info=inventory.get(key)
        if not isinstance(info,dict) or type(info.get('installed')) is not bool:
            continue
        installed=info['installed']
        path=home/name
        saved=folder/(digest+'.saved')
        src,dst=(saved,path) if installed else (path,saved)
        try:
            if not src.exists() or os.path.lexists(dst):
                continue
            if not safe_dir(home/'桌面') or not safe_dir(path.parent):
                continue
            if not installed:
                if not safe_dir(folder.parent):
                    continue
                folder.mkdir(mode=0o700,exist_ok=True)
            if not safe_dir(folder) or not match(src,digest):
                continue
            # Never replace a user-created file, and never move anything not
            # present verbatim in one of the two factory policies.
            Gio.File.new_for_path(str(src)).move(Gio.File.new_for_path(str(dst)),
                Gio.FileCopyFlags.NOFOLLOW_SYMLINKS|Gio.FileCopyFlags.NO_FALLBACK_FOR_MOVE,None,None)
            changes.append((key,installed))
            if installed:
                helpers['register'](home,name,digest,True,True)
        except (GLib.Error,OSError,RuntimeError,ValueError):
            continue
    return changes


def watch_inventory(home, helpers, generated, inventory):
    # The manager atomically replaces inventory.json after successful changes,
    # including those initiated in the store. Watch the directory, not an inode.
    token = None
    def sync():
        nonlocal token
        token=None
        try:
            state=json.loads(inventory.read_bytes())
            if isinstance(state,dict):
                reconcile(home,helpers,generated,state)
        except (GLib.Error,OSError,RuntimeError,ValueError):
            pass
        return GLib.SOURCE_REMOVE

    def changed(monitor,file,other,event):
        nonlocal token
        if any(p and p.get_basename()==inventory.name for p in (file,other)) and token is None:
            token=GLib.timeout_add(100,sync)

    service=Gio.File.new_for_path(str(inventory.parent))
    monitor=service.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES,None)
    monitor.connect('changed',changed)
    sync()
    return monitor


def start():
    home = Path.home()
    folder = home / "桌面"
    base = Path(__file__).parent
    raw = (base / "links.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != POLICY or folder.resolve() != folder:
        raise ValueError("Invalid desktop policy")
    helpers = runpy.run_path(str(base / "shortcuts.py"))
    links = {name: digest for name, source, digest in json.loads(raw).values()}
    stock = {n: digest for n, digest in helpers["policy"]().items()
             if Path(n).parent == Path("桌面")}
    if len(links) != 25 or set(links).intersection(stock)!={'桌面/微信.desktop','桌面/WorkBuddy.desktop','桌面/Firefox.desktop'}:
        raise ValueError("Ambiguous launcher")
    links.update(stock)
    pending = set()

    def verify(name):
        pending.discard(name)
        try:
            helpers["register"](home, name, links[name], True)
        except (OSError, GLib.Error, RuntimeError, ValueError):
            pass
        return GLib.SOURCE_REMOVE

    def queue(name):
        if name in links and name not in pending:
            pending.add(name)
            GLib.timeout_add(60, verify, name)

    def changed(monitor, file, other, event):
        # The creator closes the file and then sets the mode to 0755.
        # Ignore attribute-only events, including the Thunar icon refresh.
        if event in (Gio.FileMonitorEvent.CREATED, Gio.FileMonitorEvent.CHANGES_DONE_HINT):
            queue("桌面/" + file.get_basename())

    monitor = Gio.File.new_for_path(str(folder)).monitor_directory(Gio.FileMonitorFlags.NONE, None)
    monitor.connect("changed", changed)
    for name in links.keys() - stock.keys():
        queue(name)
    try:
        inventory=watch_inventory(home, helpers, json.loads(raw), Path('/opt/s800-apps54/inventory.json'))
    except (GLib.Error,OSError,RuntimeError,ValueError):
        inventory=None
    return monitor, inventory


def wait(seconds):
    """Dispatch pending file events without delaying the existing five-second probes."""
    loop = GLib.MainLoop()
    def finish():
        loop.quit()
        return GLib.SOURCE_REMOVE
    GLib.timeout_add(int(seconds * 1000), finish)
    loop.run()
