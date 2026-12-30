"""Run as the desktop user. No removable device is read or mounted."""
import runpy
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

mod = runpy.run_path(str((Path(__file__).resolve().parents[1]/'desktop/session/usr/local/libexec/miniai-usb.py')))
service = mod['SERVICE']
Monitor = mod['Monitor']
medium = mod['medium']


class Proxy:
    def __init__(self, **kw):
        self.values = kw
        self.calls = []

    def get_cached_property(self, key):
        if key not in self.values:
            return None
        return SimpleNamespace(unpack=lambda: self.values[key])

    def call(self, method, params, *_):
        self.calls.append((method, params.unpack()[0]))


class TestMonitor(unittest.TestCase):
    def setUp(self):
        self.block = Proxy(Drive='/usb', Device=b'/dev/sdb1\0', HintIgnore=False,
                           HintSystem=False, IdUsage='filesystem', IdType='vfat',
                           HintAuto=True, DeviceNumber=2065)
        self.drive = Proxy(MediaAvailable=True, ConnectionBus='usb', Removable=True)
        self.fs = Proxy(MountPoints=[])
        self.obj = SimpleNamespace(get_object_path=lambda: '/block/sdb1',
            get_interface=lambda name: {service + '.Filesystem': self.fs,
                                        service + '.Block': self.block}.get(name))
        self.m = Monitor.__new__(Monitor)
        self.m.seen = {}
        self.m.bus = SimpleNamespace(get_objects=lambda: [self.obj],
                                     get_interface=lambda *a: self.drive)

    def test_ignore_internal_unknown_and_unavailable(self):
        for p, changes in [(self.block, dict(HintSystem=True, HintIgnore=True, IdUsage='crypto',
                                             IdType='unknown', Device=b'/dev/mmcblk0p1\0', HintAuto=False)),
                           (self.drive, dict(ConnectionBus='ata', Removable=False, MediaAvailable=False))]:
            for k, v in changes.items():
                with self.subTest(k=k), patch.dict(p.values, {k: v}):
                    self.assertIsNone(medium(self.block, self.drive))

    def test_no_readonly_override_for_any_supported_usb_filesystem(self):
        for serial, fstype in enumerate(sorted(mod['TYPES'])):
            with self.subTest(fstype=fstype):
                self.block.values['IdType'] = fstype
                with patch.dict(Monitor.scan.__globals__, {
                        'medium': lambda *_: ('/dev/sdb1', str(serial))}):
                    self.m.scan()
                self.assertEqual(len(self.fs.calls), serial + 1)
                self.assertEqual(self.fs.calls[-1][1]['options'], 'noexec')

    def test_mount_once_per_insertion(self):
        with patch.dict(Monitor.scan.__globals__, {'medium': lambda *_: ('/dev/sdb1','1')}):
            self.m.scan()
            self.m.scan()
            self.fs.values['MountPoints'] = [b'/media/test']
            self.m.scan()
            self.fs.values['MountPoints'] = []
            self.m.scan()
            self.assertEqual(len(self.fs.calls), 1)
            self.assertTrue(self.fs.calls[0][1]['auth.no_user_interaction'])
            self.assertIn('noexec', self.fs.calls[0][1]['options'])
            self.m.removed(None, self.obj)
            self.m.scan()
            self.assertEqual(len(self.fs.calls), 2)

    def test_preexisting_and_replaced_medium(self):
        with patch.dict(Monitor.scan.__globals__, {'medium': lambda *_: ('/dev/sdb1',seq)}):
            seq = 1
            self.fs.values['MountPoints'] = [b'/media/test']
            self.m.scan()
            self.fs.values['MountPoints'] = []
            self.m.scan()
            self.assertFalse(self.fs.calls)
            seq = 2
            self.m.scan()
            self.assertEqual(len(self.fs.calls), 1)


if __name__ == '__main__':
    unittest.main()
