"""Shipping store transport. Only the public HTTPS origin can serve requests."""
import contextlib,http.client,re,ssl

DOMAIN='store.tsingwin.cloud'

@contextlib.contextmanager
def get(path,offset=0,timeout=10):
    if not re.fullmatch(r'/(library|(visual|package)/[a-f0-9]{64})',path):
        raise ValueError('商店请求路径无效')
    if type(offset) is not int or offset<0:
        raise ValueError('下载断点无效')
    headers={'Range':f'bytes={offset}-'} if offset else {}
    with contextlib.closing(http.client.HTTPSConnection(
            DOMAIN,10000,timeout=timeout,context=ssl.create_default_context())) as c:
        if path.startswith('/package/'):
            c.connect()
            c.sock.settimeout(min(timeout,10))
        c.request('GET',path,headers=headers)
        with c.getresponse() as response:
            if response.status in (408,502,503,504):
                raise ConnectionError('商店连接中断')
            yield response
