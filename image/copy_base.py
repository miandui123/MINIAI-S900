"""Make a disposable build target. No raw disks, existing files or in-place rebuilds."""
from pathlib import Path
import hashlib, os, sys
SEED_SHA='c4f7bdbb483759a6a379e6c2addcde9bc5e0a721b4ae1439a2ab4f1b482f700a'
if __name__=='__main__':
    base, dest = map(Path,sys.argv[1:])
    if not (base.is_file() and not base.is_symlink() and base.stat().st_size==20*1024**3
            and dest.name.endswith('.img.building') and not dest.resolve().is_relative_to(Path(__file__).resolve().parents[1])):
        raise ValueError('Use a clean 20 GiB TF baseline and a new external .img.building path')
    h=hashlib.sha256()
    with base.open('rb') as src, dest.open('xb') as out:
        while b:=src.read(8*1024**2):
            h.update(b)
            out.write(b)
        out.flush()
        os.fsync(out.fileno())
    if h.hexdigest()!=SEED_SHA:
        raise ValueError('Unrecognized baseline, do not use this copy')
    print('Clean TF template verified and copied')
