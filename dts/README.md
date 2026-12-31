# 设备树（DTS）调整说明

本目录记录了针对 **Firefly RK3399 初版** 在主线内核 Armbian 上的设备树修复内容。

> **警告**：PMIC 电源轨（LDO）调整与主板硬件版本强相关。以下修改仅针对经过实机与原理图核验的 **Firefly RK3399 初版**，切勿直接用于其他修订版本或其他 RK3399 开发板。

## 文件说明

| 文件 | 说明 |
|---|---|
| `rk3399-firefly.dts` | 从原始 `/boot/dtb/rockchip/rk3399-firefly.dtb` 反编译得到的基线 DTS |
| `rk3399-firefly-wifi50-rt5640.dts` | 应用 Wi-Fi 限频与 RT5640 供电修复后的完整 DTS |
| `wifi50-rt5640.patch` | 上述两份 DTS 的 `diff` 差异补丁 |
| `overlays/` | 模块化设备树覆盖层源码（`.dts`）及离线合并验证脚本（`verify.sh`） |

## 调整项详解

### 1. 板载 Wi-Fi SDIO0 限频至 50 MHz（`firefly-wifi50.dts`）

- **问题**：主线 DTB 中 `sdio0`（`mmc@fe310000`）默认 `max-frequency = <0x8f0d180>`（150 MHz），初版板载 Wi-Fi 容易出现 SDIO 通信不稳定或掉线。
- **修改**：将 `max-frequency` 降至 `<0x2faf080>`（50 MHz），并配合 `panel/modprobe/brcmfmac.conf`（`options brcmfmac feature_disable=0x282000`）使用。

### 2. RT5640 音频与 HDMI 供电映射修正（`firefly-rt5640-power.dts`）

初版 Firefly RK3399 的 RK808 PMIC 电源轨分配与主线 DTB 存在错位：

| 节点 / 属性 | 原始主线 DTB | 初版实机修正后 | 说明 |
|---|---|---|---|
| `PMIC LDO_REG1` | `vcca1v8_codec` (1.8 V) | `vcc1v8_dvp` (1.8 V) | LDO1 实际供给 DVP |
| `PMIC LDO_REG7` | `vcca0v9_hdmi` (0.9 V) | `vcca1v8_codec` (1.8 V) | LDO7 实际供给 RT5640 Codec，电压由 0.9 V 修正为 1.8 V |
| `io-domains` -> `audio-supply` | 指向 LDO1 (`0x9c`) | 指向 LDO7 (`0xb9`) | 音频 IO 电压域跟随修正后的 Codec 1.8 V 电源 |
| `hdmi@ff940000` -> `avdd-0v9-supply` | 指向 LDO7 (`0xb9`) | 指向 `vcca_0v9` (`0x1e`) | 避免 HDMI 0.9 V 引脚被错误接入 1.8 V |

> **注意**：通过 Overlay 合并时，基线 DTB 的符号名仍保留原义（`&vcca0v9_hdmi` 指向已改为 1.8 V 的 LDO7）。请勿再按旧符号名叠加其他供电补丁。

### 3. SPI1 墨水屏节点（`overlays/firefly-epd-spi1.dts`）

- 启用 `spi1`，复用 `spi1_clk` 与 `spi1_tx`（硬件片选不占用，由 `epd-test` 使用软件 GPIO 控制 CS），挂载 `display@0`（`compatible = "gooddisplay,gdey075z08"`，`spi-max-frequency = <1000000>`）。
- 该节点由 `epd/epd-spi-bind` 在开机时绑定到 `spidev` 驱动，生成 `/dev/spidev1.0`。

## 编译与部署方式

### 方式 A：使用 Overlay 离线合并（推荐）

详见 [overlays/README.md](overlays/README.md)。使用 `dtc` 与 `fdtoverlay` 将需要的 `.dtbo` 合并到原版 `rk3399-firefly.dtb` 生成新的 `.dtb`（例如 `rk3399-firefly-wifi50-rt5640.dtb`），再在 `/boot/extlinux/extlinux.conf` 中通过 `FDT` 指定。

如果同时需要墨水屏硬件 SPI1，可在合并命令末尾追加 `firefly-epd-spi1.dtbo`：

```bash
dtc -@ -I dts -O dtb -o firefly-wifi50.dtbo overlays/firefly-wifi50.dts
dtc -@ -I dts -O dtb -o firefly-rt5640-power.dtbo overlays/firefly-rt5640-power.dts
dtc -@ -I dts -O dtb -o firefly-epd-spi1.dtbo overlays/firefly-epd-spi1.dts

fdtoverlay -i /boot/dtb/rockchip/rk3399-firefly.dtb \
  -o /boot/dtb/rockchip/rk3399-firefly-wifi50-rt5640.dtb \
  firefly-wifi50.dtbo firefly-rt5640-power.dtbo firefly-epd-spi1.dtbo
```

### 方式 B：直接编译完整 DTS

```bash
dtc -I dts -O dtb -o rk3399-firefly-wifi50-rt5640.dtb rk3399-firefly-wifi50-rt5640.dts
sudo cp rk3399-firefly-wifi50-rt5640.dtb /boot/dtb/rockchip/
```

> **提示**：当前启动入口为 `/boot/extlinux/extlinux.conf`，仅在 `/boot/armbianEnv.txt` 中填写 `user_overlays` 不一定会被 U-Boot 的 extlinux 入口加载，因此建议离线合并为独立 `.dtb` 并在 `extlinux.conf` 中保留原版回退入口。
