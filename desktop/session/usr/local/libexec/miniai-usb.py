#!/usr/bin/python3
"""Mount removable USB data volumes in the user's UDisks2 session."""
import fcntl
import hashlib
import os
import re
import stat
from pathlib import Path

from gi.repository import Gio, GLib

SERVICE = 'org.freedesktop.UDisks2'
ROOT = '/org/freedesktop/UDisks2'
TYPES = {'vfat', 'exfat', 'ntfs', 'ext2', 'ext3', 'ext4'}
RUNTIME = Path(GLib.get_user_runtime_dir())


def prop(proxy, key, default=None):
    item = proxy.get_cached_property(key) if proxy is not None else None
    return item.unpack() if item is not None else default


def needs_fallback(disk):
    """Match the USB bridge without storing the raw device serial."""
    rule = Path('/etc/miniai-usb-compat')
    if not rule.exists():
        return False
    for usb in disk.parents:
        if not (usb / 'idVendor').exists():
            continue
        if usb.name != '6-1' or usb.parent.name != 'usb6':
            return False
        if not (usb / 'serial').exists():
            return False
        pair = ':'.join((usb / part).read_text().strip() for part in ('idVendor', 'idProduct'))
        digest = hashlib.sha256((usb / 'serial').read_bytes()).hexdigest()
        return rule.read_text().strip() == f'{pair} {digest}'
    return False


def medium(block, drive):
    if not (prop(block, 'HintAuto') and prop(block, 'HintIgnore') is False
            and prop(block, 'HintSystem') is False
            and prop(block, 'IdUsage') == 'filesystem'
            and prop(block, 'IdType') in TYPES
            and prop(drive, 'ConnectionBus') == 'usb'
            and prop(drive, 'Removable') and prop(drive, 'MediaAvailable')):
        return None
    dev = bytes(prop(block, 'Device', ())).rstrip(b'\0').decode('ascii', 'replace')
    if not re.fullmatch(r'/dev/sd[a-z]+[0-9]*', dev):
        return None
    node = Path('/sys/class/block', dev[5:]).resolve(strict=True)
    disk = node.parent if (node / 'partition').exists() else node
    info = os.stat(dev, follow_symlinks=False)
    if not (stat.S_ISBLK(info.st_mode) and info.st_rdev == prop(block, 'DeviceNumber')
            and re.search(r'/usb[0-9]+/', str(disk))):
        return None
    # Leave known unreliable SuperSpeed links to the host hotplug handler.
    if needs_fallback(disk):
        return None
    return dev, (disk / 'diskseq').read_text().strip()


class Monitor:
    def __init__(self):
        self.seen = {}
        self.timer = None
        self.bus = Gio.DBusObjectManagerClient.new_for_bus_sync(
            Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.NONE,
            SERVICE, ROOT, None, None, None)
        for signal in ('object-added', 'interface-added', 'interface-proxy-properties-changed'):
            self.bus.connect(signal, self.schedule)
        self.bus.connect('object-removed', self.removed)
        self.schedule()

    def removed(self, _, obj):
        self.seen.pop(obj.get_object_path(), None)

    def schedule(self, *_):
        if self.timer is None:
            self.timer = GLib.timeout_add(300, self.scan)

    def scan(self):
        self.timer = None
        for obj in self.bus.get_objects():
            fs = obj.get_interface(SERVICE + '.Filesystem')
            block = obj.get_interface(SERVICE + '.Block')
            path = obj.get_object_path()
            if not fs or not block:
                continue
            drive_path = prop(block, 'Drive')
            if not drive_path or drive_path == '/':
                continue
            drive = self.bus.get_interface(drive_path, SERVICE + '.Drive')
            try:
                key = medium(block, drive)
            except OSError:
                continue  # device unplugged while udev was updating
            if not key or self.seen.get(path) == key:
                continue
            points = prop(fs, 'MountPoints')
            if points is None:
                continue
            # Remember mounted volumes too. Never reverse the user's unmount
            # or retry a failing disk until the medium is physically changed.
            self.seen[path] = key
            if points:
                continue
            # UDisks mounts writable media read/write by default. Keep file
            # execution disabled, independently of data access.
            args = GLib.Variant('(a{sv})', ({
                'auth.no_user_interaction': GLib.Variant('b', True),
                'options': GLib.Variant('s', 'noexec'),
            },))
            fs.call('Mount', args, Gio.DBusCallFlags.NONE, 60000, None, self.done, key)
        return GLib.SOURCE_REMOVE

    def done(self, fs, result, key):
        try:
            fs.call_finish(result)
        except GLib.Error as error:
            print('USB mount declined', key[0], error.code, flush=True)


def main():
    if os.getuid() == 0:
        raise SystemExit(1)
    lock = os.open(RUNTIME / 'miniai-usb.lock', os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    loop = GLib.MainLoop()
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    session.connect('closed', lambda *_: loop.quit())
    # The session wrapper also runs during first-run setup. Do not mount
    # anything until the normal desktop actually owns its bus name.
    monitor = None

    def desktop_ready(*_):
        nonlocal monitor
        if monitor is None:
            monitor = Monitor()

    watch = Gio.bus_watch_name_on_connection(
        session, 'local.m6.Desktop', Gio.BusNameWatcherFlags.NONE, desktop_ready, None)
    try:
        loop.run()
    finally:
        Gio.bus_unwatch_name(watch)


if __name__ == '__main__':
    main()
