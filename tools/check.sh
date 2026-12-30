#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 1 ]]
bin=$(realpath -m "$1")
[[ $bin != "$PWD" && $bin != "$PWD/"* && ! -e $bin ]]
mkdir -p "$bin"
python3 -B -m unittest discover -v -s tests -p 'test*.py'
for src in native/boot/switch.c native/user-key/{user-key,test-key,test-loop}.c;do
    aarch64-linux-gnu-gcc -static -Os -Wall -Wextra -Werror -s "$src" -o "$bin/$(basename "$src" .c)"
done
# Only the private-pipe test is executed. Do not run switch or GPIO handlers on a build host.
timeout 20 qemu-aarch64-static "$bin/test-loop"
for script in image/rebuild.sh tests/*.sh tools/*.sh;do bash -n "$script";done
echo 'ARM64 compilation and offline tests passed'
