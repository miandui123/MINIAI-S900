from pathlib import Path
import subprocess

src = (Path(__file__).resolve().parents[1]/'drivers/host/usr/libexec/miniai-net-led').read_text()
# Exercise the production decision logic with deterministic HTTP/TLS outcomes.
helpers = src.split('[ -w "$led/brightness" ]', 1)[0].replace('/usr/bin/curl -q', 'mock_curl -q')
mock = """
mock_curl() {
    for arg; do url="$arg"; done
    case "$url" in
        https://connectivitycheck.platform.hicloud.com/*) reply=$first ;;
        https://connect.rom.miui.com/*) reply=$second ;;
        *) return 1 ;;
    esac
    case "$reply" in
        timeout|tls-error) return 1 ;;
        *) printf '%s' "$reply" ;;
    esac
}
"""
cases = [
    ('204:0', 'timeout', True),
    ('timeout', '204:0', True),
    ('tls-error', 'timeout', False),
    ('302:0', '200:75', False),
    ('204:3', '302:0', False),
    ('200:0', '200:0', False),
]
for first, second, want in cases:
    cmd = helpers + mock + f'\nfirst={first}; second={second}; online\n'
    result = subprocess.run(['/bin/sh','-s'], input=cmd.encode(), timeout=2, check=False)
    assert result.returncode == (0 if want else 1), (first, second)
print('probe logic OK',len(cases))
