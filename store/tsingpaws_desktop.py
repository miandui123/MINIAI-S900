"""M6 adapter for the signed 1.29.8 desktop shell and qualified 1.30.0 runtime.

Runs only as the desktop user.  No change to the .miniapp, the launcher
authentication policy, the system library search path or global cookies.
"""
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import tempfile
import time

BASE = Path(__file__).resolve().parent
PROFILE = Path.home() / ".local/share/miniai-services/tsingpaws"
APP = "s800-tsingpaws"
MANIFEST_SHA = "7adb693347511c4fe7690daac7ba7ebf02500e4101a554555c44ad5ee2e9e156"
UI_SHA = "16a2662835c587bda995ba59be46e93ec2133ca736efeb5602786a235fb85247"
RELEASE = Path("/opt/tsingpaws-m6/releases/1.30.0-d101504b")
RUNTIME_VERSION = "1.30.0"
RUNTIME_COMMIT = "d101504b"
CORE_SHA = "41d8bf416c85423ce078d3f826c6a5617d96266e7c4241602ce79f0450abb394"
LAUNCHER_SHA = "8a4cd566931e38f5d7310a83d2b358399e0a8298cf4fde4c893a5a45f430ed82"
EXTRAS = {
    "harfbuzz-icu-15.1.0-r0.apk": "dbd5859088480d33d5e946b922c8e42caaa8f5309d20e6e21c513c692dea19ff",
    "enchant2-libs-2.8.15-r0.apk": "4e0f3a5f8ded19f28db698a9a79dd1b94a19de079fa0faabd78e2955baeab9aa",
    "hyphen-2.8.8-r3.apk": "31981dffebf787bdb7be3682c4a121f55d9a3152b472eafaac6bad48bf93810f",
}
HOST, PORT = "127.0.0.1", 18800
ORIGIN = f"http://{HOST}:{PORT}"


def supported(meta):
    from common import canonical, sha
    return meta.get("id") == APP and sha(canonical(meta)) == MANIFEST_SHA


def matches(dest):
    from native_format import header
    with (dest / "signed").open("rb") as f:
        return supported(header(f)[0])


def bin_dir(dest):
    # The original signed store payload is kept intact for independent rollback.
    if not matches(dest):
        raise ValueError("不支持此桌面入口")
    if RELEASE.resolve() != RELEASE:
        raise ValueError("运行目录异常")
    # Bubblewrap maps only m6. Root-owned files appear with the kernel overflow UID in that namespace.
    owner = Path('/usr/bin/python3').stat().st_uid
    if owner != 0:
        mapping = Path('/proc/self/uid_map').read_text().split()
        if owner != 65534 or len(mapping) != 3 or mapping[0] != '1000' or mapping[2] != '1':
            raise ValueError('不支持的应用用户空间')
    for f in (RELEASE, RELEASE.parent, RELEASE.parent.parent, RELEASE / "picoclaw", RELEASE / "picoclaw-launcher"):
        st = f.lstat()
        if st.st_uid != owner or st.st_mode & 0o022 or f.is_symlink():
            raise ValueError("运行文件权限异常")
    return RELEASE


def verify_runtime(dest):
    root = bin_dir(dest)
    check_file(root / "picoclaw", CORE_SHA)
    check_file(root / "picoclaw-launcher", LAUNCHER_SHA)
    check_file(root / "BUILD_INFO.json", "b0520d6ca6b6fd1cc5930ecb94c90dfc04074019ab7d109a363260774c269977")
    return root


def digest(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def extra_packages():
    paths = []
    for name, expected in EXTRAS.items():
        path = BASE / "tsingpaws-webkit" / name
        if path.resolve() != path or not path.is_file() or digest(path) != expected:
            raise ValueError("TsingPaws 窗口组件缺失或校验失败，请修复桌面组件")
        paths.append(path)
    return paths


def check_file(path, expected):
    if path.resolve() != path or not path.is_file() or digest(path) != expected:
        raise ValueError("TsingPaws 安装文件校验失败，请重新安装")


def private_dir(path):
    path.mkdir(mode=0o700, exist_ok=True)
    st = path.lstat()
    if (not stat.S_ISDIR(st.st_mode) or path.resolve() != path
            or st.st_uid != os.getuid() or st.st_mode & 0o022):
        raise ValueError("TsingPaws 本机配置目录权限异常")


def read_private_json(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as fp:
        st = os.fstat(fp.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1
                or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_size > 65536):
            raise ValueError("本机登录配置必须是本人私有文件")
        obj = json.load(fp)
        if not isinstance(obj, dict):
            raise ValueError("本机登录配置无效")
        return obj


def profile_config(directory, initialize=False):
    """Keep the user's configured token. Provision a random one for a new local profile."""
    private_dir(directory)
    cfg = directory / ".picoclaw"
    private_dir(cfg)
    path = cfg / "launcher-config.json"
    try:
        settings = read_private_json(path)
    except FileNotFoundError:
        if not initialize:
            raise
        settings = {"port": PORT, "public": False}
    if not isinstance(settings.get("dashboard_token", ""), str):
        raise ValueError("本机登录配置无效")
    token = settings.get("dashboard_token", "").strip()
    if token:
        return token
    if not initialize or settings.get("public"):
        raise ValueError("请为本机服务设置访问令牌")
    settings["dashboard_token"] = secrets.token_urlsafe(32)
    # The launcher supervisor holds the single-instance lock during setup.
    with tempfile.NamedTemporaryFile(mode="w", dir=cfg, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            json.dump(settings, tmp, ensure_ascii=False, indent=2)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    return settings["dashboard_token"]


def start_service(dest, directory, env, out):
    exe = bin_dir(dest) / "picoclaw-launcher"
    verify_runtime(dest)
    profile_config(directory, initialize=True)
    # bwrap reports the PID namespace of this invocation. Pin the WebView login
    # to a connection actually accepted by this invocation's launcher.
    status = directory / "desktop-instance.json"
    fd = os.open(status, os.O_CREAT | os.O_TRUNC | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as fp:
        return subprocess.Popen(
            ["/usr/bin/bwrap", "--bind", "/", "/", "--dev", "/dev", "--unshare-pid",
             "--die-with-parent", "--info-fd", str(fp.fileno()), "--", str(exe),
             "-console", "-lang", "zh", "-no-browser", "-port", str(PORT)],
            env=env, pass_fds=(fp.fileno(),), stdout=out, stderr=subprocess.STDOUT,
        )


def accepted_socket(sock):
    """Find only the server half of our connected loopback TCP pair."""
    if sock.getpeername() != (HOST, PORT) or sock.getsockname()[0] != HOST:
        return None
    server = f"0100007F:{PORT:04X}"
    client = f"0100007F:{sock.getsockname()[1]:04X}"
    with open("/proc/net/tcp", encoding="ascii") as table:
        for line in table:
            row = line.split()
            if (len(row) >= 10 and row[1:4] == [server, client, "01"]
                    and int(row[7]) == os.getuid() and row[9] != "0"):
                return f"socket:[{row[9]}]"
    return None


def owned_by_launcher(sock, exe, namespace):
    peer = accepted_socket(sock)
    if peer is None:
        return False
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (proc.stat().st_uid != os.getuid()
                    or (proc / "ns/pid").stat().st_ino != namespace
                    or not (proc / "exe").samefile(exe)):
                continue
            for fd in (proc / "fd").iterdir():
                try:
                    if os.readlink(fd) == peer:
                        return True
                except FileNotFoundError:
                    continue
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
    return False


def login_header(exe):
    namespace = read_private_json(PROFILE / "desktop-instance.json")["pid-namespace"]
    conn = http.client.HTTPConnection(HOST, PORT, timeout=5)
    conn.auto_open = False
    try:
        conn.connect()
        if (PROFILE / 'proof.sock').is_socket():
            sys.path.insert(0, '/opt/tsingpaws-m6')
            from peer import peer_ok
            if not peer_ok(conn.sock):
                raise ValueError("本机端口不属于系统托管的 TsingPaws")
        else:
            for _ in range(25):
                if owned_by_launcher(conn.sock, exe, namespace):
                    break
                time.sleep(0.04)
            else:
                raise ValueError("本机端口不属于本次启动的 TsingPaws")
        token = profile_config(PROFILE)
        conn.request("POST", "/api/auth/login", json.dumps({"token": token}),
                     {"Content-Type": "application/json", "Origin": ORIGIN})
        response = conn.getresponse()
        response.read(4096)
        if response.status != 200:
            return None  # Let the normal interactive login handle an outdated configuration.
        header = response.getheader("Set-Cookie", "")
        if not header.startswith("picoclaw_launcher_auth=") or len(header) > 2048:
            raise ValueError("本机服务未返回预期会话")
        return header
    finally:
        conn.close()


def activate_existing():
    from gi.repository import Gio, GLib
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("cn.tsingwin.TsingPaws", "/cn/tsingwin/TsingPaws",
                      "org.freedesktop.Application", "Activate", GLib.Variant("(a{sv})", ({},)),
                      None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return True
    except GLib.Error:
        return False


def run_window(cmd, dest):
    # Validate the launcher in the supervisor's namespace, before starting
    # the WebKit sandbox. Pass only its login result over a one-use pipe.
    if activate_existing():
        return
    exe = bin_dir(dest) / "picoclaw-launcher"
    check_file(exe, LAUNCHER_SHA)
    header = login_header(exe)
    read_fd, write_fd = os.pipe()
    try:
        with os.fdopen(write_fd, "wb") as writer:
            writer.write((header or "").encode("ascii"))
        os.set_inheritable(read_fd, True)
        cmd[-1:] = [str(BASE / "tsingpaws_desktop.py"), str(dest), str(read_fd)]
        os.execv(cmd[0], cmd)
    finally:
        os.close(read_fd)


def main(dest, read_fd):
    with os.fdopen(read_fd, "rb") as reader:
        header = reader.read(2049).decode("ascii")
    if os.getuid() != 1000 or dest.resolve() != dest or not matches(dest):
        raise ValueError("不支持此 TsingPaws 安装目录")
    path = dest / "files/ui/desktop.py"
    exe = bin_dir(dest) / "picoclaw-launcher"
    check_file(path, UI_SHA)
    check_file(exe, LAUNCHER_SHA)
    spec = importlib.util.spec_from_file_location("miniai_tsingpaws_window", path)
    ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ui)

    # Keep the signed package's GTK window, tray, download and navigation policy.
    # Its original login callback looks in the console log, which intentionally
    # omits custom tokens. Use the explicit local login API instead.
    if ui.URL != ORIGIN + "/" or ui.DATA != PROFILE:
        raise ValueError("本机窗口地址不匹配")

    def consume_cookie():
        nonlocal header
        if not header:
            return None
        cookie = ui.Soup.Cookie.parse(header, ui.GLib.Uri.parse(ui.URL, ui.GLib.UriFlags.NONE))
        header = ""
        if (not cookie or cookie.get_name() != "picoclaw_launcher_auth"
                or cookie.get_domain() != HOST or not cookie.get_http_only()):
            raise ValueError("本机服务未返回预期会话")
        return cookie

    ui.auth_cookie = consume_cookie
    return ui.Desktop().run(sys.argv[:1])


if __name__ == "__main__":
    os.umask(0o077)
    sys.path.insert(0, str(BASE))
    sys.exit(main(Path(sys.argv[1]), int(sys.argv[2])))
