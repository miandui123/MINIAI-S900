set -eu
sandbox=$(mktemp -d)
trap 'cd /; umount -R "$sandbox" || :; rmdir "$sandbox"' EXIT
mount -t tmpfs -o size=128M tmpfs "$sandbox"
root="$sandbox/root"
mkdir "$root" "$sandbox/upper" "$sandbox/work"
# Overlayfs takes the root mode from upperdir. Preserve traversal for UID 1000
# even when the build caller uses umask 077. The outer sandbox stays private.
chmod --reference="$R" "$sandbox/upper"
mount -t overlay -o lowerdir="$R",upperdir="$sandbox/upper",workdir="$sandbox/work" overlay "$root"
install -m 0755 /usr/bin/qemu-aarch64-static "$root/arm-test"
for d in null urandom;do touch "$root/dev/$d";mount --bind /dev/$d "$root/dev/$d";done
export LANG=C.UTF-8
export EXPECTED_DESKTOP=1.1.84
if [ "${1:-}" = --development ];then export EXPECTED_DESKTOP=1.1.9001;fi
cat > "$root/runcheck.py" <<'PY'
import subprocess,sys,os,runpy,shutil
orig=subprocess.Popen
def arm(args,*a,**kw):
    exe=shutil.which(str(args[0]))
    if not exe:raise FileNotFoundError(args[0])
    return orig(['/arm-test','-0',str(args[0]),exe,*args[1:]],*a,**kw)
subprocess.Popen=arm
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name='__main__')
PY
testroot(){
 /usr/sbin/chroot "$root" /arm-test /usr/bin/python3 -IB /runcheck.py "$@"
}
testuser(){
 HOME=/home/m6 /usr/sbin/chroot --userspec=1000:1000 "$root" /arm-test /usr/bin/python3 -IB "$@"
}
testroot /opt/s800-desktop-v11/admin.py verify
testroot /opt/m6-accel/bin/publish-media.py verify
testroot /opt/m6-accel/bin/deploy.py verify
testuser /opt/s800-desktop-v11/user.py verify
testuser - <<'PY'
from pathlib import Path as P
import sys,os,json
assert os.getuid()==1000 and P.home()==P('/home/m6')
sys.path.insert(0,'/opt/miniai-store')
import native_install as ni
import engine
allapps=engine.installed()
assert set(allapps)=={'google-chrome',*('s800-'+k for k in ('wps','firefox','workbuddy','wechat','rustdesk','ai-album','tsingpaws'))}
assert os.access('/opt/miniai-preload/chrome-159.0.8154.112-1/chrome',os.X_OK)
print('Installed store inventory and application signatures OK',len(allapps))
assert json.loads(P('/opt/s800-upgrade-state.json').read_bytes())['version']==os.environ['EXPECTED_DESKTOP']
for k in ('wps','firefox','workbuddy','wechat','rustdesk','ai-album','tsingpaws'):
    i='s800-'+k
    d=ni.current(i);m=ni.meta(i)
    assert m['id']==i and (ni.payload79(d,i)/'files').is_dir()
    print('Signed app',i,m['version'])
from pathlib import Path
for p in ('/opt/sogou/engine101.py','/opt/sogou/daemon.py','/opt/miniai-store/vendor_workbuddy.py','/opt/tsingpaws-m6/services.py','/usr/local/libexec/miniai-usb.py'):
    compile(Path(p).read_bytes(),p,'exec')
print('ARM64 software checks passed')
PY
