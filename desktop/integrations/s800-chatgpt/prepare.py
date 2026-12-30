#!/usr/bin/python3
"""Build a self-contained, read-only Debian 13 userspace for the signed ARM64 GUI.
Run in a new root-owned /opt staging directory in the S800 desktop namespace.
No package scripts, global shell commands, host services, or repository changes.
"""
import os,sys,shutil,stat,hashlib,re,tarfile,json,secrets
from pathlib import Path

HERE=Path(__file__).resolve().parent
BASE=Path('/opt/workbuddy/runtime')
ROOT=HERE/'runtime'
APP='chatgpt_arm64.deb'
VERSION='26.1212.42035'
DIGEST='8bc0ba9be59676b2393be3ab9261e293a1af63976dbaca3a4d00d9a930133ba1'

def check(ok,message):
    if not ok:raise RuntimeError(str(message))
def entry(path,data,mode=0o644):
    path.parent.mkdir(mode=0o755,parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(data)
    path.chmod(mode)

def clone(path):
    if path==Path('usr/share/man'):return
    src=BASE/path
    if not src.exists() and not src.is_symlink():return
    dst=ROOT/path
    st=src.lstat()
    if src.is_symlink():
        dst.symlink_to(os.readlink(src))
    elif src.is_dir():
        check(st.st_uid==0 and not st.st_mode&0o022,src)
        dst.mkdir(mode=0o755,exist_ok=True,parents=True)
        for child in sorted(src.iterdir()):
            if 'workbuddy' in child.name.lower() or child.name in ('machine-id','private'):continue
            clone(path/child.name)
    elif stat.S_ISREG(st.st_mode):
        check(st.st_uid==0 and not st.st_mode&0o022,src)
        check(not dst.exists() and not dst.is_symlink(),dst)
        shutil.copyfile(src,dst)
        dst.chmod(0o755 if st.st_mode&0o111 else 0o644)
    else:raise ValueError(src)

def skeleton():
    check((BASE/'etc/debian_version').read_text().strip().startswith('13.'),'requires the stock S800 Debian 13 runtime')
    check(not ROOT.exists(),'use an empty staging directory')
    ROOT.mkdir(mode=0o755)
    for part in ('bin','sbin','lib','usr/bin','usr/lib','usr/libexec','usr/sbin','usr/share',
                 'etc/alternatives','etc/ca-certificates.conf','etc/dbus-1','etc/debian_version',
                 'etc/fonts','etc/gai.conf','etc/glvnd','etc/gtk-3.0','etc/host.conf','etc/ld.so.cache',
                 'etc/ld.so.conf','etc/ld.so.conf.d','etc/locale.alias','etc/locale.conf','etc/localtime',
                 'etc/magic','etc/magic.mime','etc/nsswitch.conf','etc/os-release','etc/pulse',
                 'etc/ssl','etc/terminfo','etc/vulkan','etc/X11','etc/xdg','etc/bash.bashrc',
                 'etc/profile','etc/shells'):
        clone(Path(part))
    for name in ('dev','proc','sys','run','tmp','opt','home/m6','var/tmp','var/cache/fontconfig',
                 'var/lib/dbus','usr/local/bin','usr/local/share/applications','usr/share/fonts/m6'):
        (ROOT/name).mkdir(mode=0o755,parents=True,exist_ok=True)
    for path,content in {
        'etc/passwd':'root:x:0:0:root:/root:/bin/false'+'\nm6:x:1000:1000:S800:/home/m6:/bin/bash\n',
        'etc/group':'root:x:0:\nm6:x:1000:\n',
        'etc/machine-id':secrets.token_hex(16)+'\n',
        'etc/hosts':'127.0.0.1 localhost\n::1 localhost ip6-localhost\n',
        'etc/hostname':'s800\n','etc/resolv.conf':'',
        'etc/environment':'LANG=zh_CN.UTF-8\n'
    }.items():entry(ROOT/path,content.encode())
    (ROOT/'var/lib/dbus/machine-id').symlink_to('/etc/machine-id')
    (ROOT/'etc/mtab').symlink_to('/proc/self/mounts')
    for path in ('usr/bin/bash','usr/bin/git','usr/bin/ldd','usr/bin/dbus-send','usr/bin/curl',
                 'usr/lib/ld-linux-aarch64.so.1','etc/ssl/certs/ca-certificates.crt'):
        check((ROOT/path).is_file(),path)
    check(not (ROOT/'opt/WorkBuddy').exists() and not (ROOT/'usr/bin/codex').exists(),'unexpected software in base')
    print('Copied only Debian runtime files',flush=True)

def install_archive(src,sha,gui=False):
    # Work from a root-only copy verified against package metadata, never
    # extract a mutable user-owned file or execute any maintainer scripts.
    safe=HERE/('app.verified' if gui else 'dep.verified')
    check(src.is_file() and not src.is_symlink() and src.resolve()==src,src)
    check(src.stat().st_size < (540000000 if gui else 14000000),'unexpected file size')
    digest=hashlib.sha256()
    with src.open('rb') as f,safe.open('xb') as out:
        for data in iter(lambda:f.read(1024*1024),b''):
            digest.update(data)
            out.write(data)
    check(digest.hexdigest()==sha,'package checksum mismatch: '+src.name)
    with safe.open('rb') as f:
        check(f.read(8)==b'!<arch>\n',src.name)
        while True:
            hdr=f.read(60)
            check(len(hdr)==60 and hdr[58:]==bytes([96,10]),'invalid deb')
            count=int(hdr[48:58])
            name=hdr[:16].strip().rstrip(b'/')
            if name==b'data.tar.xz':break
            f.seek(count+count%2,1)
        info={}
        with tarfile.open(fileobj=f,mode='r|xz',bufsize=1024*1024) as tf:
            for m in tf:
                rel=Path(m.name)
                check(not rel.is_absolute() and '..' not in rel.parts,rel)
                if m.isdir():continue
                name=rel.as_posix()
                allow=('usr/lib/chatgpt/','usr/share/icons/','usr/share/applications/','usr/share/pixmaps/',
                       'usr/share/chatgpt/','usr/share/doc/chatgpt/','usr/share/metainfo/') if gui else (
                       'usr/lib/aarch64-linux-gnu/','usr/share/vulkan/','usr/share/doc/')
                if not name.startswith(allow):
                    if gui:print('not exported',name)
                    continue
                dest=ROOT/rel
                check(dest.parent.resolve()==dest.parent and not dest.exists() and not dest.is_symlink(),rel)
                dest.parent.mkdir(exist_ok=True,parents=True,mode=0o755)
                if m.issym():
                    target=m.linkname
                    check(not os.path.isabs(target) and (dest.parent/target).resolve().is_relative_to(ROOT),target)
                    dest.symlink_to(target)
                    info[name]={'link':target}
                else:
                    check(m.isfile(),name)
                    h=hashlib.sha256()
                    with tf.extractfile(m) as inp,dest.open('xb') as out:
                        for chunk in iter(lambda:inp.read(1024*1024),b''):
                            h.update(chunk);out.write(chunk)
                    dest.chmod(0o755 if m.mode&0o111 else 0o644)
                    check(dest.stat().st_size==m.size,dest)
                    info[name]={'size':m.size,'sha256':h.hexdigest()}
    check(info,src)
    safe.unlink()
    print('Installed',len(info),'regular files and links from',src.name,flush=True)
    return info

def main():
    check(os.geteuid()==0 and HERE.parent==Path('/opt') and re.fullmatch(r'\.s800-chatgpt\.[A-Za-z0-9]{8}',HERE.name),'wrong staging directory')
    check(HERE.stat().st_uid==0 and not HERE.stat().st_mode&0o022,'unsafe staging directory')
    check(len(sys.argv)==3 and sys.argv[1] in ('base','client'),'expected base or client and download directory')
    src=Path(sys.argv[2])
    check(src.resolve()==src and src.parent==Path('/var/tmp') and src.stat().st_uid==1000 and
          re.fullmatch(r's800-client\.[A-Za-z0-9]{8}',src.name),'wrong input')
    os.umask(0o022)
    if sys.argv[1]=='base':
        skeleton()
        hashes=json.loads((HERE/'hashes.json').read_bytes())
        check(len(hashes)==9,'incomplete runtime dependencies')
        deps={}
        for key,sha in hashes.items():
            check(Path(key).name==key and key.endswith('_arm64.deb'),key)
            deps.update(install_archive(src/'libs'/key,sha))
        entry(HERE/'dependencies.json',json.dumps(deps,sort_keys=True).encode())
    else:
        check((HERE/'dependencies.json').is_file(),'prepare runtime first')
        index=install_archive(src/APP,DIGEST,True)
        check('usr/lib/chatgpt/ChatGPT' in index and (ROOT/'usr/lib/chatgpt/ChatGPT').stat().st_mode&0o111,'missing GUI')
        entry(HERE/'release.json',json.dumps({'package':'chatgpt','arch':'arm64','version':VERSION,
                                                  'sha256':DIGEST,'files':index},sort_keys=True).encode())
        print('ChatGPT',VERSION,'ready for isolated smoke test')
if __name__=='__main__':main()
