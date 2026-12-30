"""Register the original S800 launchers with Thunar on a fresh GVfs session."""
import collections
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time

import gi
gi.require_version("Libxfce4util", "1.0")
from gi.repository import Gio, GLib, Libxfce4util

MANIFEST = "2ec297e50fe902f0963f3573e79b268200210865331dec194abaf07c33f2af7b"
KEY = "metadata::xfce-exe-checksum"
FLAGS = Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS


def policy():
    data = Path(__file__).with_name("shortcuts.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != MANIFEST:
        raise RuntimeError("Unrecognized shortcut policy")
    return json.loads(data)


def register(home, relative, expected, apply, refresh=False):
    path = home / relative
    if path.parent not in (home / "桌面", home / "桌面/常用软件") or path.suffix != ".desktop":
        raise ValueError("Invalid shortcut policy")
    if path.resolve() != path:
        return "skipped"
    for parent in {home / "桌面", path.parent}:
        meta = parent.lstat()
        if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o022:
            return "skipped"
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
        return "skipped"
    if stat.S_IMODE(st.st_mode) != 0o755 or st.st_size > 100000:
        return "skipped"
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as src:
        if not os.path.samestat(st, os.fstat(src.fileno())):
            return "skipped"
        if hashlib.sha256(src.read(100001)).hexdigest() != expected:
            return "skipped"
        target = Gio.File.new_for_path(str(path))
        valid = Libxfce4util.g_file_is_trusted(target)
        if valid and not refresh:
            return "valid"
        if not valid:
            if not apply:
                return "missing"
            # Never trust bytes that may be substituted during registration.
            # Bind only the sealed checksum. Never set a generic trusted flag.
            if path.resolve() != path or not os.path.samestat(st, path.lstat()):
                return "skipped"
            target.set_attribute_string(KEY, expected, FLAGS, None)
            info = target.query_info(KEY, FLAGS, None)
            if info.get_attribute_string(KEY) != expected or not Libxfce4util.g_file_is_trusted(target):
                return "retry"
        # Thunar caches the icon and label until an inode attribute changes.
        # Notify open folders on this exact file without changing mode or mtime.
        now = os.fstat(src.fileno())
        if (now.st_mode, now.st_uid, now.st_nlink, now.st_mtime_ns) != (
                st.st_mode, st.st_uid, st.st_nlink, st.st_mtime_ns):
            return "skipped"
        os.fchmod(src.fileno(), stat.S_IMODE(st.st_mode))
        if valid:
            return "refreshed"
        return "registered"


def main(apply, refresh=False):
    home = Path.home()
    if os.getuid() != 1000 or os.geteuid() != 1000 or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        raise RuntimeError("Expected a user desktop session")
    if home.resolve() != home or home.stat().st_uid != os.getuid():
        raise RuntimeError("Invalid home directory")
    pending = policy()
    counts = collections.Counter()
    for delay in ([0, 0.25, 1, 3] if apply else [0]):
        if not pending:
            break
        time.sleep(delay)
        for name, digest in list(pending.items()):
            try:
                result = register(home, name, digest, apply, refresh)
            except FileNotFoundError:
                result = "absent"
            except (GLib.Error, OSError, RuntimeError):
                result = "retry"
            if result != "retry":
                counts[result] += 1
                del pending[name]
    print(json.dumps(dict(counts, failed=len(pending)), sort_keys=True))
    return int(bool(pending or counts["missing"]))


if __name__ == "__main__":
    if sys.argv[1:] not in (["--apply"], ["--check"], ["--refresh"]):
        raise SystemExit(64)
    raise SystemExit(main(sys.argv[1] != "--check", sys.argv[1] == "--refresh"))
