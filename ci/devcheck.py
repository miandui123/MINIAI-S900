"""Exercise the pinned updater in private Linux directories, without a device or service."""
import ctypes.util
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import stat
import sys
import tarfile
import tempfile

def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok,message):
    if not ok:
        raise RuntimeError(message)


def check(work):
    out=work/'out'
    source=work/'original.tar.gz'
    original=json.loads((Path(__file__).resolve().parents[1]/'update/channel.json').read_bytes())['release']
    require(sha(source.read_bytes())==original['sha256'],'Invalid original archive')
    lib=ctypes.util.find_library('sodium')
    require(lib,'Install libsodium23')
    raw=(out/'DEV-channel.json').read_bytes()
    pkg=(out/'DEV-desktop.tar.gz').read_bytes()
    public=json.loads((out/'DEV-info.json').read_bytes())['public']
    channel=json.loads(raw)
    rel=channel['release']
    with tempfile.TemporaryDirectory(dir=work) as temp:
        sandbox=Path(temp).resolve()
        with tarfile.open(source,'r:gz') as tf:
            module=tf.extractfile('s800-desktop-v11/update_apply.py').read()
        loader=sandbox/'updater.py'
        loader.write_bytes(module)
        # Load the shipping code from the verified base, never the checkout's replacement.
        u=runpy.run_path(str(loader))['change'].__globals__
        require(public!=u['S8_KEY'],'Release identity not allowed')
        def verify(envelope=raw,version=original['version'],base=original['manifest']):
            return u['s8_verified'](envelope,version,base,lib=lib,install=True)
        def rejected(fn):
            try:
                fn()
            except u['ReleaseError']:
                return
            raise RuntimeError('Unexpected acceptance')
        rejected(verify)
        # This temporary in-process fixture is the sole verifier that trusts this run's key.
        u['S8_KEY']=public
        require(verify()==rel,'Test signature failed')
        tampered=json.loads(raw)
        tampered['release']['notes']=['tampered']
        rejected(lambda: verify(json.dumps(tampered).encode()))
        rejected(lambda: verify(base='0'*64))
        rejected(lambda: verify(version=rel['version'],base=rel['manifest']))
        rejected(lambda: verify(version='1.1.9999'))
        def prepare(dest,blob=pkg):
            def read(name,limit):
                data={'channel.json':raw,'bundle.tar.gz':blob}[name]
                require(len(data)<=limit,'unexpected size')
                yield data
            return u['prepare'](read,sha(raw),dest,original['manifest'],original['version'],lib)
        rejected(lambda: prepare(sandbox,pkg[:-1]+bytes([pkg[-1]^1])))
        print('PASS: shipping verifier refuses DEV, altered metadata, payload, wrong base, replay and downgrade refused')

        def tree_state(folder):
            return {str(p.relative_to(folder)):(stat.S_IMODE(p.stat().st_mode),sha(p.read_bytes()))
                    for p in folder.rglob('*') if p.is_file()}

        # No procd, compositor or user home on a build server. Keep the real parser, package
        # extraction, file backup, renameat2 exchange, status transitions and recovery routines.
        # Replace hardware calls and model the tracked-file changes in temporary directories.
        for i in range(3):
            for failure in (None,'apply','session'):
                with tempfile.TemporaryDirectory(dir=sandbox) as d:
                    root=Path(d)
                    app=root/'opt/s800-desktop-v11'
                    app.parent.mkdir()
                    stage=root/'pending'
                    stage.mkdir()
                    index=u['unbox'](source,app,original)
                    require(sha((app/'manifest.json').read_bytes())==original['manifest'],'Bad predecessor')
                    for name in u['TRACKED']:
                        path=root/name
                        path.parent.mkdir(parents=True,exist_ok=True)
                        src=app/'payload'/path.name
                        if src.is_file():
                            shutil.copy2(src,path)
                        else:
                            path.write_bytes(b'{}\n')
                    state=root/'state.json'
                    def confined(path):
                        require(path.resolve()==path and path.is_relative_to(root),'Path outside test root')
                    def tracked():
                        return {name:(sha((root/name).read_bytes()),(root/name).stat().st_mode)
                                for name in u['TRACKED']}
                    prior=tree_state(app),tracked()
                    require(prepare(stage)==rel,'Release changed')
                    candidate=tree_state(stage/'desktop')
                    for name in ('payload/shell.py','update_apply.py'):
                        data=(stage/'desktop'/name).read_text()
                        require(public in data and "S8_VERSION='"+rel['version']+"'" in data,'Inconsistent candidate')
                    def services(command,*args,**kwargs):
                        if args==('apply',):
                            for n,name in enumerate(u['TRACKED']):
                                src=app/'payload'/Path(name).name
                                if src.is_file():
                                    shutil.copy2(src,root/name)
                                else:
                                    (root/name).write_bytes(b'{"changed":true}\n')
                                if failure=='apply' and n==5:
                                    raise RuntimeError('partial installation')
                        return True
                    def session(old):
                        if failure=='session' and tree_state(app)==candidate:
                            raise RuntimeError('desktop not ready')
                        return True
                    u.update(ROOT=root,APP=app,STATUS=state,GUARD=root/'guard',under_root=confined,
                             run=services,stop_service=lambda:None,hdmi_generation=lambda:(1,1),
                             verified_session=session)
                    success=u['change'](stage,rel['version'],original['version'])
                    require(success==(failure is None),'Incorrect upgrade result')
                    record=json.loads(state.read_bytes())
                    if success:
                        require(record['state']=='installed' and record['version']==rel['version']
                                and tree_state(app)==candidate and tree_state(stage/'desktop')==prior[0]
                                and tracked()!=prior[1],'Unexpected installed state')
                    else:
                        require(record['state']=='restored' and record['version']==original['version']
                                and (tree_state(app),tracked())==prior,'Incomplete rollback')
            print('PASS round',i+1,'installation, partial-write rollback, failed-session rollback',flush=True)


if __name__=='__main__':
    check(Path(sys.argv[1]).resolve())
