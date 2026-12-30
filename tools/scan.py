"""Scan a worktree or the exact staged objects. Diagnostics never print matched data."""
import re
import subprocess
import sys
from pathlib import Path

repo=Path(__file__).resolve().parents[1]
blocked=re.compile(r'(?i)(?:^|/)(?:inputs|private|secrets|logs|node_modules|__pycache__|\.ssh|\.env(?:\..*)?|id_rsa|shadow|authorized_keys|unit\.local\.json|r2-root\.hash|\.miniai-r2)(?:/|$)|\.(?:jpe?g|png|webp|img|raw|iso|zst|zip|xz|gz|tar|7z|bin|key|p12|pfx|pem|apk|so(?:\.\d+)*|exe|db|sqlite|log|bak|pyc|o|pdf|docx?)$')
recovery=re.compile(r'(?i)(?:^|/)RECOVERY-CODE[^/]*$|\.(?:dpapi|pk8(?:\.enc)?|aes|sealed|partial)$')
patterns={
    'private key': r'-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----',
    'interactive credential':r'github_pat_[0-9A-Za-z_]{32,}|gh[pousr]_[\w-]{30,}|sk-[A-Za-z0-9_-]{24,}|AKIA[A-Z0-9]{16}|xox[baprs]-[\w-]{18,}',
    'URL credential':r'(?i)(?:https?|ssh|socks5|postgres(?:ql)?|redis)://[^/\s:@]+:[^/\s@]+@',
    'authorization':r'(?i)\b(?:bearer|basic)[ \t]+[a-z0-9+/._=-]{20,}',
    'literal credential':r"""(?i)(?<![\w/])(?:password|passwd|passphrase|secret|token|api_key|apiKey|access_token|auth_token|private_key|psk|pwd|client_secret)['"]?\s*[:=]\s*b?['"][^'"\s/]{3,}['"]""",
    'password initializer':r"""(?i)\b(?:claim|auth_password|set_password|passwd|encode)\(\s*['"](?!utf|gb|ascii|latin|idna|base|unicode)[^'"]{3,}['"]""",
    'personal or unit identifier': r'(?i)(?:[A-Z]:[\\/]Users[\\/]|wxid_[a-z0-9]{8,}|MINIAI-S900-[0-9a-f]{12}\b|192\.168\.77\.\d+\b|ssh-(?:ed25519|rsa) A[A-Za-z0-9+/]{45,})',
    'embedded archive':r'(?:data:[^;\s]{2,60};base64,|H4sIA|UEsDB)[A-Za-z0-9+/]{512}',
    'private password hash':r'\$(?:6|5|2b|2y|argon2id)\$[^$\s]{4,}\$[A-Za-z0-9./+]{32,}',
}
def git(*args):
    return subprocess.check_output(['git','-C',str(repo),*args])
def staged():
    data=git('ls-files','--stage','-z')
    proc=subprocess.Popen(['git','-C',str(repo),'cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        for rec in data.split(b'\0'):
            if not rec:continue
            header,k=rec.split(b'\t',1)
            mode,oid,stage=header.split()
            if stage!=b'0' or mode not in (b'100644',b'100755'):
                raise RuntimeError('Unresolved index or unexpected Git mode')
            proc.stdin.write(oid+b'\n')
            proc.stdin.flush()
            expected,kind,n=proc.stdout.readline().split()
            if expected!=oid or kind!=b'blob':raise ValueError('Unexpected object')
            blob=proc.stdout.read(int(n))
            if proc.stdout.read(1)!=b'\n':raise ValueError('Truncated object')
            yield k.decode(),blob
    finally:
        proc.stdin.close()
        if proc.wait()!=0:raise RuntimeError('Index read failed')
def working():
    for f in repo.rglob('*'):
        if '.git' in f.parts:continue
        if f.is_symlink():raise ValueError('Unexpected symlink')
        if f.is_file():yield f.relative_to(repo).as_posix(),f.read_bytes()
def scan(records):
    hits=count=0
    rules={name:re.compile(exp) for name,exp in patterns.items()}
    for path,b in records:
        count+=1
        if blocked.search(path) or recovery.search(path) or len(b)>3500000 or b'\0' in b:
            hits+=1
            print(path,'blocked path, binary or oversize')
            continue
        for i,line in enumerate(b.decode('utf-8').splitlines(),1):
            for label,rule in rules.items():
                if rule.search(line):
                    hits+=1
                    print(path,i,label)
    print('scan',count,'files,',hits,'findings')
    if hits or not count:raise SystemExit(1)
if __name__=='__main__':
    scan(staged() if '--staged' in sys.argv else working())
