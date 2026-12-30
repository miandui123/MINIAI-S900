"""Only remove unmodified, shipped templates on uninstall."""
from pathlib import Path
import os
def update(home,install):
    dest=home/'模板'
    if dest.resolve()!=dest or not dest.is_dir() or dest.stat().st_uid!=os.getuid():return
    for src in Path(__file__).with_name('templates').iterdir():
        p=dest/src.name
        if install:
            try:
                with p.open('xb') as f:f.write(src.read_bytes())
            except FileExistsError:pass
        elif not p.is_symlink() and p.is_file() and p.stat().st_size==src.stat().st_size and p.read_bytes()==src.read_bytes():
            p.unlink()
