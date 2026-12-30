#!/usr/bin/env bash
# Use only an unmodified 1.1.84 image and disposable, offline overlays.
set -euo pipefail
umask 077
[[ $EUID == 0 && ( $# == 2 || ( $# == 3 && ( $3 == --field-pair || $3 == --simulate-extended-backup ) ) ) && $(readlink /proc/self/ns/mnt) != "$(readlink /proc/1/ns/mnt)" &&
   $(readlink /proc/self/ns/net) != "$(readlink /proc/1/ns/net)" ]]
repo=$(realpath -e "$(dirname "$0")/..")
image=$(realpath -e "$1")
dev=$(realpath -e "$2")
[[ -f $image && ! -L $1 && $(stat -c %s "$image") == 21474836480 ]]
tmp=$(mktemp -d)
trap 'cd /; if mountpoint -q "$tmp"; then umount -R "$tmp"; fi; rmdir "$tmp"' EXIT
mount -t tmpfs -o size=450M,nodev,nosuid tmpfs "$tmp"
mkdir "$tmp/disk" "$tmp/root"
mount -o loop,ro,noload,noexec,nodev,nosuid,offset=3099590656,sizelimit=18374197248 "$image" "$tmp/disk"
R="$tmp/disk/m6-desktop/system"
root="$tmp/root"
original="$R/opt/s800-desktop-v11"
for name in manifest.json update_apply.py admin.py;do
    digest=$(python3 -IB -c 'import sys,json; print(json.load(open(sys.argv[1]))["shared"]["system/opt/s800-desktop-v11/"+sys.argv[2]]["sha256"])' "$repo/config/overlay.json" "$name")
    [[ $(sha256sum "$original/$name" | cut -d' ' -f1) == "$digest" ]]
done
layer(){
    local id=$1 source=$2 target=$3
    mkdir "$tmp/up-$id" "$tmp/work-$id"
    chmod 0755 "$tmp/up-$id"
    mount -t overlay -o "lowerdir=$source,upperdir=$tmp/up-$id,workdir=$tmp/work-$id" overlay "$target"
}
layer root "$R" "$root"
# Use one tmpfs for the app and the staging directory so RENAME_EXCHANGE is real.
mount -t tmpfs -o mode=0755,size=256M,nodev,nosuid tmpfs "$root/opt"
for d in m6-accel m6-shell miniai-store workbuddy sogou s800-desktop-v1;do
    mkdir "$root/opt/$d"
    layer "$d" "$R/opt/$d" "$root/opt/$d"
done
cp -a "$original" "$root/opt/s800-desktop-v11"
cp -a "$R/opt/s800-upgrade-state.json" "$root/opt/"
install -m 755 /usr/bin/qemu-aarch64-static "$root/arm-test"
for d in null urandom;do touch "$root/dev/$d";mount --bind "/dev/$d" "$root/dev/$d";done
if [[ $# == 3 ]];then
    cp "$dev/S800-Desktop-v1.1.82-channel.json" "$root/legacy.json"
    cp "$dev/S800-Desktop-v1.1.82.tar.gz" "$root/legacy.tar.gz"
    cp "$repo/update/channel.json" "$root/target.json"
    cp "$(dirname "$image")/S800-Desktop-v1.1.84.tar.gz" "$root/target.tar.gz"
else
    for f in DEV-channel.json DEV-desktop.tar.gz DEV-info.json; do
        [[ -f "$dev/$f" && ! -L "$dev/$f" ]]
        cp "$dev/$f" "$root/"
    done
fi
cp "$repo/tests/arm_upgrade.py" "$root/"
LANG=C.UTF-8 timeout 1200 chroot "$root" /arm-test /usr/bin/python3 -IBu /arm_upgrade.py "${3:---dev}"
