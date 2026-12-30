# 在本地构建修改后的系统

> 公开仓库的 TF、SSD 整盘请按 [R2 说明](R2.md) 准备离线材料，开发目标可选 dev 或 dev-ssd。以下 GitHub 授权和单独桌面构建步骤仅适用于私有授权环境。

在 Ubuntu 22.04 x86-64 或 WSL 2 Ubuntu 里安装 Git 和 GitHub CLI，使用有私有库访问和 Actions 运行权限的账号。构建整盘需要 sudo、loop 和独立挂载命名空间。建议在 Linux 文件系统保留 40 GiB 可用空间，两套整盘同时保留建议至少 60 GiB。

```bash
gh auth login
gh repo clone miandui123/MINIAI-S900
cd MINIAI-S900
bash build.sh test
```

在当前工作区修改源码后，按目标选择一条命令。测试本地修改无需提交或推送。

| 要做的事 | 命令 | 主要输出 |
|---|---|---|
| 先检查桌面包、升级和回退 | `bash build.sh test` | DEV 桌面包、测试清单、校验文件 |
| 只构建测试桌面包 | `bash build.sh dev-desktop` | 和 test 相同，包含回退验证 |
| TF 测试镜像 | `bash build.sh dev` | MINIAI-S900-DEV-tf-R2.img |
| SSD 和引导盘 | `bash build.sh dev-ssd` | MINIAI-S900-DEV-ssd-R2.img 和 MINIAI-S900-DEV-emmc-R2.img，必须成套使用 |

默认目标为 `~/MINIAI-S900-builds/命令名-时间/out/`。可指定尚不存在的目录，例如 `bash build.sh dev "$HOME/builds/try-001"`。进入对应 out 目录执行 `sha256sum -c SHA256SUMS`。不会自动写盘。

## 如何确认改动已进入镜像

1. 例如修改 `desktop/signed/payload/desktop.css` 中的桌面图标阴影。直接编辑源文件，保留生成的清单、历史签名和公钥。
2. 执行 `bash build.sh dev`。脚本校验签名底包、生成工作副本、重建桌面清单和服务所需摘要，然后在隔离环境演练更新。
3. 查看 `out/DEV-info.json` 的 changed 字段，确认目标路径。该列表包括构建器自动调整的文件。构建时会回读系统层文件、核对权限，并用 QEMU 运行桌面检查和首启模拟。
4. 例如可在仓库根目录运行下列命令比对源文件与包内副本。将 out 指向本次开发输出。

```bash
out="$HOME/builds/try-001/out"
tar xOzf "$out/DEV-desktop.tar.gz" s800-desktop-v11/payload/desktop.css | cmp - desktop/signed/payload/desktop.css
```

支持清单内已有文件。桌面文件映射在 `update/package.json`，系统层映射在 `config/overlay.json`。修改未映射的文件不会让它自动进入镜像。增加程序、变更二进制、设备绑定模板、服务引导器、内核或分区布局需要单独适配，不要直接改旧摘要来放行。开发版使用 1.1.9001 作为实验版本号，与客户更新隔离。开发镜像上的软件和独立身份测试流程沿用底包。

## 签名与发布边界

- 开发时无需人为签名。每轮构建在内存中创建新的测试密钥，输出只含公钥、测试签名和校验材料。没有正式签名接口。测试机之间及不同构建之间不会互相信任。需要更换开发版时重新刷入整盘。
- 已发设备保留原公钥、验签、当前版本和基础清单检查。DEV 包不能用于客户更新。开发流程不向商店或 OTA 服务发送文件。
- 推送 main 的代码变化会触发 [开发验证](https://github.com/miandui123/MINIAI-S900/actions/workflows/development.yml) 的桌面任务。手动可选择 tf、ssd 或 both。勾选 sample_change 后只在临时检出修改阴影颜色并回读。工作流只上传开发清单与摘要。下载可刷写的开发镜像请在本地构建。
- 复现 1.1.84 仍使用 [原版归档流程](ACTIONS.md)。恢复凭据和发布私钥不要放入仓库或构建目录。

## 深度验收

普通开发命令在临时目录调用底包自带的 Linux 更新器，测试拒绝异签、篡改、版本倒退、前版不匹配和重放。测试时模拟服务与会话，实际交换目录、恢复受管文件并校验字节和权限。若新版管理的路径超出旧更新器的备份清单，验收报错。

需要进一步验证时，使用干净检出和可信的 1.1.84 TF 镜像，另备开发版的 out 目录。执行下列命令会将镜像只读挂载，在无网络、独立挂载空间下运行镜像内 ARM64 Python、发布校验器、桌面安装及恢复程序。请只测试已审查的代码。

```bash
sudo unshare -m -n --propagation private bash tests/arm_upgrade.sh "$stock_image" "$dev_out"
```

实际 HDMI、图形服务和电源重启仍需样机验收。历史回退专题及命令见[验收记录](VALIDATION.md)。
