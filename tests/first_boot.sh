# The source is mounted read only. All first-boot changes go to temporary overlays.
set -eu
sandbox=$(mktemp -d)
trap 'cd /; umount -R "$sandbox" || :; rmdir "$sandbox"' EXIT
mount -t tmpfs -o size=240M tmpfs "$sandbox"
cp /usr/bin/qemu-aarch64-static "$sandbox/arm-test"
for i in 1 2; do
    root="$sandbox/root$i"
    mkdir "$root" "$sandbox"/{hup,hw,oup,ow}$i
    mount -t overlay -o lowerdir="$H",upperdir="$sandbox/hup$i",workdir="$sandbox/hw$i" overlay "$root"
    mount -t overlay -o lowerdir="$H/opt",upperdir="$sandbox/oup$i",workdir="$sandbox/ow$i" overlay "$root/opt"
    touch "$root/arm-test"
    mount --bind "$sandbox/arm-test" "$root/arm-test"
    for d in null urandom;do touch "$root/dev/$d"; mount --bind "/dev/$d" "$root/dev/$d";done
    arm=/opt/m6-desktop/system
    export PYTHONHOME="$arm/usr" LANG=C
    /usr/sbin/chroot "$root" /arm-test "$arm/lib/ld-musl-aarch64.so.1" --library-path "$arm/lib:$arm/usr/lib" "$arm/usr/bin/python3" -B -P -s -S - <<'PY'
import os,subprocess as sp,sys,runpy,json,hashlib,secrets
from pathlib import Path as P
orig=sp.Popen
def arm(args,*a,**kw):
    assert args[0]=='/usr/bin/openssl'
    return orig(['/arm-test',*args],*a,**kw)
sp.Popen=arm
u=runpy.run_path('/usr/libexec/miniai-identity.py')['Unit'](P('/'))
preset=u.preset_value()
assert u.fields()[2][1]==b"!" and u.initialize() and not u.claim_required()
assert u.fields()[2][1]==preset and not u.preset.exists() and not (u.state/'claim').exists()
r=P('/opt/m6-desktop/system')
def ids():
    dirs=[P('/'),r]+[r/'opt'/n/'runtime' for n in ['s800-office','s800-workstation','workbuddy','s800-chatgpt','sogou']]
    return [(p/'etc/machine-id').read_text().strip() for p in dirs]+[u.names.read_text().strip()]
orig_ids=ids()
assert len(set(orig_ids))==8
assert not u.initialize() and ids()==orig_ids and not u.claim_required()
life=runpy.run_path('/usr/libexec/s800-life.py')
cmd=life['dispatch']
life['publish'](life['current']())
assert json.loads(life['PROFILE'].read_bytes())['router_setup'] is False
try:cmd(dict(op='router_setup',secret=secrets.token_urlsafe(16)))
except ValueError:pass
else:raise AssertionError('R2 must refuse the legacy password claim')
assert u.fields()[2][1]==preset
cmd(dict(op='setup',name='MINIAI',new=''))
assert not life['current']()['first'] and ids()==orig_ids
new=sp.run(['/usr/bin/openssl','passwd','-6','-stdin'],input=secrets.token_urlsafe(16).encode()+b'\n',
           stdout=sp.PIPE,check=True).stdout.strip()
assert new.startswith(b'$6$') and new!=preset
u.change(preset,new)
assert not u.initialize() and u.fields()[2][1]==new and not u.claim_required()
assert ids()==orig_ids
assert "option enable '0'" in P('/etc/config/dropbear').read_text()
print('R2: preset verified, no router prompt, local setup OK, changed password preserved, SSH disabled')
PY
    unset PYTHONHOME
done
python3 -B - "$sandbox" <<'PY'
from pathlib import Path as P
import sys
def unit(p):
    r=p/'opt/m6-desktop/system'
    dirs=[p,r]+[r/'opt'/n/'runtime' for n in ['s800-office','s800-workstation','workbuddy','s800-chatgpt','sogou']]
    return {(k/'etc/machine-id').read_bytes() for k in dirs}|{(p/'etc/miniai-device/hostname').read_bytes()}
base=P(sys.argv[1])
assert len(unit(base/'root1')|unit(base/'root2'))==16
print("Independent identities verified on two temporary units")
PY
root="$sandbox/root1"
python3 -B - "$root" "$I" <<'PY'
import subprocess as sp,os,runpy,json,sys
from pathlib import Path as P
host=P(sys.argv[1]);img=P(sys.argv[2])
m=runpy.run_path(str(host/'usr/libexec/miniai-grow.py'))
cfg=json.loads((host/'usr/share/miniai-card.json').read_bytes())
def run(argv,**kw):
    return sp.run(['chroot',str(host),'/arm-test',*argv],stdout=sp.PIPE,stderr=sp.PIPE,check=True,timeout=60,**kw).stdout
profile=(host/'opt/.miniai-medium').read_text().strip()
assert profile in ('NVME','SD')
index=2 if profile=='NVME' else 9
assert len(cfg['partitions'])==index+1
for n in ([1000215216,1953525168] if profile=='NVME' else [245452800,500000000]):
    fake=host/'simulated-card'
    with fake.open('wb') as out,img.open('rb') as src:
        out.truncate(n*512)
        out.write(src.read(34*512));src.seek(-33*512,2)
        out.seek(img.stat().st_size-33*512);out.write(src.read())
    assert m['extend'](run,'/simulated-card',cfg,n)
    assert not m['extend'](run,'/simulated-card',cfg,n)
    assert m['table'](run,'/simulated-card')['partitions'][index]['size']==m['capacity'](n)
    print('ARM64 sfdisk expanded an isolated copy of this GPT',n,'sectors. Repeat preserved partition table.')
try:m['capacity'](120000000)
except RuntimeError:pass
else:raise AssertionError('undersize check')
PY
