#!/usr/bin/python3
import os,ctypes,sys
root="/opt/m6-desktop/system"
assert os.path.ismount('/opt') and os.path.isdir(root+'/usr/local/libexec')
before=os.stat('/proc/self/ns/mnt').st_ino
os.unshare(os.CLONE_NEWNS)
assert before!=os.stat('/proc/self/ns/mnt').st_ino
lib=ctypes.CDLL(None,use_errno=True)
def check(rc):
    if rc:
        e=ctypes.get_errno()
        raise OSError(e,os.strerror(e))
check(lib.mount(None,b"/",None,ctypes.c_ulong(0x4000|0x40000),None))
os.chdir(root)
check(lib.mount(b".",b".",None,ctypes.c_ulong(4096),None))
os.chdir(root)
check(lib.pivot_root(b".",b"."))
check(lib.umount2(b".",2))
os.chdir("/")
env=dict(HOME="/root",PATH="/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin",LANG="C.UTF-8")
if sys.argv[1]=="check":
    os.execve('/bin/sh',['sh','-ec','mount -t proc proc /proc; mount -t devtmpfs devtmpfs /dev; head -1 /proc/self/mountinfo; su -s /bin/sh r5s -c "bwrap --ro-bind / / --dev /dev --proc /proc --unshare-user -- /bin/echo sandbox-ready"'], env)
os.execve('/usr/bin/python3',['python3','-u','/usr/local/libexec/m6-init.py',sys.argv[1]],env)
