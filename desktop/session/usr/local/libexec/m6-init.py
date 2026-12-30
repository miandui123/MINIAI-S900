#!/usr/bin/python3
import ctypes, os, signal, sys, time, subprocess, fcntl
from pathlib import Path
def call(*args):
    subprocess.run(args,check=True)
def mnt(kind,where,options):
    call('/bin/busybox','mount','-t',kind,'-o',options,kind,where)
def init():
    assert os.getpid()==1
    signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
    signal.signal(signal.SIGINT,lambda *_:sys.exit(0))
    libc=ctypes.CDLL(None)
    libc.prctl(1,signal.SIGTERM,0,0,0)
    mnt('proc','/proc','nosuid,nodev,noexec')
    mnt('sysfs','/sys','nosuid,nodev,noexec')
    mnt('tmpfs','/run','nosuid,nodev,mode=0755,size=128m')
    mnt('tmpfs','/tmp','nosuid,nodev,mode=1777,size=768m')
    mnt('devtmpfs','/dev','nosuid,mode=0755')
    for d in ['pts','shm']: Path('/dev/'+d).mkdir(exist_ok=True)
    mnt('devpts','/dev/pts','newinstance,ptmxmode=0666,mode=0620,gid=5,nosuid,noexec')
    mnt('tmpfs','/dev/shm','mode=1777,nosuid,nodev,size=1024m')
    for name,target in dict(fd='/proc/self/fd',stdin='/proc/self/fd/0',stdout='/proc/self/fd/1',stderr='/proc/self/fd/2').items():
        if not os.path.lexists('/dev/'+name):os.symlink(target,'/dev/'+name)
    card=sys.argv[1]
    main=subprocess.Popen(['/usr/local/libexec/r5s-session',card],start_new_session=True)
    try:
        while True:
            child,status=os.wait()
            if child==main.pid:
                main.returncode=os.waitstatus_to_exitcode(status)
                sys.exit(1)
    finally:
        if main.poll() is None:
            main.terminate()
            try:main.wait(timeout=3)
            except subprocess.TimeoutExpired:pass
def parent():
    os.unshare(os.CLONE_NEWNS|os.CLONE_NEWPID|os.CLONE_NEWIPC)
    pid=os.fork()
    if not pid:
        init()
        sys.exit(1)
    def stop(*_):
        try:os.kill(pid,signal.SIGTERM)
        except ProcessLookupError:pass
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    ret=os.waitpid(pid,0)[1]
    sys.exit(os.waitstatus_to_exitcode(ret))
parent()
