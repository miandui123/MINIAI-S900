"""Keep the installed GTK window and use the local album's own login API."""
import http.client,importlib.util,json,os,sys,stat
from pathlib import Path
from urllib.parse import urlparse
os.umask(0o077)
sys.path[:0]=['/opt/miniai-store','/opt/tsingpaws-m6']
import ai_local as ai,tsingpaws_desktop as td,engine
from environment import ALBUM
from gi import require_version
require_version('Soup','3.0')
from gi.repository import Soup
dest=Path(sys.argv[1])
if os.getuid()!=1000 or dest.resolve()!=dest or dest!=engine.ni.current(ai.ALBUM):raise ValueError('Unexpected album release')
ui=dest/'files/ui/desktop.py'
td.check_file(ui,'c434dfa3cdb852ab4c4b102c6b9df3354b279e2c4f7fabab3cfc95ebbd9df52d')
spec=importlib.util.spec_from_file_location('m6_album_ui',ui)
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
assert app.URL=='http://127.0.0.1:2283/' and app.DATA==ALBUM
def local_cookies():
    if not ai.running(ALBUM) or not (ALBUM/'ready').exists():return []
    owner=td.read_private_json(ALBUM/'device-owner.json')
    h=http.client.HTTPConnection('127.0.0.1',2283,timeout=9)
    try:
        h.request('POST','/api/auth/login',json.dumps({k:owner[k] for k in ('email','password')}),
            headers={'Content-Type':'application/json','Origin':app.URL.rstrip('/')})
        r=h.getresponse();data=json.loads(r.read(32768))
        if r.status not in (200,201) or not owner.get('user_id') or data.get('userId')!=owner['user_id']:return []
        uri=app.GLib.Uri.parse(app.URL,app.GLib.UriFlags.NONE)
        cookies=[]
        for name,value in r.getheaders():
            if name.lower()!='set-cookie':continue
            c=Soup.Cookie.parse(value,uri)
            if c and c.get_domain()=='127.0.0.1' and c.get_name() in ('immich_access_token','immich_auth_type','immich_is_authenticated'):
                cookies.append(c)
        return cookies if len(cookies)==3 else []
    finally:h.close()
class Album(app.Desktop):
    def do_startup(self):
        # The host process owns the AI bridge independently of this window.
        if Path('/opt/tsingpaws-m6/managed').is_file():
            import types
            sys.modules['ai_bridge']=types.SimpleNamespace(start=lambda:None)
        super().do_startup()
    def build(self):
        super().build()
        try:cookies=local_cookies()
        except Exception:cookies=[]
        if not cookies:return
        self.view.stop_loading()
        manager=self.ctx.get_cookie_manager()
        def add(m=None,res=None,*_):
            if m is not None:
                try:m.add_cookie_finish(res)
                except Exception:cookies.clear()
            if cookies:manager.add_cookie(cookies.pop(),None,add,None)
            else:self.view.load_uri(app.URL+'photos')
        add()
sys.exit(Album().run(sys.argv[:1]))
