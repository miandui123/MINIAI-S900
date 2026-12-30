# 从 GitHub 在同事电脑上构建

> 公开仓库的 TF、SSD 整盘请按 [R2 说明](R2.md) 准备离线材料，开发目标可选 dev 或 dev-ssd。以下 GitHub 授权和单独桌面构建步骤仅适用于私有授权环境。

## 第一次运行

要测试自己修改的代码，请使用 [开发模式](DEVELOPMENT.md)。下文的旧版复现命令仍要求文件摘要与历史版本一致。

使用 x86-64 Ubuntu 22.04 或 Windows 上的 WSL 2 Ubuntu 22.04，具备 sudo、loop 设备和独立挂载命名空间。建议至少 8 GiB 内存、40 GiB 可用空间。每多保留一套结果要另外留出对应空间。WSL 还需检查存放虚拟磁盘的 Windows 分区空间。

安装 Git 和 GitHub CLI 后，在 Linux 终端运行以下命令。账号需有读取仓库和 Release、运行 Actions、读取该任务产物的权限。脚本不申请权限、不修改仓库成员。

```bash
gh auth login
gh repo clone miandui123/MINIAI-S900
cd MINIAI-S900
bash build.sh dev
```

若已在 Windows 用 GitHub CLI 登录，WSL 可复用 `/mnt/c/Program Files/GitHub CLI/gh.exe` 的登录状态。可在 Windows 完成克隆后从 WSL 进入仓库，也可在 Linux 内安装 CLI。只配置 Git SSH 拉取权限时，还需使用具有 Actions 权限的账号登录。

- 首次运行通过 Ubuntu 包管理器安装缺少的依赖。输入 sudo 密码时仅在自己的终端操作。
- 上面的命令生成 TF 开发镜像和隔离测试包。输出为 `~/MINIAI-S900-builds/dev-时间/out/`。开发 SSD 配套盘可执行 `bash build.sh dev-ssd`。
- 如果仅需复现 1.1.84 原始 TF 候选镜像和桌面升级包，使用干净检出执行 `bash build.sh`。输出为 `~/MINIAI-S900-builds/tf-时间/out/`。
- 要生成配套的 SSD 与 eMMC 两个镜像，执行 `bash build.sh ssd`。
- 只重建升级包执行 `bash build.sh desktop`，不下载整盘底包。
- 要指定新输出目录，可执行 `bash build.sh tf /data/builds/tf-001`。脚本拒绝覆盖已有目录。
- 在输出目录执行 `sha256sum -c SHA256SUMS`，逐一核对结果。构建不涉及任何物理设备写入。

## 自动依赖和授权

1. 入口使用本机已登录的 GitHub CLI，或从当前进程读取 GitHub 令牌。不要把令牌写进脚本、终端历史、Git 或文档。
2. 每次构建在内存中新建临时密钥对。仅把随机请求号和公钥传给默认分支的 `local.yml`。工作流将本地依赖包的版本密钥仅加密给该次临时公钥。授权文件保留 1 天。GitHub 中用于保护依赖的主密钥和正式签名私钥都不在同事电脑上。
3. 首次整盘构建从本仓库 `ci-local-1.1.84-r1` 预发布区下载约 5.3 GiB 的加密文件。缓存默认位于 `~/.cache/miniai-s900/1.1.84-r1`，可以通过 `MINIAI_CACHE` 选择缓存根目录。中断后重跑命令可复用已校验的分片。即使已有缓存，每次仍需要 GitHub 授权。
4. 本机校验加密分片、底包、发布签名及桌面文件清单，编译 ARM64 组件并运行离线检查。原签名包重建结果应与 1.1.84 一致。磁盘的写入时间、文件系统和配对 UUID 会影响整盘摘要。
5. 只有成功结束且生成校验清单的文件才是验收候选。输出目录和中间文件可能含可直接运行的未加密内容，须限权保存。不要将任何构建结果或缓存提交到 Git。

仓库维护人员需要保护 `main`、工作流和 Actions 机密。GitHub 是依赖源及授权服务。日常构建不需要任何内网机器在线。GitHub 账号必须具备运行工作流的权限。

分片下载会边写入边计算 SHA-256，只有完整文件才能进入缓存。网络拥挤时可用 `MINIAI_JOBS=4 bash build.sh` 降低并发，默认 18，上限 24。

## 按介质验收

| 结果 | 用途和限制 |
|---|---|
| TF | 原始容量 20 GiB，适配同型硬件和 128 GB 及以上、符合扩容规则的 TF 卡。首次开机自动应用 R2 预设并生成独立身份 |
| SSD、eMMC | 同一次运行生成的 20 GiB SSD 和 3 GiB eMMC 镜像必须配套。eMMC 负责内核和引导，正常桌面只在 NVMe 上运行。启动脚本先核对配套卷及文件，再执行首次硬盘绑定。针对 512 字节逻辑扇区、容量在 225000000 至 4294967296 扇区之间的 NVMe 设计了扩容规则。实体机验证前禁止用于量产 |
| 桌面升级包 | 复现已签名的 1.1.84。它不能代替新版本签发。软件内部的旧路径名保留以匹配原始签名 |

离线检查覆盖 GPT、文件系统、ARM64 用户态、首启初始化和模拟扩容。SSD 测试覆盖异常盘、卷配错、绑定和启动重试。物理断电、实际内核切换、HDMI、启动介质优先级和真实扩容需要单独实机验收。不要把不同批次的 SSD 和 eMMC 文件混用。

## 维护人员的云端路径

[桌面升级包](https://github.com/miandui123/MINIAI-S900/actions/workflows/desktop.yml)与[整盘候选镜像](https://github.com/miandui123/MINIAI-S900/actions/workflows/images.yml)在 GitHub 临时机器运行，需手动选择 main。整盘任务从独立加密基线重建，验证后发布加密的候选附件。版本标签带有任务编号和尝试序号，区分 TF 与 SSD。不会改动设备、推送 OTA 或写入商店。

本地构建不使用云端候选镜像。若维护人员要恢复云端结果，须有独立保管的 CI84 密钥文件，下载对应候选版本的全部 `.sealed` 文件到新目录。不要下载依赖区文件代替候选附件。运行环境需要 Python 3.10 及以上、cryptography 以及 zstandard 或 zstd。

```bash
gh release download <候选版本标签> -p '*.sealed' -D ./sealed-download
python3 -B ci/unseal.py ./sealed-download /安全目录/CI84.aes /data/new-output
```

## 故障排查

| 现象 | 处理办法 |
|---|---|
| 401、403 或私有库 404 | 运行 `gh auth status` 核对账号、仓库访问和 Actions 权限 |
| GitHub 授权未通过 | 打开脚本输出的任务链接。维护人员检查工作流、默认分支及依赖密钥版本。不要发送任何私钥或令牌 |
| 下载中断或缓存校验失败 | 确认网络后再次执行入口，脚本只重新获取缺失或损坏的分片 |
| 磁盘或挂载失败 | 检查 WSL 2、Linux 分区与 Windows 宿主盘余量。避免在 WSL 1 或受限容器中运行 |
| 修改代码后签名核验报错 | 历史归档锁定已签名的内容。改用 `bash build.sh dev` 或 `bash build.sh dev-ssd` 生成开发版。客户版本需独立签发 |
