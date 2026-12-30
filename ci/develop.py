"""Build a development-only desktop and layer plan. Never read a release signing key."""
import gzip
import io
import json
from pathlib import Path
import re
import shutil
import sys
import tarfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build
from build import check, read_json, safe, sha

VERSION = '1.1.9001'
DOMAIN = b'TsingWin S800 desktop release v1\0'
PREFIX = 's800-desktop-v11/'
BASE = 'system/opt/' + PREFIX


def canonical(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('ascii')


def replace_once(data, old, new):
    check(data.count(old) == 1, 'Development template out of sync: '+old[:32])
    return data.replace(old, new)


def stage(tree, inputs, original, pub):
    # Preserve the signed archive and the developer's files. All substitutions
    # including the test trust anchor are made in the disposable checkout only.
    prod = (ROOT/'update/verify.pub').read_text().strip()
    check(prod != pub, 'Test and production identities must differ')
    cfg = read_json(tree/'config/overlay.json')
    for path in ('desktop/signed/payload/shell.py', 'update/update_apply.py'):
        p = safe(tree,path)
        text = replace_once(p.read_text(), "S8_KEY='"+prod+"'", "S8_KEY='"+pub+"'")
        text = replace_once(text, "S8_VERSION='1.1.84'", "S8_VERSION='"+VERSION+"'")
        if path.endswith('/shell.py'):
            text = replace_once(text, "S8_DESKTOP_VERSION='1.1.84'",
                                "S8_DESKTOP_VERSION='"+VERSION+"'")
        p.write_text(text)

    root = tree/'desktop/signed'
    # Only the exact predecessor's payload is admitted in addition to existing entries.
    prior = {k.split('/')[1]:v for k,v in original.items() if k.startswith('payload/')}
    admin = root/'admin.py'
    text = replace_once(admin.read_text(), 'for previous in (V117,',
                        'for previous in ('+repr(prior)+',V117,')
    admin.write_text(text)

    broker = root/'powerd.py'
    code = broker.read_text()
    for attr,path,src in [('UPDATE_SHA','update_apply.py',tree/'update/update_apply.py'),
                          ('SHELL_SHA','payload/shell.py',root/'payload/shell.py')]:
        code = replace_once(code, attr+" = '"+original[path]+"'",
                            attr+" = '"+sha(src.read_bytes())+"'")
    broker.write_text(code)

    members=read_json(tree/'update/package.json')
    payload={}
    for entry in members:
        if 'sha256' not in entry:
            continue
        name=entry['path']
        check(name.startswith(PREFIX) and '..' not in name.split('/'),'Invalid package path')
        leaf=name[len(PREFIX):]
        if leaf=='manifest.json':
            continue
        check(leaf in original and leaf not in payload,'Unexpected archive member '+leaf)
        if 'source' in entry:
            check(cfg['shared'][BASE+leaf]['source']==entry['source'],'Inconsistent source mapping '+leaf)
            data=safe(tree,entry['source']).read_bytes()
        else:
            data=safe(inputs/'objects',entry['external']).read_bytes()
            check(sha(data)==entry['external']==original[leaf],'Invalid binary '+leaf)
        if leaf in ('s800-power.start','s800-power.init'):
            check(sha(data)==original[leaf],'Changing the service loader requires a separate release')
        if leaf.endswith('.py'):
            compile(data,leaf,'exec')
        payload[leaf]=data
    check(payload.keys()==original.keys(),'Desktop file set changed')
    manifest={k:sha(v) for k,v in payload.items()}
    payload['manifest.json']=canonical(manifest)+b'\n'
    (root/'manifest.json').write_bytes(payload['manifest.json'])
    changes=[]
    for group,items in cfg.items():
        for name,entry in items.items():
            src=safe(tree,entry['source'])
            data=src.read_bytes()
            if b'@LEGACY_HOST@' in data:
                # Preserve the original device-binding check.
                continue
            if sha(data)!=entry['sha256']:
                changes.append(entry['source'])
                entry['sha256']=sha(data)
    (tree/'config/overlay.json').write_bytes(canonical(cfg)+b'\n')
    return members,payload,sorted(set(changes))


def pack(members,files):
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w:',format=tarfile.USTAR_FORMAT) as tar:
        for row in members:
            entry=tarfile.TarInfo(row['path'])
            entry.mode=row['mode']
            if 'sha256' not in row:
                entry.type=tarfile.DIRTYPE
                tar.addfile(entry)
            else:
                data=files[row['path'][len(PREFIX):]]
                entry.size=len(data)
                tar.addfile(entry,io.BytesIO(data))
    result=io.BytesIO()
    with gzip.GzipFile(fileobj=result,mode='wb',mtime=0,compresslevel=9) as out:
        out.write(buf.getvalue())
    return result.getvalue()


def layers(tree,work):
    build.ROOT=tree
    for name,(data,mode) in build.overlay('tf',work/'inputs').items():
        p=safe(work/'layers/tf',name)
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('xb') as f:
            f.write(data)
        p.chmod(mode)


def main(work,medium):
    check(not work.is_relative_to(ROOT),'Development files must live outside the source tree')
    rel=build.release()
    archive=work/'original.tar.gz'
    check(sha(archive.read_bytes())==rel['sha256'],'Untrusted baseline')
    with tarfile.open(archive,mode='r:gz') as tf:
        baseline=tf.extractfile(PREFIX+'manifest.json').read()
    check(sha(baseline)==rel['manifest'],'Baseline manifest changed')
    original=json.loads(baseline)
    key=Ed25519PrivateKey.generate()
    pub=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
    tree=work/'devsrc'
    shutil.copytree(ROOT,tree,ignore=shutil.ignore_patterns('.git','__pycache__'),symlinks=True)
    members,files,changes=stage(tree,work/'inputs',original,pub)
    data=pack(members,files)
    # Exercise the unchanged update protocol using a one-use identity.
    # The stable verifier must reject this envelope in all cases.
    next_rel=dict(rel,version=VERSION,previous=rel['version'],base=rel['manifest'],
                  filename='S800-Desktop-v'+VERSION+'.tar.gz',manifest=sha(files['manifest.json']),
                  sha256=sha(data),size=len(data),notes=['DEV isolated upgrade test'])
    sig=key.sign(DOMAIN+canonical(next_rel))
    key.public_key().verify(sig,DOMAIN+canonical(next_rel))
    out=work/'out'
    (out/'DEV-desktop.tar.gz').write_bytes(data)
    (out/'DEV-channel.json').write_bytes(canonical({'release':next_rel,'signature':sig.hex()})+b'\n')
    (out/'DEV-info.json').write_bytes(canonical(dict(version=VERSION,public=pub,changed=changes,
                                                   manifest=next_rel['manifest']))+b'\n')
    if medium in ('tf','ssd'):
        layers(tree,work)
    print('DEV',VERSION,'updated sources',len(changes),'manifest',next_rel['manifest'])


if __name__=='__main__':
    main(Path(sys.argv[1]).resolve(),sys.argv[2])
