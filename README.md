# Firefly RK3399 (初版) · Armbian 音频与墨水屏系统

简体中文 | [English](README.en.md)

本项目整理了 **Firefly RK3399 初版开发板** 在 [ophub/amlogic-s9xxx-armbian](https://github.com/ophub/amlogic-s9xxx-armbian/) 维护的主线内核 Armbian 系统（测试基线 `6.18.66-ophub`）上的完整硬件适配与软件方案，涵盖：

- **设备树（DTS / Overlay）修复**：解决初版板载 Wi-Fi（SDIO0 限频 50 MHz）、RT5640 音频供电与电压域映射（LDO1/LDO7 修正及 HDMI 0.9V 供电指向修正），以及 42-pin 扩展排针 SPI1 墨水屏节点，附带内核升级 DTB 哈希校验钩子。
- **RT5640 内核驱动修复（DKMS）**：修复 `simple-card` 场景下 MCLK 频率同步与 I2C 上电探测重试问题。
- **多协议网络音频接收 + Web 控制面板（端口 8787）**：集成 AirPlay（`shairport-sync`）、DLNA（`gmediarender`）和蓝牙 A2DP 接收（`BlueZ` + `BlueALSA`），支持三路曲目/歌词/音量与播放控制（上一曲/播放暂停/下一曲）、蓝牙配对与已配对设备管理、独立输出声卡与采样率/位深转换、USB DAC 热插拔自动回退与恢复、相册预览与删除、BME280 24 小时环境趋势图、面板 LED 控制及 HTTPS 反向代理访问。
- **7.5 英寸三色墨水屏（GDEY075Z08 / UC8179）+ BME280 环境传感器**：支持天气（实时 + AQI + 逐小时 + 六日预报 + 断网缓存降级）、农历日历与节气、历史上的今天、「正在播放」音频联动页、24 小时室内温湿度趋势曲线页、全屏三色相框及夜间免打扰静默刷新。
- **板载红外遥控器控制（`ir/`）**：利用 Firefly RK3399 原生红外接收头，免 `lircd` 支持任意 NEC / RC-5 / RC-6 / Sony / JVC 家用遥控器一键学习（`sudo firefly-ir-learn`），物理遥控播放暂停、切歌、音量、墨水屏换页、蓝牙配对和 LED。

## 墨水屏实拍/渲染效果

| 天气与逐小时预报 | 农历日历与节气 | 历史上的今天 |
| :---: | :---: | :---: |
| ![天气](docs/images/epd-weather.png) | ![日历](docs/images/epd-calendar.png) | ![历史上的今天](docs/images/epd-history.png) |

## 目录结构

| 路径 | 说明 | 详细文档 |
|---|---|---|
| `install.sh` | 一键/模块化安装脚本（支持交互菜单、命令行选项与 `--dry-run` 预演） | 见下文「一键安装脚本」 |
| `dts/` | 反编译基线 DTS、完整定制 DTS、差异补丁 `wifi50-rt5640.patch` 及 `overlays/` 覆盖层与离线校验脚本 | [dts/README.md](dts/README.md) · [dts/overlays/README.md](dts/overlays/README.md) |
| `codec-fix/` | 本地修改版 `snd-soc-rt5640` 源码、Kbuild 与 DKMS 配置 | [codec-fix/README.md](codec-fix/README.md) |
| `panel/` | Web 控制面板（`panel.py` + 前端）、蓝牙配对与输出脚本、ALSA 格式转换配置、Wi-Fi 模块参数与 systemd 服务单元 | [panel/README.md](panel/README.md) |
| `epd/` | 7.5 寸墨水屏底层驱动（`epd-test.c`）、SPI1 绑定脚本、BME280 读取（`sensor.py`）、页面渲染服务（`display.py`）与 systemd 单元 | [epd/README.md](epd/README.md) |
| `ir/` | 板载红外遥控守护进程（`ir-remote.py`）、按键学习向导（`firefly-ir-learn`）、协议初始化脚本与 systemd 单元 | [ir/README.md](ir/README.md) |
| `boot-templates/` | 脱敏后的 `extlinux.conf`、`armbianEnv.txt`、`fstab` 配置模板 | 见下文「快速部署流程」 |

## 硬件与系统前提

- **主板**：Firefly RK3399 **初版**（注意：不同硬件版本的 PMIC LDO 供电分配可能不同，**务必先核对原理图与原始 DTB**，切勿直接盲刷到其他版本主板）。
- **系统**：基于 [ophub/amlogic-s9xxx-armbian](https://github.com/ophub/amlogic-s9xxx-armbian/) 的 Armbian 主线内核固件（测试环境 `6.18.66-ophub`）。
- **可选外设**：
  - 7.5 英寸红黑白三色墨水屏（`GDEY075Z08`，控制器 `UC8179`，800×480），接 42-pin 排针 SPI1 + GPIO。
  - `BME280` 温湿度气压传感器（I2C 地址 `0x76`，接 42-pin 排针 `Pin 25/26` `/dev/i2c-4`）。

## 一键安装脚本

仓库提供模块化安装脚本 `install.sh`，既支持交互式菜单，也支持按需传参安装（并支持 `--dry-run` 预演命令而不修改系统）：

```bash
git clone https://github.com/fulracoco/firefly-rk3399-armbian.git
cd firefly-rk3399-armbian

# 方式 1：交互式菜单（可选择硬件基础修复 / 仅音频面板 / 仅墨水屏 / 完整音频 / 全部组件 / 自定义）
sudo bash install.sh

# 方式 2：命令行按需组合安装
sudo bash install.sh --all-audio --code 123456   # DTS/Wi-Fi + RT5640 DKMS + 音频与 Web 面板
sudo bash install.sh --all --code 123456         # 全部组件（含墨水屏与 SPI1 Overlay）
sudo bash install.sh --dts --with-spi1 --epd     # 仅设备树（含 SPI1）与墨水屏服务
sudo bash install.sh --check                     # 一键自检 DTB / 声卡 / 服务 / 墨水屏 / BME280
sudo bash install.sh --uninstall                 # 卸载已部署服务与脚本
bash install.sh --all --dry-run                  # 仅预演将执行的命令，不改动系统
```

> **安全说明**：`install.sh` 会自动校验基础 DTB 的 SHA-256（不匹配时暂停提示），不会覆盖已有的 `/etc/firefly-panel/code` 访问码，也不会直接改写 `/boot/extlinux/extlinux.conf`（避免破坏你的分区 UUID 与回退入口）。

## 快速部署流程（手动参考）

推荐按以下顺序在板端逐步部署和验证，每一步均建议保留 SD 卡与原版启动项作为回退手段：

1. **修复设备树（Wi-Fi + RT5640 供电 + 可选 SPI1）**
   参考 [dts/README.md](dts/README.md) 编译并验证合并后的 DTB（或使用 `dts/overlays/verify.sh` 进行离线合并与一致性核验），将产物放到 `/boot/dtb/rockchip/`。
2. **更新启动配置**
   参考 `boot-templates/` 中的模板，使用 `blkid` 查出你自己的分区 UUID，替换 `<ROOT_UUID>` 和 `<BOOT_UUID>` 后写入 `/boot/extlinux/extlinux.conf`、`/boot/armbianEnv.txt` 和 `/etc/fstab`（保留原版 `FDT` 入口以便回退）。
3. **安装 Wi-Fi 参数与 RT5640 驱动模块**
   - 复制 `panel/modprobe/brcmfmac.conf` 到 `/etc/modprobe.d/`。
   - 参考 [codec-fix/README.md](codec-fix/README.md) 通过 DKMS 编译安装 `snd-soc-rt5640` 模块，重启后确认 `aplay -l` 能识别 `rockchiprt5640c`。
4. **部署音频接收服务与 Web 控制面板**
   参考 [panel/README.md](panel/README.md) 安装依赖、创建 `fireflypanel` 用户和 `/etc/firefly-panel/code` 访问码，部署 ALSA 配置与 systemd 单元，启动后访问 `http://<板子IP>:8787`。
5. **（可选）部署 7.5 寸墨水屏与 BME280 服务**
   参考 [epd/README.md](epd/README.md) 接线、编译 `epd-test`、合并 `firefly-epd-spi1.dtbo` 并启用 `firefly-epd.service`。

## 致谢

- 感谢 [ophub/amlogic-s9xxx-armbian](https://github.com/ophub/amlogic-s9xxx-armbian/) 长期维护面向 Rockchip / Amlogic / Allwinner 等开发板的主线内核 Armbian 镜像与内核更新，本项目全部适配与测试均基于该项目的 Armbian 系统完成。

## 许可证

- 本仓库原创脚本、Web 面板、墨水屏程序及文档采用 **MIT License**（见 [LICENSE](LICENSE)）。
- `codec-fix/` 目录下的 RT5640 驱动源码派生自 Linux 内核 ASoC 驱动，遵循 **GPL-2.0** 协议。
- `panel/src/marks.svg` 使用 Lucide / Feather 图标，遵循 **ISC / MIT** 协议（见 [panel/src/LICENSE](panel/src/LICENSE)）。
