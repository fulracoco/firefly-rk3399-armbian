# RT5640 音频编解码器驱动修复（DKMS）

本目录包含针对 Firefly RK3399 初版板载 `RT5640` 音频芯片修改后的内核驱动源码与 DKMS 构建配置（许可证为 **GPL-2.0**）。

## 修改要点

对比主线内核 `sound/soc/codecs/rt5640.c`，主要做了两处针对性修复：

1. **同步设置 MCLK 频率（`rt5640_set_dai_sysclk`）**
   - 当 `clk_id == RT5640_SCLK_S_MCLK` 且 `freq != 0` 时，主动调用 `clk_set_rate(rt5640->mclk, freq)`，确保不同采样率（44.1 kHz / 48 kHz 等）下主时钟正确切换；
   - 当 `simple-card` 释放最后一个音频流并传入 `freq == 0` 时直接返回 `0`，避免报错。
2. **I2C 上电探测重试（`rt5640_i2c_probe`）**
   - 首次读取 `RT5640_VENDOR_ID2` 不匹配时，等待 `60~100 ms` 后重试一次，避免上电时序略慢导致探测失败（`-ENODEV`）。

## 使用 DKMS 编译与安装

前提：已安装当前运行内核对应的头文件（`linux-headers-$(uname -r)`）、`build-essential` 与 `dkms`。

```bash
sudo apt install dkms build-essential

# 1. 复制源码到 DKMS 目录
sudo mkdir -p /usr/src/firefly-rt5640-1.0
sudo cp dkms.conf Kbuild rl6231.h rt5640.c rt5640.h /usr/src/firefly-rt5640-1.0/

# 2. 注册、编译并安装模块（自动安装到 /lib/modules/<kernelver>/updates/dkms/）
sudo dkms add -m firefly-rt5640 -v 1.0
sudo dkms build -m firefly-rt5640 -v 1.0
sudo dkms install -m firefly-rt5640 -v 1.0

# 3. 更新模块依赖并重启
sudo depmod -a
sudo reboot
```

## 验证

重启后确认加载的是新编译模块且声卡正常就绪：

```bash
modinfo snd-soc-rt5640 | grep filename
aplay -l
```

预期在 `aplay -l` 中能看到 `rockchiprt5640c`。若更换或升级内核，DKMS 会尝试自动重编；如遇内核 API 变更导致编译失败，需基于新内核版本的 `rt5640.c` 重新移植上述两处修改。
