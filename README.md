# MINIAI-S900

## 修改代码后构建测试镜像

在 x86-64 Ubuntu 22.04 或 WSL 2 的 Ubuntu 中，用可访问私有仓库并运行 Actions 的账号登录 GitHub CLI。建议预留 40 GiB。首次运行会用 sudo 安装缺少的构建工具，下载约 5.3 GiB 的加密依赖。已有代码时直接执行最后一行。

```bash
gh auth login
gh repo clone miandui123/MINIAI-S900
cd MINIAI-S900
bash build.sh dev
```

| 需要的文件 | 本地命令 |
|---|---|
| 按工作区源码生成 TF 测试镜像 | `bash build.sh dev` |
| 按工作区源码生成 SSD 和配套 eMMC 测试镜像 | `bash build.sh dev-ssd` |
| 验证桌面开发包和升级回退，不构建整盘 | `bash build.sh test` 或 `bash build.sh dev-desktop` |
| 原版 1.1.84 的 TF、SSD 配套盘、桌面归档复现 | 分别用 `bash build.sh`、`bash build.sh ssd`、`bash build.sh desktop` |

可用第二个参数指定仓库外的新目录。默认结果在 `~/MINIAI-S900-builds/目标-时间/out/`，同时写入 SHA256SUMS。脚本只生成文件，不会自动写卡。详见[同事构建和验收](docs/ACTIONS.md)。

开发命令直接读取已映射的源码，未提交的修改也能测试。每次自动生成仅用于该次演练的临时身份，开发者不接触正式私钥。DEV 镜像只用于可重刷的测试机。不得交付、上架或混用客户更新通道。详见[开发范围、回读和回退测试](docs/DEVELOPMENT.md)。

从当前 `main` 分支构建。历史标签 `v1.1.84` 是归档时的代码，未包含后续的自动下载工具。本地构建需联网访问 GitHub，无需连接开发电脑、样机、NAS 或公司内网。镜像为待实机验收的候选版本。

## 版本基线

行胜数字桌面系统 1.1.84 的私有维护工程。基线取自 19 号 SSD 桌面、配套 eMMC 引导脚本和完成首次初始化之前的 TF 测试底包。内部路径保留已有组件名，以兼容更新签名和应用安装记录。

## 能从这里构建什么

- 复现 1.1.84 的桌面升级包。构建器按原始顺序打包源码和 44 个外部资源，验证发布签名、文件清单与整包摘要。私钥不参与复现。
- 输出 SSD、eMMC 维护引导和 TF 三组代码。SSD 绑定使用外置参数。请勿将一台设备的绑定文件用于其他设备。
- 在一份校验通过的干净 TF 底包副本上重新安装 TF 代码，再用 ARM64 模拟环境验证。
- 交叉编译按键服务、SSD 根目录切换程序和测试工具。

本仓库不含系统镜像、OpenWrt 内核与引导器的完整上游源码、第三方应用包、预编译图形组件、账号资料或签名私钥。完整镜像构建依赖外置底包。已签名版本的复现与下一版正式签发分开进行。

## 入口

| 路径 | 用途 |
| --- | --- |
| `config/overlay.json` | 按目标路径记录源码、权限、SHA-256，区分通用、SSD、TF、eMMC |
| `desktop/`、`assets/` | 桌面外壳、窗口、图标样式、输入法和办公集成 |
| `firmware/`、`boot/`、`drivers/` | OpenWrt 定制、SSD 启动与故障保护、按键和设备支持 |
| `settings/`、`services/`、`store/` | 设置、后台服务和商店客户端 |
| `update/` | 发布清单、验签公钥、归档顺序与更新器 |
| `native/` | ARM64 组件与本地原生补丁源码 |
| `image/`、`tools/`、`tests/` | 构建、文件审查、实机差异检查、离线测试 |

查找改动时先看 [路径映射](config/overlay.json)。相同内容只保存一份源码，例如正式桌面的主程序位于 [shell.py](desktop/signed/payload/shell.py)。

- [离线维护与历史基线复核](docs/BUILD.md)
- [本次验证记录](docs/VALIDATION.md)

## 分支与交付

`main` 保存已复核的交付基线，`develop` 用于后续开发，`release` 用于候选版验收。标签 `v1.1.84` 记录本次归档的源码状态。更新 Git 分支或标签不会触发设备升级。

改动时先在开发分支工作。进入候选分支前核对差异、复测并扫描暂存区。正式签名清单只能由授权发布流程生成。修改签名覆盖的文件后，旧版逐字节复现检查应当拒绝放行。
