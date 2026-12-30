#!/usr/bin/env bash
# Local builds use GitHub for the encrypted dependencies, never for disk writes.
set -euo pipefail
umask 077
usage(){ echo 'bash build.sh [dev|dev-ssd|dev-desktop|test|tf|ssd|desktop] [新的输出目录]'; }
[[ ${1:-} != -h && ${1:-} != --help ]] || { usage; exit 0; }
request=${1:-tf}
options=()
case "$request" in
    tf|ssd|desktop) target=$request ;;
    dev|dev-ssd|dev-desktop|test)
        options=(--development)
        case "$request" in dev) target=tf;; dev-ssd) target=ssd;; *) target=desktop;; esac ;;
    *) usage; exit 2 ;;
esac
[[ $# -le 2 && "$(uname -sm)" == "Linux x86_64" ]] || { echo '需要 x86-64 Linux 或 WSL 2。'; exit 2; }
dest=$(realpath -m -- "${2:-$HOME/MINIAI-S900-builds/$request-$(date +%Y%m%d-%H%M%S)}")
cache=$(realpath -m -- "${MINIAI_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/miniai-s900}")
cd "$(dirname "$0")"
if [[ -e $dest || -L $dest || "$dest/" == "$PWD/"* || "$cache/" == "$PWD/"* ]]; then
    echo '请选择仓库以外的新输出目录，缓存也须在仓库外。' >&2
    exit 2
fi
if ! command -v gh >/dev/null && ! command -v gh.exe >/dev/null && [[ ! -x '/mnt/c/Program Files/GitHub CLI/gh.exe' && -z ${GH_TOKEN:-} && -z ${GITHUB_TOKEN:-} ]]; then
    echo '请先安装 GitHub CLI 并运行 gh auth login，再重试。' >&2
    exit 2
fi
export PATH="/usr/sbin:/usr/bin:/sbin:/bin:$PATH"
mkdir -p -- "$(dirname "$dest")" "$cache"
if [[ $target != desktop ]]; then
    need=26
    [[ $target != ssd ]] || need=30
    if [[ $(stat -c %d "$cache") == "$(stat -c %d "$(dirname "$dest")")" ]]; then
        need=$((need+6))
    fi
    if (( $(df -B1 --output=avail "$(dirname "$dest")" | tail -1) < need*1024*1024*1024 )); then
        echo "请在输出盘预留 $need GiB 空间。" >&2
        exit 1
    fi
fi
deps=(python3 python3-cryptography python3-gi gcc-aarch64-linux-gnu libc6-dev-arm64-cross qemu-user-static zstd util-linux e2fsprogs fdisk ca-certificates)
missing=()
if ((${#options[@]})); then deps+=(libsodium23); fi
for pkg in "${deps[@]}"; do
    [[ $(dpkg-query -W -f='${db:Status-Status}' "$pkg" 2>/dev/null || true) == installed ]] || missing+=("$pkg")
done
if (( ${#missing[@]} )); then
    echo "需要安装构建依赖 ${missing[*]}"
    sudo apt-get --no-remove --no-install-recommends -y install "${missing[@]}" || {
        sudo apt-get update
        sudo apt-get --no-remove --no-install-recommends -y install "${missing[@]}"
    }
fi
/usr/bin/python3 -IB -c 'import sys;assert sys.version_info >= (3,10), "需要 Python 3.10 或以上"'
echo "本机构建目标 $request，输出目录 $dest"
python3 -IB tools/scan.py
python3 -IB ci/local.py "$target" "$dest" "$cache" "${options[@]}"
unset GH_TOKEN GITHUB_TOKEN
if ((${#options[@]})); then
    bash ci/develop.sh "$target" "$dest"
elif [[ "$target" == desktop ]]; then
    bash tools/check.sh "$dest/native"
else
    bash ci/make-image.sh "$target" "$dest"
    grep -Fxq "$target" "$dest/check-passed"
    mv -n -- "$dest/verify.img.building" "$dest/out/MINIAI-S900-1.1.84-$target.img"
    if [[ "$target" == ssd ]]; then
        mv -n -- "$dest/emmc.img.building" "$dest/out/MINIAI-S900-1.1.84-emmc.img"
    fi
fi
cd "$dest/out"
sha256sum -- * > ../checksums.tmp
mv -- ../checksums.tmp SHA256SUMS
echo "本机构建成功，未写入物理设备。候选文件位于 $PWD"
cat SHA256SUMS
