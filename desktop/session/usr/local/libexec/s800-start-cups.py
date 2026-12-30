#!/usr/bin/python3 -IB
"""D-Bus activation helper for local printing. Fixed operation, no arguments."""
from pathlib import Path
import dbus,os,subprocess as sp,stat,socket,time,sys
def check(value):
    if not value:raise RuntimeError("Local printer setup is incomplete")
def ready():
    try:
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(.25);sock.connect('/run/cups/cups.sock');return True
    except OSError:return False
def main():
    check(os.getuid()==os.geteuid()==0 and len(sys.argv)==1)
    os.umask(0o022)
    for f in ['/etc/cups','/etc/cups/cupsd.conf','/etc/cups/cups-files.conf','/usr/sbin/cupsd']:
        p=Path(f)
        check(p.resolve()==p and p.stat().st_uid==0 and not p.stat().st_mode&0o022)
    conf=[s.strip().lower() for s in Path('/etc/cups/cupsd.conf').read_text().splitlines() if s.strip() and not s.lstrip().startswith('#')]
    check([s for s in conf if s.split()[0] in ('port','listen','sslport','ssllisten','include')]==['listen /run/cups/cups.sock'])
    for k,v in (('webinterface','no'),('browsing','off'),('defaultshared','no')):
        check([s.split()[-1] for s in conf if s.split()[0]==k]==[v])
    if not ready():
        env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','HOME':'/root','LC_ALL':'C'}
        sp.run(['/usr/sbin/cupsd','-t'],env=env,cwd='/',timeout=5,check=True,stdout=sp.DEVNULL)
        sp.run(['/usr/sbin/cupsd'],env=env,cwd='/',timeout=5,check=True)
        for _ in range(60):
            if ready():break
            time.sleep(.06)
    check(ready())
    bus=dbus.SystemBus()
    if bus.request_name('cn.tsingwin.S800.LocalPrint',dbus.bus.NAME_FLAG_DO_NOT_QUEUE)==dbus.bus.REQUEST_NAME_REPLY_PRIMARY_OWNER:
        time.sleep(.15)
if __name__=='__main__': main()
