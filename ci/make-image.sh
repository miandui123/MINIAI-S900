#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ $1 == tf || $1 == ssd ]]
work=$(realpath -e "$2")
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
cd "$(dirname "$0")/.."
python3 -IB tools/scan.py
bash tools/check.sh "$work/native"
extra=()
if [[ ${3:-} == --development ]]; then
    [[ "$PWD" == "$work/devsrc" ]]
    extra=(--development)
else
    python3 -B tools/build.py --inputs "$work/inputs" --out "$work/layers" --profile tf
fi
image="$work/verify.img.building"
sudo unshare -m --propagation private bash image/rebuild.sh "$image" "$work/layers/tf" "${extra[@]}"
if [[ $1 == ssd ]]; then
    sha256sum "$image" | cut -d' ' -f1 > "$work/tested-tf.sha"
    sudo unshare -m --propagation private python3 -IB ci/pair.py "$work"
    sudo unshare -m --propagation private bash ci/ssd-check.sh "$work" "${extra[@]}"
    sudo chown "$(id -u):$(id -g)" "$work/emmc.img.building"
fi
printf '%s\n' "$1" > "$work/check-passed"
