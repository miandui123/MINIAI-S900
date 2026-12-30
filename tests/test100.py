"""Offline regression checks for the WorkBuddy session wrapper."""
import ast
import unittest

from pathlib import Path
root=Path(__file__).resolve().parents[1]


def parts(source):
    return {n.name: ast.dump(n) for n in ast.parse(source).body
            if isinstance(n, ast.FunctionDef)}


class TestLauncher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orig = (root/'tests/fixtures/vendor_workbuddy.previous.py').read_text(encoding="utf-8")
        cls.new = (root/'store/vendor_workbuddy.py').read_text(encoding='utf8')

    def test_input_transport(self):
        self.assertIn("xdisplay,x11,_qa=", self.new)
        self.assertIn("'--ro-bind',x11,x11,", self.new)
        self.assertNotIn("'--ro-bind',user_run/wayland", self.new)
        self.assertNotIn("--enable-wayland-ime", self.new)
        for entry in ("'--ozone-platform=x11'", "'--gtk-version=3'", "DISPLAY=xdisplay",
                      "GDK_BACKEND='x11'", "GTK_IM_MODULE='ibus'", "XMODIFIERS='@im=ibus'",
                      "IBUS_ADDRESS='unix:path='+str(run/'ibus-r5s')"):
            self.assertIn(entry, self.new)

    def test_desktop_integrations(self):
        before, after = parts(self.orig), parts(self.new)
        for name in ('restore_window', 'connect_outputs'):
            self.assertEqual(before[name], after[name])
        self.assertIn("'--class=WorkBuddy'", self.new)
        self.assertIn("profile=user_home/'.local/share/workbuddy-desktop/home'", self.new)

    def test_process_isolation_and_graphics(self):
        for entry in ("'--unshare-pid','--unshare-ipc','--new-session'",
                      "'--ro-bind',payload", "'--disable-gpu'", "'--force-prefers-reduced-motion'",
                      "'--use-gl=angle'", "'--use-angle=gles'"):
            self.assertIn(entry, self.new)
        self.assertNotIn('--no-sandbox', self.new)
        self.assertNotIn("'/tmp/.X11-unix'", self.new)


if __name__ == '__main__':
    unittest.main()
