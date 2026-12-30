#!/usr/bin/python3
"""Install or verify the M6-only media helpers without restarting the compositor."""
from pathlib import Path
from hashlib import sha256
import stat,sys,os,fcntl
a=Path('/opt/m6-accel')
assert os.getuid()==0
def data(path):
 for d in path.parents:
  if d==a.parent:break
  assert d.resolve()==d and d.stat().st_uid==0 and not d.stat().st_mode&0o022
 assert not path.is_symlink()
 if not path.exists():return None
 st=path.stat()
 assert st.st_uid==0 and stat.S_ISREG(st.st_mode) and not st.st_mode&0o022
 return path.read_bytes()
def digest(p):
 v=data(p)
 return sha256(v).hexdigest() if v is not None else None
def put(p,val,mode=0o755):
 f=p.with_name(p.name+'.next.'+str(os.getpid()))
 with f.open('xb') as w:
  w.write(val);w.flush();os.fsync(w)
 f.chmod(mode)
 f.replace(p)
def commit(dry):
 rows=[
 ('mpv-tag.so','media/mpv-tag.so',None,'05d7c59c5370d3fa705d6c9f4b5f5bbc25f669019c1faa6824a558aa44b670d8'),
 ('mpv-sdr.so','media/mpv-sdr.so',None,'14e2e601c2fd9bd687fee492436bab76914c2fb21973c1c25e5757b220498241'),
 ('libm6-display.so','session/lib/libm6-display.so','776e568f53f7f0b69f87f0b2b8782fe5f3ae89df4b01709cc8cd766d6e0fe016','7ec506a481409711198f23ec71c662c32064db76f9c69f2907b0e825e03a8124'),
 ('keys/m6.lua','media/m6.lua','d37bf4acf6faa014487f9f7cfc07950990b8cd7bf9c8b7f475c68c13bd608e21','a93b02fa80de2afb030fd78699ca45afff9513da00ffe2b51090e88425615bfb'),
 ('m6-player-release','bin/m6-player','09171b4a8800f9662bc9d9f61114790cf4b8e90fa6d870d1f85b52486ae24a9c','d2cc843765b053978979b3a3d44b5869a4275bb2ed2437684685851c3b61e0fb'),
 ('keys/input.conf','media/input.conf','2254208b96b406a6403ffdd6786a62b7d2b61e5ad79da1496dc330f1dd3d8b21','d6cbfb977b6cec36d817189c4d4371c6a0bf62705fc107313adaf4c492db4fef')]
 todo=[]
 for src,rel,old,new in rows:
  path=a/rel
  prev=digest(path)
  assert prev in (old,new),rel
  back=a/'before'/(path.name+('.pre-timing' if path.name.endswith('.so') else '.pre-keys'))
  if old:assert digest(back) in (None,old)
  if prev==new:
   if old:assert digest(back)==old
   print('checked',rel)
   continue
  assert digest(a/'test'/src)==new,src
  if rel=='bin/m6-player':compile(data(a/'test'/src),src,'exec')
  todo.append((path,back,a/'test'/src,prev,new))
  print('pending',rel)
 print('remaining',len(todo))
 if dry:
  if sys.argv[1]=='verify':assert not todo
  return
 for path,back,src,prev,new in todo:
  if prev and digest(back) is None:
   assert digest(path)==prev
   put(back,data(path),stat.S_IMODE(path.stat().st_mode))
   assert digest(back)==prev
 os.sync()
 for path,back,src,prev,new in todo:
  assert digest(src)==new and digest(path)==prev
  put(path,data(src),0o644 if path.suffix in ('.lua','.conf') else 0o755)
  assert digest(path)==new
 os.sync()
if __name__=='__main__':
 lock=(a/'before/lock').open('a')
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert sys.argv[1] in ('plan','apply','verify')
 commit(sys.argv[1]!='apply')
 if sys.argv[1]=='apply':commit(True)
