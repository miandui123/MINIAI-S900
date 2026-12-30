#!/usr/bin/python3 -IB
"""Probe GTK event loops without opening files or switching focus."""
import os,time,signal,fcntl,subprocess as sp
from pathlib import Path as P
from gi.repository import Gio,GLib
R=P('/run/user/1000')
assert os.getuid()==1000 and os.environ['XDG_RUNTIME_DIR']==str(R) and os.environ['WAYLAND_DISPLAY']=='wayland-0'
lock=(R/'life63.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_NB|fcntl.LOCK_EX)
bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
bad={};acted={};last={}
def validate(pid,argv):
    p=P('/proc',str(pid))
    if p.stat().st_uid!=1000 or not (p/'exe').samefile(argv[0]):return False
    return (p/'cmdline').read_bytes().split(b'\0')[:-1]==list(map(os.fsencode,argv))
def probe(role,service,argv):
    child=R/('m6-'+role+'.child')
    pid=int(child.read_text())
    fd=os.pidfd_open(pid)
    try:
        if not validate(pid,argv):return
        if last.get(role)!=pid:bad[role]=0;last[role]=pid
        try:
            owner=bus.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus','GetConnectionUnixProcessID',GLib.Variant('(s)',(service,)),None,Gio.DBusCallFlags.NO_AUTO_START,800,None).unpack()[0]
            if owner!=pid:return
            bus.call_sync(service,'/','org.freedesktop.DBus.Peer','Ping',None,None,Gio.DBusCallFlags.NO_AUTO_START,1500,None)
            bad[role]=0
        except GLib.Error:
            if 'owner' not in locals():
                if (P('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[0])!='T':return
            bad[role]=bad.get(role,0)+1
        if bad[role]>=3 and time.monotonic()-acted.get(role,-999)>35 and int(child.read_text())==pid and validate(pid,argv):
            signal.pidfd_send_signal(fd,signal.SIGTERM)
            signal.pidfd_send_signal(fd,signal.SIGCONT)
            time.sleep(1.3)
            if child.exists() and int(child.read_text())==pid and validate(pid,argv):signal.pidfd_send_signal(fd,signal.SIGKILL)
            acted[role]=time.monotonic();bad[role]=0
            (R/'life63.last').write_text(role)
    finally:os.close(fd)
# Use the existing D-Bus session and process for the launcher's file events.
# A missing folder or invalid policy must not disable the health checks.
pause=time.sleep
try:
    import runpy
    links=runpy.run_path(str(P(__file__).with_name('links.py')))
    shortcuts_monitor=links['start']()
    pause=links['wait']
except (GLib.Error, ImportError, OSError, RuntimeError, ValueError):
    pass
pause(6)
while not bus.is_closed() and (R/'wayland-0').is_socket():
    for role,service,cmd in [('panel','local.m6.Desktop',['/usr/bin/python3','/opt/m6-shell/shell.py']),('desktop','org.xfce.xfdesktop',['/opt/m6-shell/bin/xfdesktop-m6'])]:
        try:probe(role,service,cmd)
        except (ValueError,GLib.Error,OSError):pass
    pause(5)
