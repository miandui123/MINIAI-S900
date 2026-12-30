"""Revoke a device album grant; the existing Relay tunnel enrolls its next owner.

Invoked only by the native App channel after an authenticated binding lookup.
Never creates an Immich user, changes asset ownership, or removes photographs.
The next tunnel connection obtains its epoch and user ID from Relay, not stdin.
"""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

CONFIG = Path('/etc/tsingpaws-album-tunnel/config.json')
SERVICE = '/etc/init.d/tsingpaws-album-tunnel'


def read_private(path, optional=False):
    path = Path(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return None
        raise
    if path.is_symlink() or not path.is_file() or info.st_mode & 0o077:
        raise ValueError('unsafe_album_file')
    if info.st_size > 65536:
        raise ValueError('invalid_album_file')
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError('invalid_album_file')
    return value


def save_private(path, value):
    path = Path(path)
    read_private(path, optional=True)  # Reject an existing symlink/public file.
    fd, name = tempfile.mkstemp(prefix='.binding-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(value, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextlib.contextmanager
def lock_file(path):
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def service(action):
    subprocess.run([SERVICE, action], check=True, timeout=18,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def revoke(token):
    if not isinstance(token, str) or not token or any(ord(c) < 33 for c in token):
        raise ValueError('invalid_album_session')
    request = urllib.request.Request('http://127.0.0.1:2283/api/auth/logout',
        data=b'{}', headers={'Authorization': 'Bearer ' + token,
                            'Content-Type': 'application/json'})
    # No redirects or environment proxies may receive the private token.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=5) as response:
            if not 200 <= response.status < 300:
                raise ValueError('album_revoke_failed')
    except urllib.error.HTTPError as error:
        if error.code != 401:  # Already expired/revoked is also safe.
            raise ValueError('album_revoke_failed') from None


def valid_snapshot(value):
    if (not isinstance(value, dict) or set(value) != {'device_id', 'bound', 'binding_epoch'}
            or type(value['bound']) is not bool):
        raise ValueError('invalid_binding_snapshot')
    for key in ('device_id', 'binding_epoch'):
        text = value[key]
        if (not isinstance(text, str) or len(text) > 256
                or any(ord(c) < 33 or ord(c) == 127 for c in text)):
            raise ValueError('invalid_binding_snapshot')
    if not value['device_id'] or (not value['bound'] and value['binding_epoch']):
        raise ValueError('invalid_binding_snapshot')
    return value


def synchronize(value, config_path=CONFIG, control=service, revoke_session=revoke):
    desired = valid_snapshot(value)
    config_path = Path(config_path)
    config = read_private(config_path, optional=True)
    if config is None:
        return {'installed': False}
    # Only the factory-managed owner can be renewed without another login.
    # A manually provisioned mapping must be revoked too, but never auto-adopted.
    mapping_path = Path(config['mapping_file'])
    owner_path = Path(config.get('owner_file', '/etc/tsingpaws-album-owner.json'))
    if (not mapping_path.is_absolute() or not owner_path.is_absolute()
            or mapping_path.parent != config_path.parent):
        raise ValueError('invalid_album_config')
    identity = read_private(config['identity_file'])
    if identity.get('device_id') != desired['device_id']:
        raise ValueError('album_device_mismatch')
    state_path = config_path.parent / 'binding-sync.json'
    with lock_file(str(state_path) + '.lock'):
        state = read_private(state_path, optional=True) or {}
        mapping = read_private(mapping_path, optional=True)
        matches = (mapping is None or
            (mapping.get('device_id') == desired['device_id']
             and str(mapping.get('binding_epoch', '')) == desired['binding_epoch']))
        if (state.get('binding') == desired and not state.get('pending')
                and desired['bound'] and desired['binding_epoch'] and matches):
            return {'installed': True, 'synced': True}
        # Journal before any side effect. Restart/cancellation must never lose a
        # token that still needs revocation or mistake a half-applied grant for
        # a completed transition. This root-only journal is not a usable mapping.
        state = {'binding': desired, 'pending': True,
                 'revocation_tokens': state.get('revocation_tokens', [])}
        save_private(state_path, state)
        # Stop old HTTP/WS streams and writers before touching mapping.json.
        control('stop')
        with lock_file(str(owner_path) + '.lock'):
            mapping = read_private(mapping_path, optional=True) or {}
            owner = read_private(owner_path, optional=True)
            tokens = list(dict.fromkeys(state['revocation_tokens'] +
                [token for token in (mapping.get('immich_access_token'),
                                     (owner or {}).get('access_token')) if token]))
            state['revocation_tokens'] = tokens
            save_private(state_path, state)
            mapping_path.unlink(missing_ok=True)
            for token in tokens:
                revoke_session(token)
            if owner is not None:
                owner.pop('access_token', None)
                save_private(owner_path, owner)
            state['revocation_tokens'] = []
            save_private(state_path, state)
        if desired['bound']:
            if not desired['binding_epoch'] or config.get('auto_owner') is not True:
                raise ValueError('album_owner_requires_configuration')
            # No account hint/user supplied by an App is written into a grant.
            # The existing tunnel reconnects, validates Relay's tunnel.hello,
            # and pins user_id only from a Relay-authenticated request identity.
            # Its private Immich owner ID is unchanged, retaining the library.
            control('start')
        state['pending'] = False
        save_private(state_path, state)
        return {'installed': True, 'synced': True}


if __name__ == '__main__':
    try:
        if os.geteuid() != 0:
            raise ValueError('trusted_host_required')
        raw = sys.stdin.read(4097)
        if len(raw) > 4096:
            raise ValueError('invalid_binding_snapshot')
        print(json.dumps(synchronize(json.loads(raw))))
    except Exception:
        # Never print subprocess errors, HTTP bodies, private paths or tokens.
        print('{"error":"album_binding_sync_failed"}')
        raise SystemExit(1)
