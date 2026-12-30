#!/usr/bin/python3
"""Small reversible camera add-on for the S800 1.1.4 desktop namespace."""
import fcntl,hashlib,json,os,runpy,subprocess,sys
from pathlib import Path

ROOT=Path('/opt/s800-usb-av')
GFX=Path('/opt/m6-accel/bin/deploy.py')
SESSION=Path('/usr/local/libexec/r5s-session')
BROWSER=Path('/opt/m6-shell/s800/s800-browser')
ORIG_SESSION=GFX.parent/'r5s-session'
ORIG_BROWSER=Path('/opt/s800-desktop-v1/payload/s800-browser')

def check(ok,why):
    if not ok:raise RuntimeError(str(why))
def sha(data):
    return hashlib.sha256(data).hexdigest()
def read(p,digest):
    check(p.is_file() and p.resolve()==p,p)
    for item in (p,*p.parents):
        s=item.stat()
        check(s.st_uid==0 and not s.st_mode&0o022,item)
    data=p.read_bytes()
    check(sha(data)==digest,p)
    return data
def prepared():
    old=read(ORIG_SESSION,'87192176f7777922b8aa3f6e8926378285b52423546130641592283a6ddb3082')
    browser=read(ORIG_BROWSER,'07024344b981a6253cfac9f8ddfa3b7714002dbaa52aebf3dca55b878e0c6db1')
    cold=read(ROOT/'coldplug.sh','131545b002c777ef5de37f770aeef2352f457db5f01c12e5a02cf749de20f7f8')
    video=read(ROOT/'browser-usb.py','a795d2dc2fd88f9a8c2736ec6f317d8d4cad304c374a9af954f8a60ef2aee798')
    mark=b'udevadm settle --timeout=8 || true'
    new=old.replace(mark,cold+mark)
    launcher=browser.replace(b'def directory(p):',video+b'def directory(p):')
    mark=b"    if (run/'pulse/native').is_socket():"
    launcher=launcher.replace(mark,b"    for device in usb_video_devices():\n        args+=['--dev-bind-try',device,device]\n"+mark)
    check(sha(new)=='63de21b4dc7223ea7b2cdd5b14b2110b19e915f02698b6e32473fcab522acffb','unexpected session')
    check(sha(launcher)=='45e4c829f91692c3633ca5967c728ed0f8f88239efb343c05c1b13df8faf2186','unexpected launcher')
    compile(launcher,str(BROWSER),'exec')
    subprocess.run(['/bin/sh','-n'],input=new,check=True)
    return {SESSION:(old,new),BROWSER:(browser,launcher)}
def main(mode):
    check(mode in ('check','install','verify','rollback'),'unknown operation')
    check(os.geteuid()==0 and Path(__file__).resolve()==ROOT/'desktop.py','run in the S800 desktop namespace')
    read(GFX,'6bf47a7fdb343eb95036b0769b4bf048c478dbb6044c053f31ddd4faa3dab388')
    api=runpy.run_path(str(GFX))
    lock=(api['B']/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    src=prepared()
    dbfile=api['DB']
    def record(data):
        return api['regular'](data,0o755)
    def validate(p):
        check(p.resolve()==p and p.is_file(),p)
        for parent in p.parents:
            st=parent.stat()
            check(st.st_uid==0 and not st.st_mode&0o022,parent)
        check(api['state'](p) in tuple(map(record,src[p])),'unrecognized version '+str(p))
        return p.read_bytes()
    prev={p:validate(p) for p in src}
    db=json.loads(dbfile.read_bytes())
    check(str(BROWSER) not in db and record(prev[SESSION])==db[str(SESSION)]['new'],'tracking changed')
    if mode=='check':
        print('Original and new versions checked, stock files preserved')
        return
    target={p:pair[int(mode!='rollback')] for p,pair in src.items()}
    def write(p,data):
        if p==SESSION:
            api['install'](json.loads(dbfile.read_bytes()),{p:(record(data),data)},False)
        else:
            api['put'](p,record(data),data)
        check(validate(p)==data,p)
    changed=[]
    try:
        if mode!='verify':
            for p in (SESSION,BROWSER):
                if prev[p]==target[p]:continue
                check(validate(p)==prev[p],'file changed '+str(p))
                changed.append(p)
                write(p,target[p])
        for p,buf in target.items():check(validate(p)==buf,p)
        check(json.loads(dbfile.read_bytes())[str(SESSION)]['new']==record(target[SESSION]),'session tracking')
        print('Verified',mode,'S800 USB camera session and browser')
    except BaseException:
        for p in reversed(changed):
            if api['state'](p)==record(target[p]):write(p,prev[p])
        raise
if __name__=='__main__':main(sys.argv[1])
