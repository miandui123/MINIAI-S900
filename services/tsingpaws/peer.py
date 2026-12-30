import os,socket,struct,stat,time
from pathlib import Path

def peer_ok(conn):
    """Ask the same-UID, isolated supervisor to verify the connected TCP endpoint."""
    path=Path.home()/'.local/share/miniai-services/tsingpaws/proof.sock'
    try:
        mode=path.lstat()
        if not stat.S_ISSOCK(mode.st_mode) or mode.st_uid!=os.getuid() or mode.st_mode&0o077:return False
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as check:
            check.settimeout(2)
            check.connect(str(path))
            if struct.unpack('3i',check.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]!=os.getuid():return False
            socket.send_fds(check,[b'P'],[conn.fileno()])
            return check.recv(1)==b'Y'
    except OSError:return False
