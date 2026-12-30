"""Create a factory eMMC+NVMe pair from a verified TF test copy. Regular files only."""
from pathlib import Path as P
import hashlib
import json
import os
import shutil
import stat
import subprocess as sp
import sys
import tempfile
import uuid
from contextlib import contextmanager

ROOT = P(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build
from build import check

SECTORS = 41943040
EMMC = 6291456
STARTS = [286720, 2908160, 6053888]
LENGTHS = [2621440, 3145728, 35887104]


def call(*args, data=None):
    return sp.run(args, check=True, input=data, stdout=sp.PIPE).stdout.decode().strip()


def file_guard(p, size):
    info = p.lstat()
    check(p == p.resolve() and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
          and info.st_size == size*512 and p.name.endswith('.img.building'), 'Not an isolated disk file')
    check(not call('losetup', '-j', p), 'Image in use')


@contextmanager
def part(p, number, read=False):
    length = LENGTHS[number] if number < 2 else (p.stat().st_size//512-2048-STARTS[2])
    dev = call('losetup', '-f', '--show', *(['-r'] if read else []), '-o', str(STARTS[number]*512),
               '--sizelimit', str(length*512), p)
    try:
        yield dev
    finally:
        call('losetup', '-d', dev)


@contextmanager
def mounted(dev, read=False):
    with tempfile.TemporaryDirectory() as folder:
        call('mount', '-t', 'ext4', '-o', 'nosuid,noexec,nodev,' + ('ro,noload' if read else 'rw,noatime'), dev, folder)
        try:
            yield P(folder)
        finally:
            call('umount', folder)


def put(p, data, mode=0o755):
    check(p.resolve()==p and not p.is_symlink(), 'Invalid factory path')
    tmp = p.with_name(p.name+'.factory-new')
    with tmp.open('xb') as f:
        f.write(data)
        os.fchmod(f.fileno(), mode)
    os.replace(tmp, p)


def table(p):
    return json.loads(call('sfdisk', '--json', p))['partitiontable']


def make_tables(ssd, boot):
    tb = table(ssd)
    parts = tb['partitions']
    check(len(parts)==10 and tb['label']=='gpt' and tb['sectorsize']==512, 'Unexpected disk layout')
    for j, part_ in enumerate(parts[7:]):
        check((part_['start'],part_['size'])==(STARTS[j],LENGTHS[j]), 'Invalid partition')
    # Preserve the Rockchip boot area and the first 9 partitions. Never copy user /opt.
    with ssd.open('rb') as src, boot.open('xb') as dst:
        for i in range(STARTS[-1]//2048):
            dst.write(src.read(1024**2))
        dst.truncate(EMMC*512)
    file_guard(boot, EMMC)
    for p, entries, size in ((boot,parts,EMMC),(ssd,parts[7:],SECTORS)):
        # Remove the two old GPTs, preserving bootloader sectors on the eMMC.
        with p.open('r+b') as f:
            f.write(bytes(34*512 if p==boot else 1024**2))
            if p==ssd:
                for i in range(1,140):
                    f.write(bytes(1024**2))
                f.seek(-33*512,2)
                f.write(bytes(33*512))
        rows = ['label: gpt','first-lba: 34','unit: sectors','']
        for i, e in enumerate(entries):
            n = e['size'] if i!=len(entries)-1 else size-2048-e['start']
            ident = e["uuid"] if p==boot else str(uuid.uuid4())
            rows.append(f'start={e["start"]},size={n},type={e["type"]},uuid={ident},name="{e["name"]}"')
        call('sfdisk','--no-reread','--no-tell-kernel','--wipe','never','--wipe-partitions','never',p,
             data=('\n'.join(rows)+'\n').encode())
        call('sfdisk','--verify',p)
        new = table(p)
        check(new['firstlba']==34 and new['lastlba']==size-34, 'Wrong GPT bounds')
        check(len(new['partitions'])==len(entries), 'Wrong GPT count')
        for i, e in enumerate(entries):
            out = new['partitions'][i]
            check(out['start']==e['start'] and out['name']==e['name'] and out['type']==e['type'], 'Changed partition')
            check(out['size']==(e['size'] if i!=len(entries)-1 else size-2048-e['start']), 'Wrong GPT size')
    with part(boot,2) as dev:
        call('mkfs.ext4','-q','-F','-L','maintenance',dev)
    return randomize(ssd)


def randomize(ssd):
    result = []
    for i in range(3):
        with part(ssd,i) as dev:
            call('e2fsck','-fn',dev)
            call('e2fsck','-fp',dev)
            call('tune2fs','-U','random',dev)
            call('e2fsck','-fn',dev)
            result.append(str(uuid.UUID(call('blkid','-p','-s','UUID','-o','value',dev))))
    check(len(set(result))==3,'Duplicate volumes')
    return result


def replace_once(src, old, new):
    check(src.count(old)==1,'Expected exactly one occurrence of '+old)
    return src.replace(old,new)


def ssd_expand():
    # Keep the same partition-table safety checks as the TF grower.
    src = (ROOT/'image/tf/host/usr/libexec/miniai-grow.py').read_text()
    for a,b in [
        ('TF only. Grow partition 10 of this exact template on the current SD root.', 'Paired SSD only. Grow the verified desktop partition.'),
        ('mmcblk0p10','nvme0n1p3'),("'/dev/mmcblk0'","'/dev/nvme0n1'"),("node=='mmcblk0'", "node=='nvme0n1'"),
        ('==10)','==3)'),('if i!=9:', 'if i!=2:'),
        ("'-N','10'", "'-N','3'"),('want*512,10,','want*512,3,'),
        ("'root=/dev/mmcblk0p8'","'root=/dev/mmcblk2p8'"),
        ("'data=/dev/mmcblk0p9'","'data=/dev/mmcblk2p9'"),
        ("kind=='SD'", "kind=='NVME'"),
        ("(target/'device/type').read_text().strip()", "(P('/opt/.miniai-medium')).read_text().strip()"),
        ("read_text().strip()=='SD'", "read_text().strip()=='NVME'"),
        ('card geometry mismatch', 'SSD geometry mismatch')]:
        src=replace_once(src,a,b)
    compile(src,'grow','exec')
    return src.encode()


def boot_script():
    src = (ROOT/'boot/emmc/usr/libexec/miniai-nvme-boot').read_text()
    src=replace_once(src, '[ "$(sha256sum /sys/class/nvme/nvme0/serial | cut -d\' \' -f1)" = "$drive" ] || fail \'drive identity\'',
        '''serial=/sys/class/nvme/nvme0/serial
[ -n "$(cat "$serial")" ] || fail 'missing serial'
observed=$(sha256sum "$serial" | cut -d' ' -f1)
[ "${#observed}" = 64 ] || fail 'missing hash'
[ "$drive" = "$observed" ] || { [ "$drive" = new ] && [ -f "$ctl/factory" ]; } || fail 'drive identity' ''')
    return replace_once(src, '/usr/libexec/miniai-switch $mode', '''# Bind only after all volume, mount and writable-state checks have passed.
if [ "$drive" = new ] && [ -z "$mode" ]; then
    temp=$(mktemp "$ctl/targets.XXXXXX") || fail 'binding'
    printf 'drive=%s\\nro_id=%s\\nrw_id=%s\\nopt_id=%s\\n' "$observed" "$ro_id" "$rw_id" "$opt_id" >"$temp" || fail 'binding'
    fsync "$temp" && mv -f "$temp" "$ctl/targets" || fail 'binding'
    sync
    rm -f "$ctl/factory"
fi
/usr/libexec/miniai-switch $mode''').encode()


def install_pair(ssd, boot, ids, compiled, inputs):
    check(compiled.read_bytes()[:4]==b'\x7fELF' and compiled.read_bytes()[18:20]==b'\xb7\0', 'Expected AArch64 switch')
    bindings = json.loads((inputs/'unit.local.json').read_bytes())
    check(set(bindings)=={'LEGACY_HOST'}, 'Do not pass a physical disk binding')
    (inputs/'unit.local.json').write_text(json.dumps(dict(bindings, SSD_OPT_UUID=ids[2])))
    generated = build.overlay('ssd',inputs)
    expected = table(ssd)
    with part(boot,0) as dev, mounted(dev) as em:
        check((em/'etc/shadow').read_bytes().startswith(b'root:!:'), 'Unexpected eMMC state')
        for dest,(data,mode) in generated.items():
            if dest.startswith('emmc/host/'):
                path=em/dest[len('emmc/host/'):]
                if path.name=='miniai-nvme-boot':
                    data=boot_script()
                put(path,data,mode)
        put(em/'usr/libexec/miniai-switch',compiled.read_bytes(),0o700)
        for d in ('.mn-ro','.mn-rw','.mn-system'):
            (em/'mnt'/d).mkdir(mode=0o700)
        ctl=em/'etc/miniai-nvme'
        ctl.mkdir(mode=0o700)
        put(ctl/'enabled',b'1\n',0o600)
        put(ctl/'factory',b'1\n',0o600)
        put(ctl/'targets',('drive=new\nro_id=%s\nrw_id=%s\nopt_id=%s\n'%tuple(ids)).encode(),0o600)
        (em/'etc/rc.d/S10miniai-maint').symlink_to('../init.d/miniai-maint')
        # No SSD desktop or operator account is available in maintenance mode.
        put(em/'usr/libexec/miniai-unit',b'#!/bin/sh\nset -eu\ngrep -qw root=/dev/mmcblk2p8 /proc/cmdline\ntest -s /etc/miniai-nvme/targets\n')
        call('sh','-n',em/'usr/libexec/miniai-nvme-boot')
        for stale in ('usr/share/miniai-card.json','usr/libexec/miniai-grow.py'):
            (em/stale).unlink()
    with part(ssd,0) as dev, mounted(dev) as host, part(ssd,2) as opt, mounted(opt) as apps:
        check((apps/'.miniai-medium').read_text().strip()=='SD', 'Wrong origin')
        check((host/'etc/shadow').read_bytes().startswith(b'root:!:') and not list((host/'etc/miniai-device').iterdir()), 'Expected factory state')
        for folder in ('.miniai-old','.miniai-state'):
            (host/folder).mkdir(mode=0o700)
        put(host/'etc/miniai-nvme-id',(ids[1]+'\n').encode(),0o600)
        put(apps/'.miniai-nvme-id',(ids[2]+'\n').encode(),0o600)
        put(apps/'.miniai-medium',b'NVME\n',0o644)
        put(host/'usr/share/miniai-card.json',json.dumps(expected).encode(),0o644)
        put(host/'usr/libexec/miniai-grow.py',ssd_expand())
        for name in ('miniai-graphics-state','miniai-power-early','miniai-nvme-ok'):
            key='host/etc/init.d/'+name
            put(host/key[5:],*generated[key])
        unit, mode = generated['host/usr/libexec/miniai-unit']
        unit=replace_once(unit.decode(),'if [ "$kind" = SD ]','if [ "$kind" = NVME ]').encode()
        put(host/'usr/libexec/miniai-unit',unit,mode)
        call('sh','-n',host/'usr/libexec/miniai-unit')
        (host/'etc/rc.d/S99miniai-nvme-ok').symlink_to('../init.d/miniai-nvme-ok')
        # Keep the factory allowlist for desktop launchers. SSD user-session shortcuts
        # from the engineering sample do not belong to a fresh installation.
        check(not (host/'lib/preinit/89_miniai_nvme').exists(), 'SSD must not contain a second handover')
    with part(ssd,1) as dev, mounted(dev) as upper:
        for d in ['root','work']:
            p=upper/d
            if not p.is_dir():
                p.mkdir(mode=0o755)
            check(not p.is_symlink() and not list(p.iterdir()), 'Nonempty overlay')
    print('Factory pair prepared; no sample drive serial used', flush=True)


def verify_pair(ssd, boot, ids):
    for disk in [ssd,boot]:
        call('sfdisk','--verify',disk)
        for i in range(3):
            with part(disk,i,True) as dev:
                call('e2fsck','-fn',dev)
                if disk==ssd:
                    check(call('blkid','-p','-s','UUID','-o','value',dev)==ids[i],'Volume UUID changed')
    with part(ssd,2,True) as optdev, mounted(optdev,True) as opt:
        import r2
        preset=opt/'.miniai-r2'
        check(preset.lstat().st_uid==0 and r2.read_private(preset)==r2.read_private(ssd.parent/'inputs'/r2.NAME),'SSD R2 mismatch')
    with part(boot,0,True) as emdev, mounted(emdev,True) as em:
        check((em/'etc/shadow').read_bytes().startswith(b'root:!:') and not (em/'opt/.miniai-r2').exists(), 'Maintenance root must stay locked')
        control=em/'etc/miniai-nvme'
        check((control/'factory').is_file() and (control/'enabled').is_file(),'No initial binding flag')
        check((control/'targets').read_text().splitlines()==['drive=new','ro_id='+ids[0],'rw_id='+ids[1],'opt_id='+ids[2]],'Pair drift')
        check((em/'usr/libexec/miniai-nvme-boot').read_bytes()==boot_script(),'Handover mismatch')
        check((em/'etc/rc.d/S10miniai-maint').is_file(),'Missing maintenance hook')
    print('Verified six filesystems, paired volume IDs and eMMC handover',flush=True)


if __name__=='__main__':
    check(os.geteuid()==0 and not os.path.samefile('/proc/self/ns/mnt','/proc/1/ns/mnt'),'Use a private mount namespace')
    work=P(sys.argv[1]).resolve()
    ssd=work/'verify.img.building'
    boot=work/'emmc.img.building'
    file_guard(ssd,SECTORS)
    check(not boot.exists() and not boot.is_symlink(), 'Refuse existing boot target')
    sha=hashlib.sha256()
    with ssd.open('rb') as f:
        while data:=f.read(8*1024**2):
            sha.update(data)
    check(sha.hexdigest()==(work/'tested-tf.sha').read_text().strip(), 'Unverified TF source')
    ids=make_tables(ssd,boot)
    install_pair(ssd,boot,ids,work/'native/switch',work/'inputs')
    verify_pair(ssd,boot,ids)
