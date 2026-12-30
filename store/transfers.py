"""Resumable S800 transfers. Only live, signature-checked catalog entries may run."""
import contextlib,fcntl,http.client,json,os,re,shutil,ssl,threading,time
import engine as e
import subprocess,sys

class ResetRange(Exception):pass
class Offline(Exception):pass
class Paused(Exception):pass

def part(app,digest):
 e.validid(app)
 e.need(re.fullmatch('[a-f0-9]{64}',digest),'下载编号无效')
 folder=e.DATA/app
 e.need(folder.resolve()==folder,'下载目录异常')
 p=folder/(digest+'.part')
 e.need(not p.is_symlink() and (not p.exists() or p.is_file()),'临时文件异常')
 return p

def size(p):
 try:return p.stat().st_size
 except FileNotFoundError:return 0

def progress_bytes(p):
 if p.parent.name=='google-chrome':
  return max([size(f) for f in p.parent.glob('*.deb.part')]+[0])
 return size(p)

def amount(n):
 if n>=1<<30:return '%.2f GB'%(n/(1<<30))
 if n>=1<<20:return '%.1f MB'%(n/(1<<20))
 if n>=1024:return '%.1f KB'%(n/1024)
 return str(int(n))+' B'

def failure(err):
 if isinstance(err,ssl.SSLError):return '无法验证商店连接，请检查系统时间和证书'
 if isinstance(err,Offline):return '连接商店失败，请检查网络后重试'
 if isinstance(err,OSError) and err.errno==28:return '空间不足，请清理存储后重试'
 return str(err).strip()[:140] or '操作未完成，请重试'

class Book:
 def __init__(self):
  self.path=e.DATA/'downloads-v1.json'
  self.jobs={};self.history=[]
  e.recover()
  self.load()
  self.reconcile()
 def load(self):
  if not self.path.is_file():return
  try:
   data=json.loads(self.path.read_bytes())
   for j in data['jobs']:
    i=j['id'];p=part(i,j['digest']);e.ver(j['version'])
    if not isinstance(j['name'],str) or type(j['total'])!=int or not 0<=j['total']<=3*1024**3+4096:continue
    state='失败' if j.get('state')=='失败' else '已暂停'
    self.jobs[i]=dict(j,state=state,n=progress_bytes(p),error=str(j.get('error','')) if state=='失败' else '')
   self.history=[v for v in data['history'] if isinstance(v,str)][:40]
  except (OSError,ValueError,KeyError,TypeError):pass
 def reconcile(self):
  event=e.DATA/'recovered.json'
  changed=False
  if event.is_file():
   row=json.loads(event.read_bytes());i=e.validid(row['id'])
   label=self.jobs.get(i,{}).get('name',i)
   line=time.strftime('%m-%d  %H:%M',time.localtime(row['time']))+'   '+label+(' · 已恢复完成的操作' if row['committed'] else ' · 已撤销中断的操作')
   if line not in self.history:self.history.insert(0,line)
   changed=True
  for i,j in list(self.jobs.items()):
   receipt=e.DATA/i/'.committed'
   if receipt.is_file() and receipt.read_text()==j['digest'] and not part(i,j['digest']).exists():
    del self.jobs[i];changed=True
  if changed:
   self.save();event.unlink(missing_ok=True)
 def save(self):
  e.atomic(self.path,e.canonical(dict(jobs=list(self.jobs.values()),history=self.history[:40])))
 def record(self,msg):
  self.history.insert(0,time.strftime('%m-%d  %H:%M   ')+msg)
  self.history=self.history[:40];self.save()
 def add(self,entry,state='等待中'):
  m,d=entry;i=m['id'];p=part(i,d)
  (p.parent/'.committed').unlink(missing_ok=True)
  self.jobs[i]=dict(id=i,digest=d,version=m['version'],name=m['name'],state=state,n=progress_bytes(p),total=0,error='')
 def restore(self,rows):
  for i,entry in rows.items():
   if i not in self.jobs and size(part(i,entry[1])):self.add(entry,'已暂停')
 def drop(self,i):
  j=self.jobs[i];p=part(i,j['digest']);p.unlink(missing_ok=True)
  if i=='google-chrome':
   for f in p.parent.glob('*.deb.part'):f.unlink(missing_ok=True)
  del self.jobs[i];self.save()

# Keep the store's writes small enough for a TF card to drain alongside
# document saves. Only sync this download, never the whole filesystem.
WRITE_INTERVAL = 4 * 1024**2

class Transfer:
 def __init__(self,entry):
  self.m,self.digest=entry
  self.app=self.m['id'];self.p=part(self.app,self.digest)
  self.n=size(self.p);self.total=0;self.speed=0;self.phase='连接中'
  self.stop=threading.Event();self.gate=threading.Lock()
 def pause(self):
  with self.gate:
   if self.phase in ('校验中','安装中','已完成'):return False
   self.stop.set()
   # Only the reader may touch the TLS socket. Finish the current bounded read.
   return True
 def check(self):
  if self.stop.is_set():raise Paused()
 def wire(self,fn):
  self.check()
  try:return fn()
  except ssl.SSLCertVerificationError:raise
  except (OSError,http.client.HTTPException) as exc:
   self.check();raise Offline() from exc
 def valid(self):
  if e.ni.is_native(self.app):
   with self.p.open('rb') as fp:e.need(e.ni.verify(fp,self.digest)[0]==self.m,'安装清单不匹配')
   return self.p
  b=e.read(self.p)
  e.need(e.sha(b)==self.digest and e.unpack(b)[0]==self.m,'安装包校验失败，请重新下载')
  return b
 def receive(self):
  self.phase='连接中';self.speed=0;self.n=n=size(self.p)
  native=e.ni.is_native(self.app)
  limit=self.m['size']+4096 if native else (e.LIMIT if self.app==e.LS else 16*1024**2)
  if n and n<=limit and n>=self.m['size']:
   # The signed size is the payload length; a partial can exceed it by the header length.
   if native or self.app==e.LS:
    with self.p.open('rb') as f:line=f.readline(4096)
    complete=line.endswith(b'\n') and n==len(line)+self.m['size']
   else:complete=e.sha(e.read(self.p))==self.digest
   if complete:self.total=n;return
  if n>limit:self.p.unlink();self.n=n=0
  with contextlib.ExitStack() as stack:
   r=self.wire(lambda:stack.enter_context(e.store_route.get('/package/'+self.digest,n,8)))
   if r.status in (408,429,500,502,503,504):raise Offline()
   if n and r.status in (200,416):raise ResetRange()
   e.need(r.status==(206 if n else 200),'商店暂时无法提供此版本，请刷新应用列表')
   total=n+int(r.getheader('Content-Length','0'))
   e.need(n<total<=limit and total>self.m['size'],'下载长度异常')
   if n:e.need(r.getheader('Content-Range')==f'bytes {n}-{total-1}/{total}','服务器返回的断点不匹配')
   e.need(shutil.disk_usage(self.p.parent).free>total-n+(512 if native else 32)*1024**2,'存储空间不足')
   self.total=total;self.phase='下载中';start=time.monotonic();base=n
   with self.p.open('ab') as out:
    synced = n
    while self.n<total:
     buf=self.wire(lambda:r.read1(min(64*1024,total-self.n)))
     if not buf:raise Offline()
     out.write(buf);self.n+=len(buf)
     if self.n - synced >= WRITE_INTERVAL and self.n < total:
      out.flush()
      os.fdatasync(out.fileno())
      synced = self.n
     now=time.monotonic()
     if now-start>=.35:
      self.speed=(self.n-base)/(now-start);base=self.n;start=now
    out.flush();os.fsync(out.fileno())
 def prepare_chrome(self,package):
  m,_,code=e.unpack(package)
  e.need(m==self.m and m['id']=='google-chrome','安装器清单不匹配')
  e.compatible(m)
  self.phase='连接中';self.n=progress_bytes(self.p);self.total=0;self.speed=0
  start=time.monotonic();base=self.n
  with subprocess.Popen([sys.executable,'-IBu','-','--prepare'],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
   try:
    child.stdin.write(code);child.stdin.close()
    for line in child.stdout:
     if line.startswith(b'ERROR '):raise ValueError(line[6:].decode('utf8','replace').strip())
     self.n,self.total=map(int,line.split())
     with self.gate:
      self.check()
      self.phase='安装中' if self.n==self.total else '下载中'
     now=time.monotonic()
     if now-start>.4:
      self.speed=max(0,(self.n-base)/(now-start));base=self.n;start=now
    e.need(child.wait()==0,'Google Chrome 安装失败，请重试')
   finally:
    if child.poll() is None:child.terminate()
 def run(self):
  e.compatible(self.m)
  self.p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
  with (self.p.parent/'download.lock').open('a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
   (self.p.parent/'.committed').unlink(missing_ok=True)
   failures=0;restart=False;last=size(self.p);since=time.monotonic()
   while True:
    try:self.receive();break
    except ResetRange:
     self.check()
     if restart:raise ValueError('服务器断点异常，请刷新商店')
     restart=True;self.p.unlink(missing_ok=True);self.n=last=0
     self.phase='断点已失效，正在重新下载';self.speed=0
    except Offline:
     self.check()
     received=size(self.p)
     if received>last:
      failures=0;last=received;since=time.monotonic()
     failures+=1
     if time.monotonic()-since>=240 and failures>1:raise
     self.phase='正在重连 %d'%failures;self.speed=0
     self.stop.wait(min(12,2**min(4,failures-1)));self.check()
   with self.gate:
    self.check();self.phase='校验中'
   try:package=self.valid()
   except (ValueError,KeyError,TypeError,SyntaxError):
    self.p.unlink(missing_ok=True);self.n=0;raise
   if self.app=='google-chrome':self.prepare_chrome(package)
   self.phase='安装中'
   e.change(self.app,package)
   self.phase='已完成'
   with contextlib.suppress(OSError):self.p.unlink(missing_ok=True)
