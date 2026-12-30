"""Authenticated GitHub downloads and an ephemeral local permit. No permanent local keys."""
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.error
from urllib.parse import urlsplit
import zipfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
sys.path.insert(0,str(Path(__file__).resolve().parent))
import permit
import prepare

INDEX=json.loads(Path(__file__).with_name('local-84.json').read_bytes())
CACHE_ID='1.1.84-r1'
API=prepare.API


def credential():
    for name in ('GH_TOKEN','GITHUB_TOKEN'):
        if os.environ.get(name):
            return os.environ.pop(name)
    options=[shutil.which('gh'),shutil.which('gh.exe'),'/mnt/c/Program Files/GitHub CLI/gh.exe']
    for exe in options:
        if not exe or not Path(exe).is_file():
            continue
        # WSL interop cannot start some Windows executables from an ext4 cwd.
        wd='/mnt/c' if exe.lower().endswith('.exe') and Path('/mnt/c').is_dir() else None
        p=subprocess.run([exe,'auth','token','--hostname','github.com'],capture_output=True,cwd=wd)
        if p.returncode==0 and p.stdout.strip():
            return p.stdout.decode().strip()
        # Older distribution packages lack the auth token command.
        p=subprocess.run([exe,'config','get','oauth_token','--host','github.com'],capture_output=True,cwd=wd)
        if p.returncode==0 and p.stdout.strip():
            return p.stdout.decode().strip()
    raise RuntimeError('请先用 gh auth login 登录可运行本仓库 Actions 的 GitHub 账号。')


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed=urlsplit(newurl)
        if parsed.scheme!='https' or not (parsed.hostname or '').endswith(('.githubusercontent.com','.blob.core.windows.net','.actions.githubusercontent.com')):
            raise RuntimeError('Unexpected download location')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def request(token,path,*,binary=False,data=None,cap=2**24,sink=None):
    body=None if data is None else json.dumps(data).encode('utf8')
    if path != '' and not path.startswith('/'):
        raise ValueError('Expected repository API path')
    reason='network unavailable'
    for delay in ([0] if body is not None else [0,2,4,8,15,30]):
        time.sleep(delay)
        req=urllib.request.Request(API+path,data=body)
        req.add_unredirected_header('Authorization','Bearer '+token)
        req.add_header('Accept','application/octet-stream' if path.startswith('/releases/assets/') else 'application/vnd.github+json')
        if body:
            req.add_header('Content-Type','application/json')
        try:
            with urllib.request.build_opener(Redirect()).open(req,timeout=180) as res:
                if sink is not None:
                    sink.seek(0)
                    sink.truncate()
                    h=hashlib.sha256()
                    while block:=res.read(512*1024):
                        if sink.tell()+len(block)>cap:
                            raise ValueError('Oversize release attachment')
                        sink.write(block)
                        h.update(block)
                    if sink.tell()==cap:
                        return h.hexdigest()
                    reason='truncated download'
                    continue
                raw=res.read(cap+1)
            if len(raw)>cap:
                raise ValueError('Response too large')
            return raw if binary else (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            reason='HTTP '+str(e.code)
            if e.code in (401,403,404,415,422) and e.url.startswith(API):
                break
        except (OSError,urllib.error.URLError,EOFError,http.client.IncompleteRead):
            pass
    raise RuntimeError('GitHub '+reason+' '+path.split('?')[0]+'，请检查仓库权限与网络。')


def issue(token,label,recipient):
    permit.oaep(label)
    if len(recipient)>768:
        raise ValueError('Invalid recipient')
    public=serialization.load_der_public_key(base64.b64decode(recipient,validate=True))
    if not isinstance(public,rsa.RSAPublicKey) or public.key_size!=3072 or public.public_numbers().e!=65537:
        raise ValueError('Unexpected recipient')
    if not request(token,'/actions/workflows/local.yml').get('state')=='active':
        raise RuntimeError('GitHub 本机构建工作流未启用')
    endpoint='/actions/workflows/local.yml'
    request(token,endpoint+'/dispatches',data={'ref':'main','inputs':{'request':label,'recipient':recipient}})
    job=None
    for _ in range(100):
        time.sleep(5)
        if job is None:
            runs=request(token,endpoint+'/runs?event=workflow_dispatch&per_page=50')['workflow_runs']
            job=next((a['id'] for a in runs if a['display_title']=='local-'+label),None)
            if job is None:
                continue
            print('授权任务 https://github.com/'+prepare.REPO+'/actions/runs/'+str(job),flush=True)
        path='/actions/runs/'+str(job)
        run=request(token,path)
        if run['status']!='completed':
            continue
        if run['conclusion']=='skipped' and run['repository'].get('private') is False:
            raise RuntimeError('公开仓库不签发构建许可。请使用 docs/BUILD.md 中的离线维护材料。')
        if run['conclusion']!='success':
            raise RuntimeError('GitHub 构建授权未通过')
        items=request(token,path+'/artifacts')['artifacts']
        item=next(a for a in items if a['name']=='sealed-permit' and not a['expired'])
        raw=request(token,'/actions/artifacts/%d/zip'%item['id'],binary=True,cap=65536)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if archive.getinfo('permit.bin').file_size!=384:
                raise ValueError('Unexpected authorization size')
            return archive.read('permit.bin')
    raise TimeoutError('构建授权等待超时')


def authorize(token,exchange=None):
    secret=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    recipient=base64.b64encode(secret.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    label=secrets.token_hex(16)
    if exchange is None:
        sealed=issue(token,label,recipient)
    else:
        # The GitHub client returns only a permit encrypted for this process.
        exchange.mkdir(mode=0o700)
        req=exchange/'request.json'
        reply=exchange/'permit.bin'
        with req.open('x') as f:
            json.dump(dict(label=label,recipient=recipient),f)
        print('等待外部 GitHub 授权',label,flush=True)
        for _ in range(900):
            if reply.is_file() and not reply.is_symlink() and reply.stat().st_size==384:
                sealed=reply.read_bytes()
                break
            time.sleep(1)
        else:
            raise TimeoutError('等待构建许可超时')
    return secret.decrypt(sealed,permit.oaep(label))


def issue_file(src,dst):
    if dst.exists() or src.stat().st_size>2048:
        raise ValueError('Expected a new output file and a public request')
    payload=json.loads(src.read_bytes())
    sealed=issue(credential(),**payload)
    with dst.open('xb') as f:
        f.write(sealed)


def cached(entry,folder):
    p=folder/entry['name']
    return (p.is_file() and not p.is_symlink() and p.stat().st_size==entry['size']
            and hashlib.sha256(p.read_bytes()).hexdigest()==entry['sha256'])


def populate(token,folder,entries):
    folder.mkdir(parents=True,mode=0o700,exist_ok=True)
    pending=[e for e in entries if not cached(e,folder)]
    if not pending:
        print('依赖缓存校验通过',flush=True)
        return
    if token is None:
        raise RuntimeError('外部授权模式需要完整的加密缓存，缺失或损坏 '+str(len(pending))+' 个文件')
    release=request(token,'/releases/tags/'+INDEX['tag'])
    assets={}
    for page in range(1,8):
        rows=request(token,'/releases/%d/assets?per_page=100&page=%d'%(release['id'],page))
        for a in rows:
            if a['state']=='uploaded':
                assets[a['name']]=a['id']
        if len(rows)<100:
            break
    missing=set(e['name'] for e in pending)-assets.keys()
    if missing:
        raise RuntimeError('GitHub 依赖分片未齐全，缺少 '+str(len(missing))+' 个')
    def download(e):
        if cached(e,folder):
            return e['size']
        name=e['name']
        path=folder/name
        temp=path.with_suffix('.'+secrets.token_hex(8)+'.partial')
        try:
            with temp.open('xb') as f:
                digest=request(token,'/releases/assets/'+str(assets[name]),cap=e['size'],sink=f)
            if digest!=e['sha256']:
                raise ValueError('Invalid download: '+name)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        return e['size']
    total=sum(e['size'] for e in pending)
    completed=0
    started=time.monotonic()
    workers=max(1,min(24,int(os.environ.get('MINIAI_JOBS','18'))))
    print('从 GitHub 下载 %d 个文件，共 %.1f MiB'%(len(pending),total/2**20),flush=True)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for count, task in enumerate(as_completed([pool.submit(download,e) for e in pending]),1):
            completed+=task.result()
            if count%4==0 or count==len(pending):
                elapsed=max(0.001,time.monotonic()-started)
                print('已校验 %d/%d · %.1f%% · %.1f MiB/s'%(count,len(pending),
                      100*completed/total,completed/elapsed/2**20),flush=True)


def restore_tf_inputs(source,work,development=False):
    """Use the documented maintainer inputs, independently of GitHub or sealed caches."""
    source=source.resolve(strict=True)
    work=work.resolve()
    if source.is_relative_to(prepare.ROOT) or work.is_relative_to(prepare.ROOT) or work.exists():
        raise ValueError('Use external inputs and a fresh work directory')
    release=prepare.build.release()
    archive=source/release['filename']
    selector=source/'unit.local.json'
    base=source/'base.img'
    for p in (archive,selector,base):
        if p.is_symlink() or not p.is_file():
            raise ValueError('Invalid offline input: '+p.name)
    if archive.stat().st_size!=release['size'] or selector.stat().st_size>4096 or base.stat().st_size!=INDEX['bytes']:
        raise ValueError('Unexpected offline input size')
    values=json.loads(selector.read_bytes())
    work.mkdir(mode=0o700)
    inputs=work/'inputs'
    prepare.build.provision(archive,inputs)
    (inputs/'unit.local.json').write_text(json.dumps({'LEGACY_HOST':values['LEGACY_HOST']}))
    prepare.r2.provision(inputs)
    if development:
        shutil.copyfile(archive,work/'original.tar.gz')
    else:
        prepare.build.overlay('tf',inputs)
    output=work/'out'
    output.mkdir()
    if not development:
        blob=prepare.build.signed_archive(inputs)
        if blob!=archive.read_bytes():
            raise ValueError('Archive drift')
        (output/release['filename']).write_bytes(blob)
    print('R2: signed input checked; copying 20 GiB seed',flush=True)
    subprocess.run([sys.executable,'-IB',str(prepare.ROOT/'image/copy_base.py'),
                    str(base),str(work/'verify.img.building')],check=True)


def main(target,work,cache,development=False):
    exchange=os.environ.get('MINIAI_PERMIT_DIR')
    offline=os.environ.get('MINIAI_OFFLINE_TF')
    if offline:
        if target not in ('tf','ssd') or exchange:
            raise ValueError('Offline inputs require TF or SSD and cannot be combined with online authorization')
        return restore_tf_inputs(Path(offline),work,development)
    token=None if exchange else credential()
    if token and request(token,'').get('private') is False:
        raise RuntimeError('公开仓库不签发构建许可。请按 docs/R2.md 配置离线整盘构建。')
    entries=[INDEX['package']]
    if target!='desktop':
        entries+=[INDEX['selector']]+INDEX['parts']
    cache=cache.resolve()/CACHE_ID
    if cache.is_relative_to(prepare.ROOT) or cache==work or cache.is_relative_to(work):
        raise ValueError('缓存须放在仓库和输出目录以外')
    populate(token,cache,entries)
    key=authorize(token,Path(exchange) if exchange else None)
    prepare.INDEX=INDEX
    def fetch(entry):
        return prepare.decrypt(entry,(cache/entry['name']).read_bytes(),key)
    prepare.reconstruct(target,work,fetch,development=development)


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:2]==['--issue-permit'] and len(sys.argv)==4:
        issue_file(Path(sys.argv[2]),Path(sys.argv[3]))
    else:
        main(sys.argv[1],Path(sys.argv[2]).resolve(),Path(sys.argv[3]),sys.argv[4:]==['--development'])
