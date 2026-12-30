#!/usr/bin/env bash
# Only inspect a disposable file in an isolated mount namespace.
set -euo pipefail
export I=$(realpath -e "$1/verify.img.building")
[[ $EUID == 0 && -f $I && ! -L $I && $(readlink /proc/self/ns/mnt) != "$(readlink /proc/1/ns/mnt)" ]]
repo=$(realpath "$(dirname "$0")/..")
H=$(mktemp -d)
export H R="$H/opt/m6-desktop/system"
trap 'cd /; if mountpoint -q "$H"; then umount -R "$H"; fi; rmdir "$H"' EXIT
mount -o loop,ro,noload,nosuid,nodev,noexec,offset=146800640,sizelimit=1342177280 "$I" "$H"
mount -o loop,ro,noload,nosuid,nodev,noexec,offset=3099590656,sizelimit=18374197248 "$I" "$H/opt"
[[ $(cat "$H/opt/.miniai-medium") == NVME && -f "$H/etc/rc.d/S99miniai-nvme-ok" ]]
[[ $(stat -Lc %a "$H/etc/rc.d/S99miniai-nvme-ok") == 755 ]]
bash "$repo/tests/armtest.sh" "${@:2}"
bash "$repo/tests/first_boot.sh"
echo 'PASS: SSD software, first-use identity and partition growth'
