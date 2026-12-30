"""Exercise the actual boot decisions with fake media. Never call mount, reboot or switch."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

boot=Path(__file__).resolve().parents[1]/'boot/emmc/usr/libexec/miniai-nvme-boot'

class SSDTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.ctrl=self.root/'ctrl'
        for name in ['ctrl','lo','rw/root','rw/work','next/etc','next/opt','next/lib/modules/'+os.uname().release]:
            (self.root/name).mkdir(parents=True,exist_ok=True)
        for name in ['next/opt/m6-desktop/system/usr/local/libexec/m6-init.py','next/sbin/procd','next/etc/rc.d/S99miniai-nvme-ok']:
            p=self.root/name
            p.parent.mkdir(exist_ok=True,parents=True)
            p.touch(mode=0o755)
        for name,data in {'ctrl/enabled':'1','serial':'sample','next/opt/.miniai-medium':'NVME','medium':'1',
                          'next/etc/miniai-nvme-id':'p2','next/opt/.miniai-nvme-id':'p3',
                          'cmdline':'root=/dev/mmcblk2p8 data=/dev/mmcblk2p9','bootid':'sample'}.items():
            (self.root/name).write_text(data)
        drive=hashlib.sha256(b'sample').hexdigest()
        (self.ctrl/'targets').write_text(f'drive={drive}\nro_id=p1\nrw_id=p2\nopt_id=p3\n')
        s=boot.read_text()
        for old,new in {
            'ctl=/etc/miniai-nvme':'ctl=./ctrl','lo=/mnt/.mn-ro':'lo=./lo','rw=/mnt/.mn-rw':'rw=./rw',
            'next=/mnt/.mn-system':'next=./next','/dev/kmsg':'./messages','/proc/cmdline':'./cmdline',
            '/proc/sys/kernel/random/boot_id':'./bootid','/sys/class/nvme/nvme0/serial':'./serial',
            '-b /dev/nvme0n1p3':'-f ./medium','/usr/sbin/blkid':'fake_id',
            '/usr/libexec/miniai-switch':'fake_handover'}.items():
            self.assertIn(old,s)
            s=s.replace(old,new)
        self.assertNotIn('/mnt/',s)
        self.script="""
mount() { return 0; }
umount() { return 0; }
mountpoint() { return 1; }
fsync() { return 0; }
sync() { return 0; }
sleep() { return 0; }
fake_id() { echo "p$i"; }
fake_handover() { touch ./handover; }
"""+s
    def attempt(self,result):
        p=subprocess.run(['/bin/sh','-s'],input=self.script,cwd=self.root,text=True,timeout=4,capture_output=True)
        self.assertEqual(p.returncode,result,p.stderr)
        return (self.root/'handover').exists()
    def test_success(self):
        self.assertTrue(self.attempt(0))
    def test_absent(self):
        (self.root/'medium').unlink()
        self.assertFalse(self.attempt(1))
        self.assertEqual((self.ctrl/'last-failure').read_text().strip(),'NVMe absent')
    def test_foreign_drive(self):
        (self.root/'serial').write_text('other')
        self.assertFalse(self.attempt(1))
        self.assertEqual((self.ctrl/'last-failure').read_text().strip(),'drive identity')
    def test_one_retry_then_maintenance(self):
        (self.ctrl/'attempt').write_text('old')
        self.assertTrue(self.attempt(0))
        (self.root/'handover').unlink()
        self.assertFalse(self.attempt(0))
        self.assertTrue((self.ctrl/'last-unconfirmed').exists())
    def test_health_timeout(self):
        for p in ('attempt','timed-out'):
            (self.ctrl/p).write_text('late')
        self.assertFalse(self.attempt(0))
        self.assertFalse((self.ctrl/'attempt').exists())
    def test_mixed_volumes(self):
        (self.root/'next/opt/.miniai-nvme-id').write_text('other')
        self.assertFalse(self.attempt(1))
        self.assertEqual((self.ctrl/'last-failure').read_text().strip(),'application identity')
