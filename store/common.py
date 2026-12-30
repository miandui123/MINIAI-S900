from pathlib import Path
import re,hashlib,base64,json
BASE=Path(__file__).resolve().parent
KEY=bytes.fromhex((BASE/'app.pub').read_text().strip())
CATS=['AI 工具','办公','社交','影音','设计','实用工具']
LIMIT=64*1024*1024
LS='localsend-s800'
MAGIC=b'MINIAI-LS1 '
CATS.append('文件共享')
DOMAIN=b'TsingWin MINIAI LAN app v1\0'
def need(v,msg):
 if not v:raise ValueError(msg)
def canonical(v):
 return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
def sha(data):return hashlib.sha256(data).hexdigest()
def ver(t):
 need(isinstance(t,str) and re.fullmatch(r'(0|[1-9]\d{0,4})(\.(0|[1-9]\d{0,4})){2}',t),'版本无效')
 return tuple(map(int,t.split('.')))
def validid(t):
 need(isinstance(t,str) and re.fullmatch('[a-z][a-z0-9-]{2,40}',t),'应用编号无效')
 return t
def info(m,sig):
 need(isinstance(m,dict) and set(m)==set('id name version category about icon keywords sha256 size model changes desktop'.split()),'清单格式不正确')
 validid(m['id']);ver(m['version']);ver(m['desktop'])
 need(m['model']=='MINIAI-S800' and m['category'] in CATS,'设备或分类不匹配')
 need(type(m['size'])==int and 1<=m['size']<=(3*1024**3 if m['id'].startswith('s800-') else LIMIT),'文件大小不正确')
 need(re.fullmatch('[a-z0-9-]{1,48}',m['icon']) and re.fullmatch('[a-f0-9]{64}',m['sha256']),'资源标识无效')
 for key,limit in [('name',35),('about',300),('keywords',180),('changes',300)]:
  v=m[key];need(isinstance(v,str) and 0<len(v)<=limit and v.isprintable() and '%' not in v,'文字格式无效')
 msg=DOMAIN+canonical(m)
 try:
  signature=bytes.fromhex(sig)
  need(len(signature)==64 and len(KEY)==32,'签名长度不正确')
  try:
   from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
  except ImportError:
   import ctypes
   lib=ctypes.CDLL('/usr/lib/libsodium.so.26')
   fn=lib.crypto_sign_verify_detached
   fn.argtypes=(ctypes.c_char_p,ctypes.c_char_p,ctypes.c_ulonglong,ctypes.c_char_p)
   need(lib.sodium_init()>=0 and fn(signature,msg,len(msg),KEY)==0,'签名无效')
  else:Ed25519PublicKey.from_public_bytes(KEY).verify(signature,msg)
 except Exception:raise ValueError('应用签名验证失败')
 return m
def unpack(b):
 need(0<len(b)<=LIMIT,'应用包过大或为空')
 if b.startswith(MAGIC):
  p=b.find(b'\n',0,4096);need(p>0,'封包头错误')
  obj=json.loads(b[len(MAGIC):p]);m=info(obj['meta'],obj['sig'])
  body=memoryview(b)[p+1:]
  need(m['id']==LS and m['size']==len(body) and sha(body)==m['sha256'],'安装包校验失败')
  return m,obj['sig'],body
 need(len(b)<=16*1024*1024,'脚本包上限 16 MiB')
 obj=json.loads(b)
 m=info(obj['meta'],obj['sig'])
 need(m['id']!=LS and not m['id'].startswith('s800-'),'需要原生安装包')
 code=base64.b64decode(obj['body'],validate=True)
 need(len(code)==m['size'] and sha(code)==m['sha256'],'应用包内容校验失败')
 compile(code,'main.py','exec')
 return m,obj['sig'],code

