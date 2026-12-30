# 在 ARM64 Linux 上构建 S900 1.1.84 R2 镜像

构建主机可使用 Debian 12 ARM64，目标仍为 NanoPi M6 V2。ARM64 采用原生 GCC 和 libc6-dev，x86-64 采用交叉编译器。两者均须提供 aarch64-linux-gnu-gcc、qemu-aarch64-static、Python 3.10 以上、sudo、独立挂载命名空间和 loop 设备。构建依赖见 build.sh。请预留至少 40 GiB 的工作空间，另计已保存的底包。

## 离线维护材料

按 [R2 构建说明](R2.md) 准备四个文件。建议将材料、缓存和输出都留在独立数据盘上。下列命令选择自定义材料目录。

```bash
export MINIAI_OFFLINE_TF=/data/s900-offline
bash build.sh tf /data/s900-run-001
(cd /data/s900-run-001/out && sha256sum -c SHA256SUMS)
bash build.sh ssd /data/s900-run-002
(cd /data/s900-run-002/out && sha256sum -c SHA256SUMS)
```

也可选用 dev 和 dev-ssd 测试源码变更。失败时保留工作目录，下次指定新目录。镜像需在目标机冷启动验收。

## GitHub 授权

现有 local.yml 仅在仓库为私有、仓库名与分支匹配时签发许可。公开状态下 GitHub 登录可用，许可任务仍会跳过。不要把正式密钥放进仓库或构建机，也不要放宽工作流的签发条件。

在符合工作流条件的环境下可使用原有 gh 登录流程，或让已经登录的电脑协助处理一次授权。后者要求构建机已有完整的 1.1.84-r1 加密缓存。设置 MINIAI_PERMIT_DIR 指向一个尚不存在、位于源码和输出之外的授权目录。脚本先校验所有分片，再创建 request.json 并等待 15 分钟。通过已验证主机身份的 SSH 将该次请求传到授权电脑，核对请求号后运行以下命令。

```bash
python3 -IB ci/local.py --issue-permit request.json permit.bin
```

将生成的 permit.bin 发回同一个授权目录。该文件仅能由发起请求的构建进程使用。授权电脑要求 Python 3.10 以上、cryptography 和已登录的 gh。两个模式互斥。
