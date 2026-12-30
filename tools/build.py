"""Reconstruct the signed 1.1.84 archive and filesystem overlays without the signing key."""
import argparse, gzip, hashlib, io, json, os, re, stat, tarfile, subprocess
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
def check(test, message):
    if not test:
        raise ValueError(message)
def sha(b):
    return hashlib.sha256(b).hexdigest()
def read_json(path):
    return json.loads(path.read_bytes())
def safe(root, name):
    p = root / name
    check(not Path(name).is_absolute() and '..' not in Path(name).parts and
          p.resolve() == p and p.is_relative_to(root), 'Unsafe source path')
    return p

def release():
    msg = read_json(ROOT/'update/channel.json')
    rel = msg['release']
    data = json.dumps(rel, ensure_ascii=True, sort_keys=True, separators=(',',':'), allow_nan=False)
    pub = bytes.fromhex((ROOT/'update/verify.pub').read_text().strip())
    Ed25519PublicKey.from_public_bytes(pub).verify(
        bytes.fromhex(msg['signature']), b'TsingWin S800 desktop release v1\0'+data.encode('ascii'))
    check(rel['version']=='1.1.84' and rel['filename']=='S800-Desktop-v1.1.84.tar.gz','Wrong release')
    return rel

def provision(archive, inputs):
    """Extract only the verified non-source assets, never unpack arbitrary archive paths."""
    data = archive.read_bytes()
    check(sha(data)==release()['sha256'], 'Input package signature or checksum mismatch')
    obj = inputs/'objects'
    obj.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as src:
        for e in read_json(ROOT/'update/package.json'):
            if 'external' not in e:
                continue
            member = src.getmember(e['path'])
            check(member.isreg(), 'Unexpected member')
            blob = src.extractfile(member).read()
            check(sha(blob)==e['external']==e['sha256'], 'Mismatched object')
            dest = safe(obj, e['external'])
            if not dest.exists():
                with dest.open('xb') as f:
                    f.write(blob)
            check(sha(dest.read_bytes())==e['external'], 'Untrusted object cache')

def signed_archive(inputs):
    rel = release()
    buf = io.BytesIO()
    files = {}
    with tarfile.open(fileobj=buf,mode='w:',format=tarfile.USTAR_FORMAT) as t:
        for e in read_json(ROOT/'update/package.json'):
            name = e['path']
            check(name.split('/')[0]=='s800-desktop-v11' and '..' not in name.split('/'), 'Bad archive path')
            i = tarfile.TarInfo(name)
            i.mode = e['mode']
            if 'sha256' not in e:
                i.type = tarfile.DIRTYPE
                t.addfile(i)
                continue
            f = safe(ROOT, e['source']) if 'source' in e else safe(inputs/'objects',e['external'])
            data = f.read_bytes()
            check(sha(data)==e['sha256'], 'Release input changed: '+name)
            short = name.split('/',1)[1]
            check(short not in files, 'Duplicate member')
            files[short] = data
            i.size = len(data)
            t.addfile(i,io.BytesIO(data))
    manifest = files.pop('manifest.json')
    check(sha(manifest)==rel['manifest'] and json.loads(manifest)=={k:sha(v) for k,v in files.items()},
          'Payload manifest mismatch')
    # Use a fixed timestamp, OS field, compression level and tar member order.
    target = io.BytesIO()
    with gzip.GzipFile(fileobj=target,mode='wb',mtime=0,compresslevel=9) as out:
        out.write(buf.getvalue())
    blob = target.getvalue()
    check(sha(blob)==rel['sha256'] and len(blob)==rel['size'], 'Signed package not reproduced')
    print('Signed release verified:',len(files),'members',sha(blob))
    return blob

def overlay(profile, inputs):
    check(profile in ('ssd','tf'), 'Unsupported storage profile')
    values = read_json(inputs/'unit.local.json')
    check(re.fullmatch('MINIAI-S900-[A-F0-9]{12}',values['LEGACY_HOST']), 'Bad historical host selector')
    db = read_json(ROOT/'config/overlay.json')
    entries = {**db['shared'],**db[profile]}
    if profile == 'ssd':
        entries.update({'emmc/'+k:v for k,v in db['emmc'].items()})
        check(re.fullmatch('[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}',values['SSD_OPT_UUID']), 'Bad volume UUID')
        entries['host/usr/libexec/miniai-unit'] = {'source':'boot/ssd/miniai-unit.in','mode':0o755}
    output = {}
    for dest,e in sorted(entries.items()):
        check(dest.startswith(('system/','host/','emmc/host/')) and '..' not in dest.split('/'), 'Unsafe target')
        raw = safe(ROOT,e['source']).read_bytes()
        for key in ('LEGACY_HOST','SSD_OPT_UUID'):
            marker = ('@'+key+'@').encode()
            if marker in raw:
                raw=raw.replace(marker,values[key].encode('ascii'))
        if 'sha256' in e:
            check(sha(raw)==e['sha256'],'Source or local binding mismatch: '+dest)
        check(b'\0' not in raw and e['mode'] in (0o755,0o644,0o600,0o700,0o444,0o555,0o664,0o775), 'Unexpected file: '+dest)
        if dest.endswith('.py'):
            compile(raw,dest,'exec')
        output[dest]=(raw,e['mode'])
    return output

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--package',type=Path,help='Original signed offline release to populate the object cache')
    parser.add_argument('--profile',choices=['tf','ssd','both'],default='both')
    args=parser.parse_args()
    inputs=args.inputs.resolve()
    dest=args.out.resolve()
    check(not inputs.is_relative_to(ROOT) and not dest.is_relative_to(ROOT), 'Use external input and output directories')
    check(not dest.exists(), 'Output already exists')
    if args.package:
        provision(args.package,inputs)
    blob=signed_archive(inputs)
    profiles=('tf','ssd') if args.profile=='both' else (args.profile,)
    plans={k:overlay(k,inputs) for k in profiles}
    dest.mkdir(mode=0o700,parents=True)
    (dest/release()['filename']).write_bytes(blob)
    for profile,files in plans.items():
        for name,(data,mode) in files.items():
            p=safe(dest/profile,name)
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as f:
                f.write(data)
            p.chmod(mode)
        print(profile,len(files),'checked')
if __name__=='__main__':
    main()
