"""Run on the local unit only. No listener. State is committed before services start."""
from pathlib import Path
import os,sys,secrets,hashlib,json,stat,re,subprocess,fcntl,tempfile,contextlib

def ensure(flag):
    if not flag:raise RuntimeError("factory state unavailable")

def syncdir(p):
    fd=os.open(p,os.O_DIRECTORY|os.O_RDONLY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def atomic(p,data,mode=0o600):
    ensure(p.resolve()==p and p.parent.stat().st_uid==0 and not p.parent.stat().st_mode&0o022)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.initial-')
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fchmod(f.fileno(),mode);os.fsync(f.fileno())
        os.replace(tmp,p)
        syncdir(p.parent)
    finally:
        Path(tmp).unlink(missing_ok=True)

def encode(secret):
    # No cleartext in process arguments, files, system logs or return values.
    ensure(type(secret)==str and re.fullmatch('[!-~]{8,64}',secret))
    result=subprocess.run(['/usr/bin/openssl','passwd','-6','-stdin'],input=secret.encode('ascii')+b'\n',
             stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env={'PATH':'/usr/bin:/bin','LANG':'C'},timeout=12,check=True)
    s=result.stdout.strip()
    ensure(re.fullmatch(rb'\$6\$[a-zA-Z0-9./]{1,16}\$[a-zA-Z0-9./]{86}',s))
    return s

def fingerprint(value):return hashlib.sha256(value).hexdigest()

class Unit:
    def __init__(self,root):
        self.root=root
        self.etc=root/'etc'
        self.state=self.etc/'miniai-device'
        self.shadow=self.etc/'shadow'
        self.r=root/'opt/m6-desktop/system'
        self.stamp=self.state/'initialized'
        self.pending=self.state/'claim'
        self.names=self.state/'hostname'
    @contextlib.contextmanager
    def lock(self):
        ensure(self.state.resolve()==self.state and self.state.stat().st_uid==0 and stat.S_IMODE(self.state.stat().st_mode)==0o700)
        fd=os.open(self.state/'lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX)
            yield
        finally:os.close(fd)
    def fields(self):
        p=self.shadow
        ensure(p.resolve()==p and p.is_file() and p.stat().st_uid==0 and not p.stat().st_mode&0o007)
        lines=p.read_bytes().splitlines(keepends=True)
        rows=[j for j,x in enumerate(lines) if x.startswith(b'root:')]
        ensure(len(rows)==1)
        i=rows[0]
        row=lines[i].split(b':')
        ensure(len(row)==9)
        return lines,i,row
    def change(self,previous,new):
        lines,i,row=self.fields()
        ensure(row[1]==previous)
        row[1]=new
        lines[i]=b':'.join(row)
        atomic(self.shadow,b''.join(lines))
        ensure(self.fields()[2][1]==new)
    def token(self,p,pattern,factory,mode):
        if not os.path.lexists(p):atomic(p,(factory()+'\n').encode(),mode)
        ensure(p.resolve()==p and p.stat().st_uid==0)
        text=p.read_text().strip()
        ensure(re.fullmatch(pattern,text))
        return text
    def machine(self,p):
        return self.token(p,r'[a-f0-9]{32}',lambda:secrets.token_hex(16),0o444)
    def ids(self):
        used={self.machine(self.etc/'machine-id')}
        for name in ('','s800-office','s800-workstation','workbuddy','s800-chatgpt','sogou'):
            d=self.r/'opt'/name/'runtime' if name else self.r
            mid=self.machine(d/'etc/machine-id')
            ensure(mid not in used)
            used.add(mid)
            db=d/'var/lib/dbus/machine-id'
            if db.is_symlink():ensure(os.readlink(db)=='/etc/machine-id')
            else:
                if not db.exists():atomic(db,(mid+'\n').encode(),0o444)
                ensure(db.read_text().strip()==mid and db.resolve()==db)
        return self.token(self.names,r'MINIAI-S900-[0-9A-F]{12}',lambda:'MINIAI-S900-'+secrets.token_hex(6).upper(),0o600)
    def claim_required(self):
        if not self.stamp.is_file():return True
        if not self.pending.exists():return False
        ensure(self.pending.resolve()==self.pending)
        return self.pending.read_text().strip()==fingerprint(self.fields()[2][1])
    def initialize(self):
        with self.lock():
            if self.stamp.is_file():
                self.complete_claim()
                return False
            self.ids()
            previous=self.fields()[2][1]
            if previous==b'!':
                ph=encode(secrets.token_urlsafe(32))
                atomic(self.pending,(fingerprint(ph)+'\n').encode())
                self.change(previous,ph)
            else:
                ensure(self.pending.is_file() and self.pending.read_text().strip()==fingerprint(previous))
            ensure(self.fields()[2][1].startswith(b'$6$'))
            atomic(self.stamp,b'1\n')
            return True
    def complete_claim(self):
        if self.pending.exists() and not self.claim_required():
            ensure(self.fields()[2][1] not in (b'!',b'*',b''))
            self.pending.unlink()
            syncdir(self.state)
    def claim(self,secret):
        if type(secret)!=str or not re.fullmatch('[!-~]{8,64}',secret):
            raise ValueError('请输入 8 至 64 位英文、数字或符号')
        with self.lock():
            if not self.stamp.is_file() or not self.claim_required():raise ValueError('管理密码已设置')
            previous=self.fields()[2][1]
            ensure(self.pending.read_text().strip()==fingerprint(previous))
            self.change(previous,encode(secret))
            self.complete_claim()
            ensure(not self.pending.exists())
if __name__=='__main__':
    if not __debug__ or os.getuid()!=0 or len(sys.argv)!=1 or not os.path.ismount('/opt'):raise SystemExit(64)
    Unit(Path('/')).initialize()
