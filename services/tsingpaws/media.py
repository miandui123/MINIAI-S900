import os,sys,signal,time,json,subprocess as sp,threading
from pathlib import Path
sys.path[:0]=[sys.argv[1],'/opt/tsingpaws-m6','/opt/tsingpaws-m6/factory/device/common/ai-album-init/runtime']
from environment import ALBUM,DATA,PICO
import ai_bridge,album_owner,album_binding_worker as binding
assert os.getuid()==1000 and Path.home()==Path('/home/m6')
os.umask(0o077)
stop=threading.Event()
signal.signal(signal.SIGTERM,lambda *_:stop.set())
server=ai_bridge.start()
owner=ALBUM/'device-owner.json'
identity=PICO/'secrets/channels/tsingpawsapp/device.json'
cfg=ALBUM/'relay.json'
mapping=ALBUM/'mapping.json'
agent=Path('/opt/tsingpaws-m6/factory/device/common/ai-album-init/runtime/service-agent/service_agent.py')
album_owner.ensure_owner(owner)
album_owner.private_save(cfg,dict(identity_file=str(identity),owner_file=str(owner),mapping_file=str(mapping),auto_owner=True))
print('AI center ready')
proc=key=None
def terminate():
    global proc
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try:proc.wait(4)
        except sp.TimeoutExpired:proc.kill();proc.wait()
    proc=None
def current():
    try:
        channel=json.loads((PICO/'config.json').read_bytes())['channels']['tsingpawsapp']
        if not channel.get('enabled') or channel.get('relay_base_url','').rstrip('/')!='https://tsingpaws.tsingwin.cloud':return None
        if not identity.is_file() or identity.is_symlink() or identity.stat().st_mode&0o077:return None
        value=album_owner.read_private(identity)
        if value.get('relay_base','').rstrip('/')!='https://tsingpaws.tsingwin.cloud':return None
        if value.get('version')==1 and value.get('device_id') and value.get('device_token'):
            return value['device_id'],str(value.get('binding_epoch') or ''),identity.stat().st_ino
    except Exception:pass
try:
    while not stop.wait(2):
        next_key=current()
        if key!=next_key:
            terminate()
            key=None
            if not next_key:continue
            try:
                # The native channel persists an authenticated binding epoch atomically.
                # The companion still verifies Relay's tunnel handshake before any grant.
                desired=dict(device_id=next_key[0],bound=bool(next_key[1]),binding_epoch=next_key[1])
                binding.synchronize(desired,config_path=cfg,control=lambda action:terminate() if action=='stop' else None)
                if next_key!=current():continue
                key=next_key
            except Exception:
                print('album grant transition pending')
                stop.wait(8);continue
        if not key or not key[1]:continue
        if mapping.exists():
            stored=album_owner.read_private(mapping)
            if (stored.get('device_id'),str(stored.get('binding_epoch')))!=key[:2]:
                # A prior user's grant cannot authorize a different owner.
                terminate();continue
        if proc is None or proc.poll() is not None:
            proc=sp.Popen([sys.executable,'-IB',str(agent),str(cfg)],stdin=sp.DEVNULL)
finally:
    terminate();server.shutdown();server.server_close()
