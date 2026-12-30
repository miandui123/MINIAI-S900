"""Shipping store transport. Only the public HTTPS origin can serve requests."""
import contextlib,http.client,re,ssl

from pathlib import Path
from urllib.parse import urlsplit
def public_origin84():
    from urllib.parse import urlsplit
    p=Path('/opt/s800-desktop-v11/store-origin')
    try:
        value=p.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        # Bootstrap on 82, or rollback after a partial upgrade from 83.
        value='https://store.tsingwin.cloud:10000'
    origin=urlsplit(value)
    if not (origin.scheme=='https' and origin.hostname and origin.port
            and value==f'https://{origin.hostname}:{origin.port}'
            and re.fullmatch(r'[a-z0-9.-]+',origin.hostname)):
        raise ValueError('更新地址无效')
    return value

endpoint=urlsplit(public_origin84())
DOMAIN,PORT=endpoint.hostname,endpoint.port

@contextlib.contextmanager
def get(path,offset=0,timeout=10):
    if not re.fullmatch(r'/(library|(visual|package)/[a-f0-9]{64})',path):
        raise ValueError('商店请求路径无效')
    if type(offset) is not int or offset<0:
        raise ValueError('下载断点无效')
    headers={'Range':f'bytes={offset}-'} if offset else {}
    with contextlib.closing(http.client.HTTPSConnection(
            DOMAIN,PORT,timeout=timeout,context=ssl.create_default_context())) as c:
        if path.startswith('/package/'):
            c.connect()
            c.sock.settimeout(min(timeout,10))
        c.request('GET',path,headers=headers)
        with c.getresponse() as response:
            if response.status in (408,502,503,504):
                raise ConnectionError('商店连接中断')
            yield response
