from common import *
from native_map import mapping
NATIVE=b'MINIAI-N1 '
MAXN=3*1024**3
def is_native(i):return i in mapping
def header(f):
 line=f.readline(4096)
 need(line.startswith(NATIVE) and line.endswith(b'\n'),'原生包格式错误')
 obj=json.loads(line[len(NATIVE):])
 m=info(obj['meta'],obj['sig'])
 need(is_native(m['id']),'未适配的程序')
 return m,obj['sig'],line
def verify(f,expected=None):
 m,s,line=header(f)
 h=hashlib.sha256();full=hashlib.sha256(line);total=0
 while True:
  buf=f.read(1048576)
  if not buf:break
  total+=len(buf);need(total<=m['size'],'程序包长度超出清单')
  h.update(buf);full.update(buf)
 need(total==m['size'] and h.hexdigest()==m['sha256'],'应用内容损坏')
 d=full.hexdigest()
 if expected:need(d==expected,'程序包摘要不一致')
 return m,s,d

