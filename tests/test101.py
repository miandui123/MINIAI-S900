"""Run without X, IBus, a compositor, or user session."""
import ast
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from hashlib import sha256
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'desktop/input'
def recorded():
    return (root/'engine101.py').read_bytes(),(root/'daemon.py').read_bytes()



def method(name,env):
    nodes=ast.walk(ast.parse(recorded()[0]))
    fn,=[f for f in nodes if isinstance(f,ast.FunctionDef) and f.name==name]
    exec(compile(ast.Module(body=[fn],type_ignores=[]),'<test>','exec'),env)
    return env[name]


class Tests(unittest.TestCase):
    def setUp(self):
        self.geo=Mock()
        self.a=NS(x=110,y=460,width=285,height=61)
        self.geo.candidate.return_value=(277,self.a)
        self.geo.wlroots.return_value=True
        self.sync=method('sync_geometry',{})
        self.geo.window_ids.return_value=[41,42]

    def call(self,key=('begin',None)):
        return self.sync(self.geo,*key)

    def test_no_snapshot_or_text(self):
        engine,daemon=recorded()
        self.assertIn(sha256(engine).hexdigest().encode(),daemon)
        for word in (b'XGetImage',b'grim',b'GetText(',b'XTestFake',b'wl-paste'):
            self.assertNotIn(word,engine)

    def test_initial_missing_is_not_a_reason_to_hide(self):
        k=self.call()
        self.geo.window_ids.assert_not_called()
        self.assertEqual(self.geo.x.XMoveWindow.call_count,2)
        self.geo.window_ids.return_value=[41,277]
        self.assertEqual(self.call(k),('stop',None))
        self.geo.x.XUnmapWindow.assert_not_called()

    def test_missing_or_unknown_list_skips(self):
        for unknown in (None,[]):
            self.geo.window_ids.return_value=unknown
            self.assertEqual(self.call(self.call()),('stop',None))
        self.geo.x.XUnmapWindow.assert_not_called()

    def test_late_presence_and_movement(self):
        k=self.call(self.call())
        self.geo.window_ids.return_value=[277]
        self.assertEqual(self.call(k),('stop',None))
        self.geo.window_ids.return_value=[41]
        self.a.y += 24
        self.assertEqual(self.call(k),('stop',None))
        self.geo.x.XUnmapWindow.assert_not_called()

    def test_missing_then_recovered(self):
        k=self.call(self.call(self.call()))
        self.assertEqual(k[0],'settle')
        self.geo.x.XUnmapWindow.assert_called_once()
        self.geo.display.sync.assert_called_once()
        self.geo.x.XMapRaised.assert_called_once()
        self.geo.window_ids.return_value=[41,277]
        self.assertEqual(self.call(self.call(k)),('stop',None))
        self.assertEqual(self.geo.x.XUnmapWindow.call_count,1)

    def test_no_infinite_retry(self):
        key=('begin',None)
        for _ in range(6):
            key=self.call(key)
        self.assertEqual(key,('stop',None))
        self.assertEqual(self.geo.x.XMapRaised.call_count,2)

    def test_private_focus_and_cancel_guards(self):
        show=method('show_popup',dict(xgeom=self.geo,active_origin=lambda:(32,0,0,500,700)))
        props=dict(preedit_length=1,active=True,focused=True,current='/ic',private=False,
                   caps=False,origin=(32,0,0,500,700))
        for k,v in [('private',True),('focused',False),('preedit_length',0),('caps',True),
                    ('origin',None),('origin',(31,120,120,800,600)),('current',None)]:
            self.assertFalse(show(NS(**{**props,k:v})))
        self.geo.sync_geometry.assert_not_called()

    def test_no_unrelated_surface(self):
        self.geo.wlroots.return_value=False
        self.assertEqual(self.call(),('stop',None))
        self.geo.wlroots.return_value=True
        self.a.height=32
        self.assertEqual(self.call(),('stop',None))
        self.geo.x.XMoveWindow.assert_not_called()
        self.geo.x.XUnmapWindow.assert_not_called()


if __name__=='__main__':
    unittest.main()
