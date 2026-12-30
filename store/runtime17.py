"""S800 store compatibility policy. Desktop releases are display-only."""
from functools import lru_cache
import json,os,re,stat
from pathlib import Path
from common import BASE,LS,need,sha,canonical,ver
from native_map import mapping,services
from pool import vendor,helpers

import feed_cache
STORE_VERSION='1.2.3'
POLICY=BASE/'runtime-policy.json'
def protected(path):
    st=path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode & 0o022,
         '运行环境清单权限异常')
    return st.st_dev,st.st_ino,st.st_ctime_ns,st.st_size

@lru_cache(maxsize=1)
def _read(state):
    data=json.loads(POLICY.read_bytes())
    need(data['schema']==1 and data['model']=='MINIAI-S800' and data['arch']=='aarch64',
         '运行环境清单不适用')
    ver(data['runtime'])
    return data

def policy():
    try:return _read(protected(POLICY))
    except (KeyError,TypeError,OSError,ValueError) as ex:
        raise ValueError('运行环境清单不可用，请检查应用商店') from ex

def desktop_version():
    try:
        s=Path('/opt/m6-shell/shell.py').read_text()
        return re.search(r"""(?m)^S8_VERSION=['"]([\d.]+)""",s)[1]
    except (OSError,ValueError,TypeError):return '未知'

def versions():
    try:p=policy()
    except ValueError:p={}
    return dict(system=p.get('system','未知'),desktop=desktop_version(),
                runtime=p.get('runtime','未知'),store=STORE_VERSION)

def dependencies(i, meta=None):
    if i=='google-chrome':
        return ['/usr/bin/bwrap','/opt/s800-workstation/runtime/lib/ld-linux-aarch64.so.1',
                '/opt/s800-workstation/runtime/usr/lib/aarch64-linux-gnu/libgtk-3.so.0']
    if i==LS:
        return ['/usr/bin/bwrap','/opt/s800-workstation/app',
                '/opt/s800-workstation/runtime/lib/ld-linux-aarch64.so.1',
                '/opt/s800-workstation/runtime/opt']
    if i in services:
        paths=['/usr/bin/bwrap','/sbin/apk',BASE/'ai_deploy.py',BASE/'ai_local.py']
        if i=='s800-tsingpaws' and meta:
            import tsingpaws_desktop as desktop
            if desktop.supported(meta):
                return paths+[BASE/'native-icons'/'s800-tsingpaws.png',*desktop.extra_packages()]
        if (i=='s800-ai-album' and meta and
                sha(canonical(meta))=='bac3e54c931facd51724d7350c815d60a733331b2bdb2bf114cddc30e9430995'):
            import tsingpaws_desktop as desktop
            return paths+[BASE/'native-icons'/'s800-ai-album.png',*desktop.extra_packages()]
        return paths+['/usr/bin/firefox']
    if not i.startswith('s800-'):return []
    need(i in mapping,'当前商店不支持此类应用')
    k=i[5:]
    paths=['/usr/bin/bwrap',mapping[i][1][0]]
    if k in ('wechat','qq','wps'):
        # Only the launcher and shared image are prerequisites. The signed
        # package contains the complete app subtree, including its executable.
        paths.extend(['/opt/s800-office/launch.py','/opt/s800-office/release.json',
                      '/opt/s800-office/runtime/lib/ld-linux-aarch64.so.1',
                      '/opt/s800-office/runtime/opt'])
        if k=='wps':
            paths.extend(['/opt/s800-office/office-session.pl','/opt/s800-office/runtime/usr/bin/perl'])
            paths.extend(Path(__file__).resolve().with_name('wps_store_'+n+'.py') for n in ('launch','recovery','requests'))
    elif k in vendor:
        root=Path('/opt')/vendor[k][0].split('/runtime/')[0]/'runtime'
        module=k if k in ('workbuddy','codex') else 'workspace'
        paths=[paths[0],root/'usr/bin/stat',root/'lib/ld-linux-aarch64.so.1',
               Path(__file__).with_name('vendor_store.py'),Path(__file__).with_name('vendor_'+module+'.py')]
        if k!='codex':paths.append('/opt/s800-office/launch.py')
        if k=='codex':paths.append(root.parent/'release.json')
        if k=='feishu' and not (root/'usr/bin/bytedance-feishu-stable').is_symlink():
            paths.append(root/'usr/bin/bytedance-feishu-stable')

    if k in helpers:paths.append(Path('/opt/s800-office')/helpers[k])
    if k=='gimp':paths.append('/usr/bin/gimp-3.2')
    if k=='firefox':return ['/usr/lib/libscudo.so','/usr/lib/libpci.so.3','/usr/lib/libgtk-3.so.0','/usr/lib/libnss3.so']
    # Office front ends cannot run without their underlying packages.
    components={'libreoffice':'/usr/lib/libreoffice/program/soffice.bin','archive':'/usr/bin/file-roller',
                'pdfarranger':'/usr/bin/pdfarranger','papers':'/usr/bin/papers','scan':'/usr/bin/simple-scan',
                'office365':'/usr/bin/firefox'}
    if k in components:paths.append(components[k])
    if k=='chromium':return ['/usr/lib/libnss3.so','/usr/lib/libgtk-3.so.0']
    return paths

def compatible(m):
    # The caller verifies the original signature; never rewrite the legacy desktop field.
    p=policy()
    need(m['model']==p['model'] and os.uname().machine==p['arch'],'设备型号或处理器架构不匹配')
    i=m['id']
    for path in dependencies(i, m):
        need(Path(path).exists(),'缺少运行组件 '+Path(path).name)
    feed=feed_cache.cached() or p
    record=feed['packages'].get(i,{}).get(sha(canonical(m)))
    need(record is not None,'此版本尚未通过本机运行环境验证')
    need(ver(p['runtime'])>=ver(record['minimum']),'需要运行环境 '+record['minimum']+' 或更高')

    need(ver(STORE_VERSION)>=ver(record.get('store','1.0.0')),'需要更新应用商店')
