"""Grant only the local 1.1.84 dependency key, wrapped to a single client public key."""
import base64
import json
import os
from pathlib import Path
import re
import sys
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

LABEL=b'MINIAI-S900/local/1.1.84'


def oaep(request):
    if not re.fullmatch(r'[0-9a-f]{32}',request):
        raise ValueError("Invalid build request")
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),
                        label=LABEL+b'/'+request.encode())


def wrap(master,envelope,recipient,request):
    alg=oaep(request)
    if len(recipient)>768:
        raise ValueError("Invalid recipient")
    pub=serialization.load_der_public_key(base64.b64decode(recipient,validate=True))
    if not isinstance(pub,rsa.RSAPublicKey) or pub.key_size!=3072 or pub.public_numbers().e!=65537:
        raise ValueError("Expected a 3072-bit RSA recipient")
    content_key=AESGCM(master).decrypt(envelope[:12],envelope[12:],LABEL)
    return pub.encrypt(content_key,alg)


if __name__=='__main__':
    index=json.loads(Path(__file__).with_name('local-84.json').read_bytes())
    sealed=wrap(base64.b64decode(os.environ.pop('MINIAI_KEY'),validate=True),
                base64.b64decode(index['envelope'],validate=True),
                os.environ['RECIPIENT'],os.environ['REQUEST'])
    with Path(sys.argv[1]).open('xb') as f:
        f.write(sealed)
