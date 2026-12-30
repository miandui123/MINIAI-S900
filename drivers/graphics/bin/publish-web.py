#!/usr/bin/python3
"""Stage and verify the tested private M6 browser engine without changing home directories."""
import hashlib,json,os,sys,shutil,stat,fcntl
from pathlib import Path
ga=Path('/opt/m6-accel');w=ga/'web';src=ga/'test/native';dst=w/'native';back=ga/'before'
cmd=sys.argv[1]
assert os.geteuid()==0 and cmd in ['stage','verify','activate']
def validate(p):
 assert p.resolve()==p and p.stat().st_uid==0 and not p.stat().st_mode&0o022 and (p.is_dir() or p.is_file()),p
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def index(folder):
 info={}
 validate(folder)
 for path in sorted(folder.rglob('*')):
  validate(path)
  if path.is_file():info[str(path.relative_to(folder))]=[stat.S_IMODE(path.stat().st_mode),sha(path)]
 return info
for d in (ga,w,back,ga/'bin',ga/'test'):validate(d)
lock=(back/'lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
manifest=back/'native-162.json'
program=ga/'bin/m6-browser'
candidate=ga/'test/m6-browser-candidate'
oldsha='fc8fd099c93523e2b02e9dbe556e01979c70af4d7b9a1f6b7834fca03beac751'
newsha='a20ed15a2486b6eda23f8f264289f5a070315140ea21caf5044b534bcf94c86c'
old=back/'m6-browser.before-162'
if cmd=='stage':
 assert not dst.exists() and not dst.is_symlink() and not manifest.exists()
 validate(program);validate(candidate)
 assert sha(program)==oldsha and sha(candidate)==newsha
 meta=index(src)
 assert meta['firefox/libxul.so'][1]=='a721e87c0572df700ddf94d280ced8b3cb2460e88efa7e9c3445d3209357f70c'
 assert meta['ffmpeg/lib/libavcodec.so.62'][1]=='024d46bad483efe3d63d3d55547fec6377b91cb89218a5df8eb5bf62a2c37bdb'
 assert meta['firefox/omni.ja'][1]=='c62937116eadd8807bea267705ba253b00a5a3622784bab7ba526a1a4e5a490d'
 assert meta['firefox/browser/omni.ja'][1]=='3bcc847d2ebd2a47e609870e673216cdf4afe8549e0c959310c3e1b3b491b264'
 assert meta['firefox/defaults/pref/m6.js'][1]=='b943d80a60447235bde81a5d07100ca19eba186ed452379357375bc25471b922'
 assert meta['software.js'][1]=='4b4c5163abca076fd0bb7781f33987afb1d021122d4392100bba20e23710216a'
 assert all(x in meta for x in ['software.js','firefox/firefox','firefox/gfxtest','firefox/libmozsandbox.so','ready','enable-vp8','enable-av1'])
 if not old.exists():shutil.copy2(program,old)
 assert sha(old)==oldsha
 tmp=w/'native-162.new'
 assert not tmp.exists() and not tmp.is_symlink()
 shutil.copytree(src,tmp)
 assert index(tmp)==meta
 tmp.rename(dst)
 manifest.write_text(json.dumps(meta,indent=1)+'\n')
else:
 validate(manifest);validate(old)
 meta=json.loads(manifest.read_text())
assert index(dst)==meta and sha(old)==oldsha
if cmd=='activate':
 validate(candidate);validate(program)
 assert sha(candidate)==newsha and sha(program)==oldsha
 compile(candidate.read_bytes(),str(program),'exec')
 temp=program.with_name('m6-browser.release')
 assert not temp.is_symlink() and not temp.exists()
 shutil.copy2(candidate,temp)
 assert sha(temp)==newsha and sha(program)==oldsha
 temp.replace(program)
 os.sync()
validate(program)
assert sha(program) in [oldsha,newsha]
print('Verified',len(meta),'M6 browser files. Active launcher:', 'native' if sha(program)==newsha else 'previous')
