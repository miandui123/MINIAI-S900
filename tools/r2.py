"""Keep the preset outside Git and outside the eMMC maintenance root."""
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME = 'r2-root.hash'


def validate(data):
    if not re.fullmatch(rb'\$6\$[a-zA-Z0-9./]{1,16}\$[a-zA-Z0-9./]{86}\n?', data):
        raise ValueError('Expected one SHA-512 crypt value. See docs/R2.md')
    return data.rstrip(b'\n') + b'\n'


def read_private(path):
    if path.resolve().is_relative_to(ROOT):
        raise ValueError('R2 inputs must be outside the source tree')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as f:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_nlink != 1
                or st.st_uid not in (os.getuid(), int(os.environ.get('SUDO_UID', os.getuid())))):
            raise ValueError('R2 input must be a private regular file (0600)')
        return validate(f.read(129))


def provision(inputs):
    value = os.environ.pop('MINIAI_R2_HASH', None)
    path = os.environ.get('MINIAI_R2_HASH_FILE')
    if value is not None and path:
        raise ValueError('Choose one R2 provisioning source')
    if value is not None:
        data = validate(value.encode())
    else:
        folder = Path(os.environ.get('MINIAI_OFFLINE_TF') or Path.home()/'.config/miniai-s900')
        try:
            data = read_private(Path(path) if path else folder/NAME)
        except FileNotFoundError:
            raise SystemExit('Missing private R2 input. See docs/R2.md. No image was generated.')
    dest = inputs/NAME
    if dest.resolve().is_relative_to(ROOT):
        raise ValueError('Private staging directory required')
    with dest.open('xb') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(data)


def install(layer, host, verify):
    if layer.name != 'tf' or layer.parent.name != 'layers':
        raise ValueError('Unexpected TF layer path')
    value = read_private(layer.parent.parent/'inputs'/NAME)
    dest = host/'opt/.miniai-r2'
    if not verify:
        with dest.open('xb') as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(value)
    if dest.lstat().st_uid != 0 or stat.S_IMODE(dest.lstat().st_mode) != 0o600 or read_private(dest) != value:
        raise ValueError('R2 readback failed')


if __name__ == '__main__':
    import getpass
    import subprocess
    if len(sys.argv) != 2 or not sys.stdin.isatty():
        raise SystemExit('Run in a terminal: python3 -IB tools/r2.py /private/path/r2-root.hash')
    path = Path(sys.argv[1]).absolute()
    if path.resolve().is_relative_to(ROOT) or path.exists() or path.is_symlink():
        raise SystemExit('Use a new file outside the repository')
    first = getpass.getpass('R2 router password: ')
    if not re.fullmatch(r'[!-~]{8,64}', first) or first != getpass.getpass('Repeat: '):
        raise SystemExit('Expected matching passwords of 8-64 printable ASCII characters without spaces')
    data = subprocess.run(['openssl','passwd','-6','-stdin'], input=first.encode()+b'\n',
                          stdout=subprocess.PIPE, check=True).stdout
    os.umask(0o077)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(validate(data))
    print('Saved private R2 build input')
