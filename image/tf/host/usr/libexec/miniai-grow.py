"""TF only. Grow partition 10 of this exact template on the current SD root."""
import ctypes,fcntl,json,os,stat,struct,subprocess as sp
from pathlib import Path as P
BASE=41943040
START=6053888
DISK=P('/dev/mmcblk0')
PART=P('/dev/mmcblk0p10')
SYS=P('/sys/class/block')
STATE=P('/etc/miniai-device')
def need(x):
    if not x:raise RuntimeError('card geometry mismatch')
def capacity(n):
    # A nominal 128 GB card may expose fewer than 128 billion bytes.
    need(225000000<=n<=4294967296)
    return (n//2048-1)*2048-START
def command(argv,**kw):
    return sp.run(argv,stdin=sp.DEVNULL if 'input' not in kw else None,stdout=sp.PIPE,check=True,timeout=120,**kw).stdout
def table(run,path):
    return json.loads(run(['/usr/sbin/sfdisk','--json',str(path)]))['partitiontable']
def plan(tb,expected,size):
    need(tb['label']=='gpt' and tb['unit']=='sectors' and tb['sectorsize']==512 and tb['firstlba']==34)
    need(tb['id'].upper()==expected['id'].upper() and len(tb['partitions'])==len(expected['partitions'])==10)
    n=capacity(size)
    for i,(a,b) in enumerate(zip(tb['partitions'],expected['partitions'])):
        for key in ('start','name','type','uuid'):
            need(str(a[key]).upper()==str(b[key]).upper())
        need(not a.get('attrs'))
        if i!=9:need(a['size']==b['size'])
    opt=tb['partitions'][-1]
    need(opt['start']==START and opt['name']=='opt' and opt['size'] in (BASE-2048-START,n))
    need(tb['lastlba'] in (BASE-34,size-34))
    return 0 if opt['size']==n and tb['lastlba']==size-34 else n
def extend(run,path,expected,size):
    want=plan(table(run,path),expected,size)
    if not want:return False
    run(['/usr/sbin/sfdisk','--no-reread','--no-tell-kernel','--wipe','never','--wipe-partitions','never','-N','10',str(path)],input=('size='+str(want)+'\n').encode())
    need(plan(table(run,path),expected,size)==0)
    run(['/usr/sbin/sfdisk','--verify',str(path)])
    return True
def geometry_check(cmdline,kind,logical,node,mounted):
    args=cmdline.split()
    need([x for x in args if x.startswith('root=')]==['root=/dev/mmcblk0p8'])
    need(all(x=='data=/dev/mmcblk0p9' for x in args if x.startswith('data=')))
    need(kind=='SD' and logical==512 and node=='mmcblk0' and mounted)
def current():
    for p in (PART,DISK):
        need(p.resolve()==p and stat.S_ISBLK(p.stat().st_mode))
        dev=p.stat().st_rdev
        need((SYS/p.name/'dev').read_text().strip()==f'{os.major(dev)}:{os.minor(dev)}')
    target=SYS/DISK.name
    geometry_check(P('/proc/cmdline').read_text(),(target/'device/type').read_text().strip(),
        int((target/'queue/logical_block_size').read_text()),(SYS/PART.name).resolve().parent.name,
        os.path.ismount('/opt') and os.stat('/opt').st_dev==PART.stat().st_rdev)
    need(int((SYS/PART.name/'start').read_text())==START)
    need((P('/opt/.miniai-medium')).read_text().strip()=='SD')
    return int((target/'size').read_text())
def main():
    need(os.getuid()==0 and __debug__)
    n=current()
    want=capacity(n)
    expected=json.loads(P('/usr/share/miniai-card.json').read_text())
    extend(command,DISK,expected,n)
    need(current()==n)
    def observed():return int((SYS/PART.name/'size').read_text())
    if observed()!=want:
        need(observed()==BASE-2048-START)
        # BLKPG_RESIZE_PARTITION updates only the mounted final partition.
        # A kernel declining the request will see the new geometry on next boot.
        arg=ctypes.create_string_buffer(struct.pack('=qqi64s64s4x',START*512,want*512,10,b'',b''),152)
        with DISK.open('rb') as f:
            fcntl.ioctl(f,0x1269,struct.pack('@iiiP',3,0,152,ctypes.addressof(arg)))
        need(observed()==want)
    st=os.statvfs('/opt')
    if st.f_blocks*st.f_frsize<0.98*want*512:
        command(['/usr/sbin/resize2fs',str(PART)])
        st=os.statvfs('/opt')
    need(st.f_blocks*st.f_frsize>=0.98*want*512)
    with (STATE/'expanded').open('xb') as f:
        f.write(b'1\n');f.flush();os.fsync(f.fileno())
if __name__=='__main__':main()
