"""User-owned application profiles only. No paths supplied by an app or a manifest."""
import os
import re
import shutil
import stat
from pathlib import Path

# Relative names under the current user's home, never wildcards. In particular
# do not delete the shared S800 runtime, user documents, databases saved by
# KeePassXC or the photo library. Unknown applications cannot request removal.
PROFILES = {
    'wechat': ('.local/share/s800-office/wechat',),
    'qq': ('.local/share/s800-office/qq',),
    'wps': ('.local/share/s800-office/kingsoft',),
    'workbuddy': ('.local/share/workbuddy-desktop/home',),
    'chatgpt': ('.local/share/s800-chatgpt/home',),
    'google-chrome': ('.local/share/tsingwin-google-chrome',),
    'libreoffice': ('.config/libreoffice', '.cache/libreoffice'),
    'firefox': ('.mozilla/firefox', '.cache/mozilla/firefox', '.config/mozilla/firefox'),
    'thunderbird': ('.thunderbird', '.cache/thunderbird'),
    'gimp': ('.config/GIMP','.cache/gimp'),
    'pinta': ('.config/Pinta','.cache/Pinta'),
    'remmina': ('.config/remmina','.cache/remmina','.local/share/remmina'),
    'keepassxc': ('.config/keepassxc','.cache/keepassxc'),
    'simple-scan': ('.cache/simple-scan','.local/share/simple-scan'),
    'papers': ('.config/papers','.cache/papers','.local/share/papers'),
    'file-roller': ('.config/file-roller','.cache/file-roller'),
    'pdfarranger': ('.config/pdfarranger','.cache/pdfarranger'),
    'drawing': ('.config/drawing','.cache/drawing'),
    'gcolor3': ('.config/gcolor3',),
    'gnome-font-viewer': ('.cache/gnome-font-viewer',),
    'gnome-calculator': ('.local/share/gnome-calculator','.cache/gnome-calculator'),
    'chromium': ('.config/chromium','.cache/chromium'),
    'calc': ('.config/galculator',),
    'mousepad': ('.config/Mousepad',),
    'ristretto': ('.config/ristretto',),
    'terminal': ('.config/foot',),
}
for key, name in [('wemeet','wemeet'),('ding','ding'),('feishu','feishu'),
                  ('baidu','netdisk'),('rustdesk','rustdesk'),('localsend','localsend')]:
    PROFILES[key]=('.local/share/s800-workstation/'+name,)
ALIASES={'s800-'+k:k for k in PROFILES}
ALIASES.update({'s800-codex':'chatgpt','s800-netdisk':'baidu','s800-scan':'simple-scan',
                's800-archive':'file-roller','localsend-s800':'localsend',
                'google-chrome':'google-chrome'})

def warning(key):
    if key in ('wechat','qq','ding','feishu','wemeet'):
        return '将删除本机聊天记录、登录信息、设置和缓存，无法恢复。'
    if key=='thunderbird':
        return '将删除本机邮件、账户、设置和缓存，无法恢复。'
    if key in ('firefox','chromium','google-chrome'):
        return '将删除本机书签、密码、浏览记录和设置，无法恢复。'
    return '将删除本机登录信息、设置、缓存等应用数据，无法恢复。'

def _mounts():
    for entry in Path('/proc/self/mountinfo').read_text(errors='surrogateescape').splitlines():
        yield Path(re.sub(r'\\([0-7]{3})',lambda m:chr(int(m[1],8)),entry.split()[4]))

def _check_idle(key, paths):
    # Isolated launchers bind a profile into the child namespace. For native
    # clients also check for their process names before removing a profile.
    match={'firefox':('firefox','firefox-bin'),'libreoffice':('soffice','soffice.bin'),
           'gimp':('gimp','gimp-3.2'),'chromium':('chrome','chromium'),
           'simple-scan':('simple-scan',),'gnome-calculator':('gnome-calculato',)}
    names=match.get(key,(key,))
    items={os.fsencode(p) for p in paths}
    for node in Path('/proc').glob('[0-9]*'):
        try:
            if node.stat().st_uid!=os.getuid():continue
            name=(node/'comm').read_text(errors='ignore').strip().lower()
            if name in ('bwrap','xdg-dbus-proxy'):
                if items.intersection((node/'cmdline').read_bytes().split(b'\0')):
                    raise ValueError('请先完全退出应用，再清理数据')
            elif name in names and key not in ('wechat','qq','wps','workbuddy','chatgpt','ding','wemeet','feishu','baidu','rustdesk','localsend'):
                raise ValueError('请先完全退出应用，再清理数据')
        except (FileNotFoundError,ProcessLookupError):continue

def plan(key):
    home=Path.home()
    uid=os.getuid()
    if (key not in PROFILES or uid!=1000 or uid!=os.geteuid() or home.resolve()!=home
            or home.stat().st_uid!=uid or not shutil.rmtree.avoids_symlink_attacks):
        raise ValueError('无法安全清理应用数据')
    mounts=list(_mounts())
    roots=[home/name for name in PROFILES[key]]
    _check_idle(key,roots)
    result=[]
    for p in roots:
        # Check each component, including broken symlinks. Even a link owned
        # by this user must never redirect a cleanup into their Documents.
        parent=home
        for name in p.relative_to(home).parts:
            parent=parent/name
            try:st=parent.lstat()
            except FileNotFoundError:break
            if (not stat.S_ISDIR(st.st_mode) or st.st_uid!=uid or parent.resolve()!=parent
                or st.st_mode & 0o022 or (parent!=home/'.local/share' and parent in mounts)):
                raise ValueError('应用数据位置异常，未清理')
        else:
            if any(m.is_relative_to(p) for m in mounts):raise ValueError('数据目录包含挂载点，未清理')
            result.append((p,st.st_dev,st.st_ino))
    return tuple(result)

def clear(key, expected):
    # The uninstall must have committed first. Refuse a newly-created or
    # redirected profile. Delete through a pinned parent directory descriptor.
    if expected!=plan(key):raise ValueError('应用数据已变化，未清理')
    for p,dev,ino in expected:
        fd=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            st=os.stat(p.name,dir_fd=fd,follow_symlinks=False)
            if (Path('/proc/self/fd',str(fd)).resolve()!=p.parent or
                (st.st_dev,st.st_ino)!=(dev,ino) or not stat.S_ISDIR(st.st_mode)):
                raise ValueError('应用数据已变化，未清理')
            # WorkBuddy exposes its generated documents through ~/WorkBuddy.
            # Keep the output directory and any private copies of user folders.
            keep={'桌面','文档','下载','图片','视频','音乐','公共','模板',
                  'Desktop','Documents','Downloads','Pictures','Videos','Music','Public','Templates'}
            if key=='workbuddy':keep.add('WorkBuddy')
            folder=os.open(p.name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            try:
                s=os.fstat(folder)
                if (s.st_dev,s.st_ino)!=(dev,ino):raise ValueError('应用数据已变化，未清理')
                retained=False
                for name in os.listdir(folder):
                    t=os.stat(name,dir_fd=folder,follow_symlinks=False)
                    if stat.S_ISDIR(t.st_mode):
                        if name in keep:
                            child=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=folder)
                            try:
                                if os.listdir(child):
                                    retained=True
                                    continue
                            finally:os.close(child)
                        shutil.rmtree(name,dir_fd=folder)
                    else:os.unlink(name,dir_fd=folder)
            finally:os.close(folder)
            if not retained:os.rmdir(p.name,dir_fd=fd)
        finally:os.close(fd)
