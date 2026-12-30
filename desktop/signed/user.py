#!/usr/bin/python3
"""Update the managed Labwc file as its owner. Preserve later graphics preferences."""
import hashlib,json,os,stat,sys,tempfile
from pathlib import Path
base=Path('/opt/s800-desktop-v11')
config=Path.home()/'.config'
rc=config/'labwc/rc.xml'
gpu=config/'m6-graphics/workbuddy-cpu'
tracker=Path.home()/'.local/share/s800-ui-v11/workbuddy.json'
prior=(base/'before/rc.xml').read_bytes()
current=(base/'payload/rc.xml').read_bytes()
flag=b'cpu\n'

def check(ok,text):
    if not ok:raise RuntimeError(text)

def validate(p,required=False):
    check(p.resolve()==p and not p.is_symlink(),'path changed '+str(p))
    if required or p.exists():
        st=p.lstat()
        check(st.st_uid==1000 and stat.S_ISREG(st.st_mode),'file owner or type changed '+str(p))

def put(p,data,mode=0o600):
    p.parent.mkdir(exist_ok=True,parents=True,mode=0o700)
    validate(p)
    with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as f:
        f.write(data)
        f.flush()
        os.fchmod(f.fileno(),mode)
    os.replace(f.name,p)

def identity():
    st=gpu.stat()
    return [st.st_dev,st.st_ino,st.st_mtime_ns]

SUITE_DEFAULT=dict(speed=0,factor=100,reverse=False,swap=False,double=400,delay=500,rate=25,num=True,
    clipkey='W-v',shotkey='A-a',clip=False,recsrc='none',region=False,zone='Asia/Shanghai',h24=True,night=0,dpms=0,layout='',layout2='',apps=[],silence=[],quiet=False,guide=False)
SUITE_VALID=dict(speed=range(-100,101),factor=range(25,301),double=range(200,901),delay=range(150,1201),rate=range(5,61),
    clipkey=['W-v','W-C-v','W-S-v'],shotkey=['A-a','C-A-a','C-S-F8'],recsrc=['none','system','mic'],zone=['Asia/Shanghai','Asia/Tokyo','Asia/Singapore','Asia/Dubai','Europe/London','Europe/Paris','America/New_York','America/Los_Angeles','UTC'],night=[0,5200,4500,3800],dpms=[0,5,10,15,30,60])
def generated63(raw):
    import xml.etree.ElementTree as ET
    prefs=config/'s800/preferences.json'
    validate(prefs)
    if prefs.exists() and prefs.stat().st_size>131072:return False
    data=json.loads(prefs.read_bytes()) if prefs.exists() else {}
    if not isinstance(data,dict):return False
    def g(k):
        default=SUITE_DEFAULT[k]
        value=data.get(k,default)
        if type(value)!=type(default) or (k in SUITE_VALID and value not in SUITE_VALID[k]):raise ValueError(k)
        return value
    root=ET.fromstring(current)
    def child(parent,key):
        old=parent.find(key)
        return old if old is not None else ET.SubElement(parent,key)
    lib=child(root,'libinput')
    mouse=lib.find("device[@category='non-touch']")
    if mouse is None:mouse=ET.SubElement(lib,'device',category='non-touch')
    for prop,val in dict(pointerSpeed=g('speed')/100,scrollFactor=g('factor')/100,naturalScroll=g('reverse'),leftHanded=g('swap')).items():
        child(mouse,prop).text=str(val).lower()
    child(child(root,'mouse'),'doubleClickTime').text=str(g('double'))
    kb=child(root,'keyboard')
    for prop,val in dict(repeatRate=g('rate'),repeatDelay=g('delay'),numlock='on' if g('num') else 'off').items():child(kb,prop).text=str(val)
    prefix='gdbus call --session --dest local.m6.Desktop --object-path /local/m6/Desktop --method org.gtk.Actions.Activate '
    for key,command in [(g('clipkey'),prefix+"clipdesk '[]' '{}'"),('W-S-r',prefix+"recorddesk '[]' '{}'"),(g('shotkey'),'/opt/s800-desktop-v11/shortcut snip')]:
        items=kb.findall('keybind')
        existing=next((a for a in items if any(command==v.get('command') for v in a.findall('action')) and a.get('key')!='W-S-s'),None)
        if any(a is not existing and a.get('key','').lower()==key.lower() for a in items):
            return False
        if existing is None:
            existing=ET.SubElement(kb,'keybind')
            ET.SubElement(existing,'action',name='Execute',command=command)
        existing.set('key',key)
    ET.indent(root)
    text=ET.tostring(root,encoding='unicode')+'\n'
    return raw==text.encode()

def main(mode):
    check(os.getuid()==1000 and Path.home()==Path('/home/m6'),'desktop user required')
    validate(rc,True)
    validate(gpu)
    validate(tracker)
    old=rc.read_bytes()
    version11=hashlib.sha256(old).hexdigest() in ('e340d71e0cb4f942b8dc61f4a1a2447324079445620b652b83dc77f52f109a62',
                                                  'c21f2c617ab69202d5c08619269a2427992b1f86a16d3b28d77af3b378f525e2',
                                                  '3a9be2872384a3213697d76b13c455d2745f2a4562a0e582f1c48f16659c178f',
                                                  'f94ddb2ffba66cb046231b58f06e6ac89bcbb38a289d21e45229c850d0549706',
                                                  'ccf5b5b1bcaa008b6bc6bed8a998fd31d5f4f2d90296327fd8cee02a27379618',
                                                  '43a931099ad4d722db1a4ffc9e5e6b3affc49c2d056c1bf4e8002c35b3161779')
    derived=old not in (prior,current) and not version11 and generated63(old)
    check(old in (prior,current) or version11 or derived,'custom Labwc configuration, not replacing')
    if mode=='plan':
        print('Labwc keymap accepted, WorkBuddy preference:', 'stable' if gpu.exists() else 'automatic')
        return
    if mode in ('apply','adopt'):
        if not tracker.exists():
            created=not gpu.exists()
            if created:
                put(gpu,flag)
            if mode=='adopt':
                check(gpu.read_bytes()==flag and (old==current or version11),'wrong initial deployment state')
                created=True
            data={'owned':identity() if created else None}
            put(tracker,json.dumps(data).encode())
        if old!=current and not derived:
            put(rc,current,0o644)
    elif mode=='rollback':
        if old!=prior:put(rc,prior,0o644)
        if tracker.is_file():
            record=json.loads(tracker.read_bytes())
            if gpu.exists() and identity()==record.get('owned') and gpu.read_bytes()==flag:
                gpu.unlink()
            tracker.unlink()
    elif mode not in ('verify','original'):
        raise ValueError(mode)
    wanted=prior if mode in ('original','rollback') else current
    check((rc.read_bytes()==wanted or (derived and wanted==current and rc.read_bytes()==old)) and wanted==Path('/opt/m6-shell/rc.xml').read_bytes(),'Labwc mismatch')
    print('User keymap OK. WorkBuddy preference:', 'stable' if gpu.exists() else 'automatic')

if __name__=='__main__':main(sys.argv[1])
