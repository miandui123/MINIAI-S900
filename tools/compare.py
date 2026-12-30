"""Compare the captured live code archive with an unpacked build, without extracting it."""
import argparse, os, stat, tarfile
from pathlib import Path
from build import read_json,ROOT,check,sha

def match(root, archive, names, prefix=''):
    found=set()
    with tarfile.open(archive,'r:') as t:
        for item in t:
            path=prefix+item.name
            check(path in names and path not in found and item.isreg(), 'Unexpected or duplicate input')
            check(item.size<=3500000, 'Unexpected file size')
            found.add(path)
            target=root/path
            check(target.is_file() and target.resolve()==target, 'Missing or linked build output: '+path)
            check(target.read_bytes()==t.extractfile(item).read(), 'Live drift: '+path)
            check(item.mode==names[path]['mode'], 'Mode drift: '+path)
            if os.name == 'posix':
                check(stat.S_IMODE(target.stat().st_mode)==item.mode, 'Build mode drift: '+path)
    if names.keys()!=found:
        raise ValueError('Missing items: '+str(sorted(names.keys()-found)))
    return len(found)

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('build',type=Path)
    ap.add_argument('archive',type=Path)
    ap.add_argument('--emmc',type=Path)
    ap.add_argument('--unit-digest',type=Path,help='External digest of SSD miniai-unit, no UUID in the repository')
    args=ap.parse_args()
    db=read_json(ROOT/'config/overlay.json')
    root=args.build.resolve()
    n=match(root,args.archive,{**db['shared'],**db['ssd']})
    print('SSD source files match',n)
    if args.emmc:
        print('eMMC boot scripts match',match(root,args.emmc,{'emmc/'+k:v for k,v in db['emmc'].items()},'emmc/host/'))
    if args.unit_digest:
        check(sha((root/'host/usr/libexec/miniai-unit').read_bytes())==args.unit_digest.read_text().split()[0],
              'SSD boot volume binding mismatch')
        print('Local SSD binding matches')
if __name__=='__main__':
    main()
