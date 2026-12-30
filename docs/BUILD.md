# 构建与复核

本文供维护人员在已有离线材料时复核历史基线和原机差异。首次从 GitHub 克隆请使用 [build.sh 本机构建](ACTIONS.md)，无需 SSH 连接或采集任何设备。

使用 Linux 或 WSL 2，在设备以外的环境构建。验证环境为 Ubuntu 22.04、Python 3.10、python3-cryptography、git、gcc-aarch64-linux-gnu、libc6-dev-arm64-cross、python3-gi、qemu-user-static、e2fsprogs 和 util-linux。正常的代码构建与单元测试不需要 root。TF 副本的挂载和隔离测试需要在专用 Linux 构建环境运行。

## 先准备仓库外的输入

以下命令都从仓库根目录运行。选一个空间充足且仅维护人员可访问的工作目录。测试副本额外占用约 20 GiB。

```bash
umask 077
work="$HOME/miniai-build"
mkdir -p "$work"/{inputs,verified}
```

1. 沿用已留存的外部 `inputs` 目录，或按下节从授权的基线设备重新提取选择参数。选择文件只保存兼容逻辑所需的主机选择值与可选的原机 SSD 卷标识。
2. 将已签名的正式升级包放到 `$work/verified/S800-Desktop-v1.1.84.tar.gz`。已有外部 `inputs/objects` 时可以省略 `--package` 参数。首次复现时构建器用已验证的升级包提供二进制依赖。
3. 如需验证 TF，额外准备带首次设密向导的 1.1.84 通用底包，放到 `$work/verified/base.img`。程序核对文件长度和完整摘要。R2 采用另一套初始管理策略，不能混用。

## 从授权设备刷新基线

`tools/collect.py` 在 OpenWrt 主机环境下使用桌面自带的 Python，仅读取指定区域内由 root 持有的文本代码。采集文件留在仓库外。下列命令假设维护电脑与设备已配置好受信任的 SSH 别名 `miniai-lab`，在 Bash 环境运行。

```bash
ssh miniai-lab 'R=/opt/m6-desktop/system
  export PYTHONHOME="$R/usr"
  unset H
  exec "$R/lib/ld-musl-aarch64.so.1" --library-path "$R/lib:$R/usr/lib" "$R/usr/bin/python3" -B -P -s -S -' \
  < tools/collect.py > "$work/verified/capture.tar"
ssh miniai-lab 'cat /usr/libexec/miniai-unit' > "$work/verified/ssd-unit"
python3 -B tools/local_inputs.py "$work/verified/capture.tar" "$work/inputs" \
  --ssd-unit "$work/verified/ssd-unit"
```

只构建 TF 时，跳过提取 SSD 启动脚本和 `--ssd-unit` 参数。受保护的本机初始化策略和用户主目录不属于采集范围。构建器拒绝覆盖已有的本机选择文件。

## 从干净检出构建

```bash
python3 -B tools/scan.py
python3 -B tools/build.py --inputs "$work/inputs" --out "$work/code" \
  --package "$work/verified/S800-Desktop-v1.1.84.tar.gz"
bash tools/check.sh "$work/native"
python3 -B tools/compare.py "$work/code/ssd" "$work/verified/capture.tar"
```

输出目录必须是新目录。只构建 TF 时使用 `--profile tf` 并跳过 SSD 比对。构建产物中含有设备选择值，须留在仓库外。输出的文件树用来比对与构建，不能直接覆盖正在运行的根目录。

## 重建 TF 测试副本

```bash
python3 -IB image/copy_base.py "$work/verified/base.img" "$work/verify.img.building"
sudo unshare -m --propagation private bash image/rebuild.sh \
  "$work/verify.img.building" "$work/code/tf"
```

测试只允许使用常规文件。脚本检查底包摘要、重新写入目标代码、回读文件、检查三个 ext4 分区，并在临时覆盖层中运行首启和桌面测试。副本保留 `.building` 后缀，未经过实体机冷启动验收前不作为出厂文件发布。文件系统时间和日志会影响整盘摘要。

## 入库检查

```bash
git diff --cached --stat
python3 -B tools/scan.py --staged
```

复核新增路径、授权范围和诊断输出。不要放入私钥、远程连接凭据、后台导出、用户目录、测试日志、磁盘副本和打包产物。遇到敏感内容应先撤出暂存区，移到外部输入或密钥管理环境，再重新检查。
