"""Derive non-portable selectors from approved files, outside the Git checkout."""
import argparse,json,os,re,tarfile
from pathlib import Path
from build import ROOT,check,read_json,sha

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('capture',type=Path)
    ap.add_argument('inputs',type=Path)
    ap.add_argument('--ssd-unit',type=Path,help='Local copy of /usr/libexec/miniai-unit, for the original SSD only')
    a=ap.parse_args()
    inputs=a.inputs.resolve()
    check(not inputs.is_relative_to(ROOT), 'Place all local inputs outside Git')
    entries=read_json(ROOT/'config/overlay.json')['shared']
    selectors=set()
    with tarfile.open(a.capture,mode='r:') as archive:
        for f in ('rustdesk_18.py','vendor_store.py'):
            name='system/opt/miniai-store/'+f
            item=archive.getmember(name)
            check(item.isreg() and item.size<1048576,'Invalid selector source')
            data=archive.extractfile(item).read()
            check(sha(data)==entries[name]['sha256'], 'Verify the capture came from the expected baseline')
            selectors.update(re.findall(rb'MINIAI-S900-[0-9A-F]{12}\b',data))
    check(len(selectors)==1,'Conflicting legacy selectors')
    values={'LEGACY_HOST':selectors.pop().decode('ascii')}
    if a.ssd_unit:
        data=a.ssd_unit.read_bytes()
        matches=re.findall(rb'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}',data)
        check(len(matches)==1 and data.replace(matches[0],b'@SSD_OPT_UUID@')==(ROOT/'boot/ssd/miniai-unit.in').read_bytes(),
              'SSD boot unit is not the archived template')
        values['SSD_OPT_UUID']=matches[0].decode('ascii')
    inputs.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(inputs/'unit.local.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:
        json.dump(values,f)
    print('External selector file created')
if __name__=='__main__':
    main()
