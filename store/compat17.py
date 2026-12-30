import os,stat,hashlib

def mark_shortcut(p, body):
    # Use the device's per-file Xfce checksum, never a generic trust flag.
    if not os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
        return
    from gi.repository import Gio, GLib
    st = p.lstat()
    if not (stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and
            stat.S_IMODE(st.st_mode) == 0o755 and st.st_nlink == 1 and
            p.resolve() == p and st.st_size == len(body) and p.read_bytes() == body):
        return
    if not os.path.samestat(st, p.lstat()):
        return
    obj = Gio.File.new_for_path(str(p))
    try:
        obj.set_attribute_string('metadata::xfce-exe-checksum', hashlib.sha256(body).hexdigest(),
                                 Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None)
    except GLib.Error as error:
        raise OSError('快捷方式校验信息未写入') from error
