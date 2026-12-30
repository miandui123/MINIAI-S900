"""Run as the desktop user once per boot. No network, app profiles or long-lived service."""
from pathlib import Path
import os,time,stat
OFFICE='/opt/s800-office/runtime/'
BUDDY='/opt/workbuddy/runtime/opt/WorkBuddy/'
# MiB start and length. Skip duplicate reads of the heads in the shell.
RANGES=(
 (OFFICE+'opt/wechat/wechat',20,144),
 (OFFICE+'opt/wechat/RadiumWMPF/runtime/WeChatAppEx',0,164),
 (OFFICE+'usr/lib/aarch64-linux-gnu/libLLVM.so.19.1',0,38),
 (OFFICE+'opt/QQ/qq',20,76),
 (OFFICE+'opt/QQ/resources/app/wrapper.node',12,44),
 (BUDDY+'workbuddy',24,70),
 (BUDDY+'resources/app.asar',20,36))
def main():
    if os.getuid()!=1000 or os.environ.get('XDG_RUNTIME_DIR')!='/run/user/1000':return
    os.umask(0o077)
    os.nice(16)
    stamp=Path('/run/user/1000/s800-idle37')
    if stamp.exists():return
    for k in range(55):
        if Path('/run/user/1000/s800-cache-37').is_file():break
        time.sleep(1)
    else:return
    time.sleep(4)
    started=time.monotonic()
    limit=started+65
    done=0
    with stamp.open('x') as out:
        for name,offset,length in RANGES:
            try:
                path=Path(name)
                if path.resolve()!=path:continue
                with path.open('rb',buffering=0) as f:
                    st=os.fstat(f.fileno())
                    if st.st_uid or st.st_mode&0o022 or not stat.S_ISREG(st.st_mode):continue
                    end=min(st.st_size,(offset+length)<<20)
                    for pos in range(offset<<20,end,1<<20):
                        if time.monotonic()>limit or done>=572<<20:break
                        if pos%(4<<20)==0:
                            if int(Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0])<3072*1024:return
                            if int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())>=74000:return
                            while time.monotonic()<limit and float(Path('/proc/pressure/io').read_text().split('avg10=')[1].split()[0])>12:
                                time.sleep(1)
                        if time.monotonic()>=limit:break
                        size=min(1048576,end-pos)
                        os.posix_fadvise(f.fileno(),pos,size,os.POSIX_FADV_WILLNEED)
                        done+=size
                        time.sleep(.048)
            except OSError:continue
        print(done>>20,round(time.monotonic()-started,1),file=out)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,IndexError,AttributeError):pass
