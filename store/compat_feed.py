"""Signed compatibility snapshots for MINIAI-S800. No package code is accepted here."""
from common import canonical,KEY,need,validid,ver
import re
DOMAIN_FEED=b'TsingWin S800 compatibility v1\0'
LIMIT_FEED=256*1024

def verify_feed(doc):
    need(type(doc)==dict and set(doc)=={'payload','signature'},'兼容清单格式错误')
    data=doc['payload']
    msg=DOMAIN_FEED+canonical(data)
    need(len(msg)<=LIMIT_FEED and type(doc['signature'])==str,'清单超出限制')
    sig=bytes.fromhex(doc['signature'])
    need(len(sig)==64 and len(KEY)==32,'兼容清单签名长度无效')
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        import ctypes
        lib=ctypes.CDLL('/usr/lib/libsodium.so.26')
        lib.crypto_sign_verify_detached.argtypes=(ctypes.c_char_p,ctypes.c_char_p,ctypes.c_ulonglong,ctypes.c_char_p)
        need(lib.sodium_init()>=0 and lib.crypto_sign_verify_detached(sig,msg,len(msg),KEY)==0,'兼容清单签名无效')
    else:
        try:Ed25519PublicKey.from_public_bytes(KEY).verify(sig,msg)
        except Exception:raise ValueError('兼容清单签名无效')
    need(type(data)==dict and set(data)=={'schema','model','arch','revision','packages'} and
         data['schema']==1 and data['model']=='MINIAI-S800' and data['arch']=='aarch64','清单设备不匹配')
    need(type(data['revision'])==int and 0<data['revision']<2**53,'清单序号无效')
    need(type(data['packages'])==dict and len(data['packages'])<=400,'应用数量无效')
    for i,entries in data['packages'].items():
        validid(i)
        need(type(entries)==dict and entries,'空的应用记录')
        for digest,r in entries.items():
            need(re.fullmatch('[0-9a-f]{64}',digest) and type(r)==dict and set(r)=={'minimum','store'},'适配记录错误')
            ver(r['minimum']);ver(r['store'])
    return data

