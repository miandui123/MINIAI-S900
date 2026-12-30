"""M6 user services share one profile and one set of factory tools."""
import os,sys,shutil,stat
from pathlib import Path
ROOT=Path('/opt/tsingpaws-m6')
HOME=Path('/home/m6')
BASE=HOME/'.local/share/miniai-services'
DATA=BASE/'tsingpaws'
ALBUM=BASE/'ai-album'
PICO=DATA/'.picoclaw'
WORK=PICO/'workspace'
def settings(dest):
    from tsingpaws_desktop import bin_dir
    binaries=bin_dir(dest)
    return dict(PATH=':'.join(map(str,[binaries,ROOT/'bin',ROOT/'staging/cli/node_modules/.bin','/opt/tsingpaw','/usr/local/bin','/usr/bin','/bin','/usr/sbin','/sbin'])),
        HOME=str(DATA),PICOCLAW_HOME=str(PICO),PICOCLAW_WORKSPACE=str(WORK),PICOCLAW_GWS_BINARY='/opt/tsingpaw/gws',
        PICOCLAW_TOOLS_DOWNLOADS_DIR=str(WORK/'downloads'),TMEET_PICOCLAW_BIN=str(binaries/'picoclaw'),
        TMEET_LAUNCHER_BIN=str(binaries/'picoclaw-launcher'),TMEET_CRONTAB_FILE=str(DATA/'meeting.cron'),
        AGENT_BROWSER_EXECUTABLE_PATH='/usr/bin/chromium',
        AGENT_BROWSER_ARGS='--disable-gpu,--disable-dev-shm-usage,--disable-background-networking,--disable-extensions,--disable-features=MediaRouter,OptimizationHints,Translate',
        AGENT_BROWSER_HOME=str(DATA/'.agent-browser'),
        PIP_FIND_LINKS=str(ROOT/'staging/wheels'),PIP_DISABLE_PIP_VERSION_CHECK='1',
        PYTHONPATH=str(ROOT/'staging/py'),PYTHONDONTWRITEBYTECODE='1',OPENBLAS_NUM_THREADS='2',
        LANG='zh_CN.UTF-8',TZ='Asia/Shanghai',USER='m6',LOGNAME='m6')
def seed():
    assert os.getuid()==1000 and Path.home()==HOME
    for d in (DATA,ALBUM,PICO,WORK,WORK/'downloads',WORK/'skills',WORK/'bin',DATA/'.config/gws',DATA/'.agent-browser'):
        if d.resolve()!=d:raise RuntimeError('Unexpected directory')
        d.mkdir(parents=True,exist_ok=True,mode=0o700)
        if d.stat().st_uid!=os.getuid():raise RuntimeError('Wrong profile owner')
    bundle=Path('/opt/tsingpaw/gws-bundle')
    for n in (bundle/'factory-skills.txt').read_text().splitlines():
        if not n.startswith('gws-') or '/' in n:raise ValueError('skill name')
        target=WORK/'skills'/n
        if not os.path.lexists(target):shutil.copytree(bundle/'skills'/n,target)
    for f in (bundle/'bin').glob('gws-*.sh'):
        target=WORK/'bin'/f.name
        if not os.path.lexists(target):shutil.copy2(f,target)
    print('GWS',len(list((WORK/'skills').glob('gws-*'))),len(list((WORK/'bin').glob('gws-*.sh'))))
if __name__=='__main__':seed()