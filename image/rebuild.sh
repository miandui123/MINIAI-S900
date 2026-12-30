#!/usr/bin/env bash
# Run under unshare -m --propagation private. The only writable target is a new image copy.
set -euo pipefail
[[ $EUID == 0 && ( $# == 2 || ( $# == 3 && $3 == --development ) ) && $(readlink /proc/self/ns/mnt) != "$(readlink /proc/1/ns/mnt)" ]]
extra=()
if [[ ${3:-} == --development ]]; then extra=(--development);fi
mount --make-rprivate /
repo=$(realpath "$(dirname "$0")/..")
I=$(realpath -e "$1")
layer=$(realpath -e "$2")
[[ $I == *.img.building && ! -L $1 && -f $I && ! -e ${I%.building} && -d $layer ]]
[[ $(stat -c %s:%h "$I") == 21474836480:1 && -z $(losetup -j "$I") ]]
expected=$(python3 -IB -c 'import runpy,sys;print(runpy.run_path(sys.argv[1])["SEED_SHA"])' "$repo/image/copy_base.py")
[[ $(sha256sum "$I" | cut -d' ' -f1) == "$expected" ]]
export I
H=$(mktemp -d)
export H R="$H/opt/m6-desktop/system"
loop=
cleanup(){
    cd /
    if mountpoint -q "$H";then umount -R "$H";fi
    if [[ -n $loop ]];then losetup -d "$loop";fi
    rmdir "$H"
}
trap cleanup EXIT
parts(){
    mount -o "loop,$1,noexec,nodev,nosuid,offset=146800640,sizelimit=1342177280" "$I" "$H"
    mount -o "loop,$1,noexec,nodev,nosuid,offset=3099590656,sizelimit=18374197248" "$I" "$H/opt"
}
parts rw,noatime
python3 -IB "$repo/image/install.py" "$layer" "${extra[@]}"
sync -f "$H/opt"
sync -f "$H"
umount -R "$H"
for item in '286720 2621440' '2908160 3145728' '6053888 35887104';do
    read -r off len <<< "$item"
    loop=$(losetup -f --show -r -o "$((off*512))" --sizelimit "$((len*512))" "$I")
    e2fsck -fn "$loop"
    losetup -d "$loop"
    loop=
done
parts ro,noload
python3 -IB "$repo/image/install.py" "$layer" --verify "${extra[@]}"
bash "$repo/tests/armtest.sh" "${extra[@]}"
bash "$repo/tests/first_boot.sh"
umount -R "$H"
echo 'Offline TF rebuild checks passed. Output remains a test copy.'
