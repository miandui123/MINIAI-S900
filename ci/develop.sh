#!/usr/bin/env bash
# Test identities exist only in develop.py's memory, never in the output.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
target=$1
work=$(realpath -e "$2")
[[ $target == tf || $target == ssd || $target == desktop ]]
python3 -IB tools/scan.py
python3 -IB ci/develop.py "$work" "$target"
python3 -IB ci/devcheck.py "$work"
cd "$work/devsrc"
if [[ $target == desktop ]]; then
    bash tools/check.sh "$work/native"
else
    bash ci/make-image.sh "$target" "$work" --development
    grep -Fxq "$target" "$work/check-passed"
    mv -n -- "$work/verify.img.building" "$work/out/MINIAI-S900-DEV-$target-R2.img"
    if [[ $target == ssd ]]; then
        mv -n -- "$work/emmc.img.building" "$work/out/MINIAI-S900-DEV-emmc-R2.img"
    fi
fi
echo "开发测试完成。DEV 文件仅用于隔离测试，不能发布到客户更新通道。"
