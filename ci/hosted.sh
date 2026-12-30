#!/usr/bin/env bash
# Only the disposable, x64 GitHub Ubuntu VM may discard unused Android/.NET SDKs.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted && "${RUNNER_OS:-}" == Linux ]]
[[ "${GITHUB_REPOSITORY:-}" == miandui123/MINIAI-S900 && "$GITHUB_REF" == refs/heads/main ]]
df -h "$RUNNER_TEMP"
sudo unshare -m --propagation private bash -ec 'losetup -f; mount -t tmpfs -o size=8m tmpfs /mnt; umount /mnt'
if [[ "$1" == images ]]; then
    for item in /usr/local/lib/android /usr/share/dotnet /usr/local/.ghcup /opt/ghc; do
        if [[ -d "$item" && "$(realpath -e "$item")" == "$item" ]] && ! mountpoint -q "$item"; then
            sudo rm -rf --one-file-system -- "$item"
        fi
    done
    df -h "$RUNNER_TEMP"
    test "$(df -B1 --output=avail "$RUNNER_TEMP" | tail -1)" -gt 29000000000
fi
sudo env DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=25 -q update
sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=30 install -qy --no-install-recommends python3-cryptography python3-gi python3-requests libsodium23 zstd fdisk gcc-aarch64-linux-gnu libc6-dev-arm64-cross qemu-user-static
df -h "$RUNNER_TEMP"
