# 7.5 英寸三色墨水屏（GDEY075Z08 / UC8179）与 BME280 显示服务

本模块用于驱动 **7.5 英寸 800×480 红黑白三色墨水屏**（`GDEY075Z08`，控制器 `UC8179`）并读取 `BME280` 室内温湿度/气压传感器，支持通过 `panel/` 网页端实时切换显示内容。

## 支持页面与特性

- **天气页（`weather`）**：接入 Open-Meteo 预报与空气质量 API（自动时区 `timezone=auto`），展示当前实况、US AQI、逐 6 小时预报、未来 6 日预报及室内 BME280 温湿度气压；断网时自动降级展示上次成功缓存并标注「缓存」。
- **农历日历页（`calendar`）**：月历、农历、二十四节气、法定节假日/调休标记与干支生肖。
- **历史上的今天（`history`）**：基于本地 `history.json` 时间轴展示每日历史事件。
- **正在播放页（`nowplaying`）**：读取音频面板实时状态，展示 AirPlay / DLNA / 蓝牙当前播放曲目与歌手，并支持开启「播放音乐时自动切屏联动」。
- **室内环境趋势页（`sensor`）**：每 15 分钟记录一次 BME280 数据（保留最近 24 小时 / 96 个采样点），在墨水屏绘制温度（红线）与湿度（黑线）变化曲线。
- **相框页（`photo`）**：支持从 Web 面板上传图片、抖动转换、缩略图预览/删除与多图轮播。
- **轮播模式（`alternate`）与夜间静默时段**：按自定义分钟数轮换页面，支持配置夜间静默时段（如 `23:00`–`07:00`）暂停定时自动刷新以保护屏幕。

## 硬件接线（Firefly RK3399 42-pin 扩展排针）

### 墨水屏（SPI1 + GPIO v2）

驱动程序 `epd-test.c` 使用 Linux GPIO v2 字符设备接口；加载 `dts/overlays/firefly-epd-spi1.dts` 后自动使用硬件 SPI1（1 MHz，模式 0）传输图像，并保留软件 GPIO 控制 CS/DC/RST/BUSY；未加载 SPI1 Overlay 时会自动回退到纯 GPIO bit-bang。

| 墨水屏引脚 | 42-pin 排针脚号 | RK3399 GPIO 编号 | 说明 |
|---|---|---|---|
| `CS` | Pin 27 | `gpio1:10` (`/dev/gpiochip1` offset 10) | 软件片选（低有效） |
| `CLK` / `SCK` | Pin 28 | `gpio1:9` (`SPI1_CLK`) | SPI 时钟 |
| `MOSI` / `DIN` | Pin 30 | `gpio1:8` (`SPI1_TXD`) | SPI 数据输出 |
| `BUSY` | Pin 29 | `gpio1:7` (`/dev/gpiochip1` offset 7) | 忙状态输入（低电平表示忙） |
| `RST` | Pin 13 | `gpio3:24` (`/dev/gpiochip3` offset 24) | 复位（低有效） |
| `DC` | Pin 15 | `gpio3:26` (`/dev/gpiochip3` offset 26) | 数据/命令选择 |
| `VCC` / `GND` | 3.3V / GND | — | **注意：仅接 3.3V** |

### BME280 环境传感器（42-pin 排针 J21 · I2C4）

- 总线：`/dev/i2c-4`（3.0 V 逻辑电平，与 3.3 V BME280 模块直接兼容）
- I2C 地址：`0x76`（模块 `SDO` 接地；若 `SDO` 接 `3.3V` 地址为 `0x77`，可修改 `sensor.py` 中的 `0x76`）

| BME280 引脚 | 42-pin 排针脚号 | 排针定义 / RK3399 GPIO | 电平 / 说明 |
|---|---|---|---|
| `VCC` / `VIN` | Pin 7 | `VCC3V3_SYS` | **3.3 V**（切勿接 5 V / 12 V） |
| `GND` | Pin 21 或 Pin 22（或 Pin 8） | `GND` | 地线 |
| `SDA` | Pin 25 | `I2C4_SDA`（`GPIO1_B3`） | 3.0 V 数据线 |
| `SCL` | Pin 26 | `I2C4_SCL`（`GPIO1_B4`） | 3.0 V 时钟线 |

> 如未接传感器，页面底栏会自动降级显示「室内传感器暂不可用」，不影响墨水屏刷新。接线后可用 `sudo i2cdetect -y 4` 验证能否扫到 `76`（注意 `i2c4` 上同时挂有板载 Type-C 控制器 `0x22`）。

### 42-pin 排针（J21）局部接线示意图

```text
          奇数脚 (Odd)                       偶数脚 (Even)
       ┌──────────────────────────┬──────────────────────────┐
Pin  7 │ VCC3V3_SYS (3.3V) ──►VCC │ GND ──────────────► GND  │ Pin  8
  ...  │ ...                      │ ...                      │  ...
Pin 13 │ GPIO3_D0 ──────────► RST │ I2S0_LRCK_RX             │ Pin 14
Pin 15 │ GPIO3_D2 ──────────► DC  │ I2S0_SDI0                │ Pin 16
  ...  │ ...                      │ ...                      │  ...
Pin 21 │ GND ───────────────► GND │ GND                      │ Pin 22
Pin 23 │ I2C1_SDA (1.8V)          │ I2C1_SCL (1.8V)          │ Pin 24
Pin 25 │ I2C4_SDA ───► BME280 SDA │ I2C4_SCL ───► BME280 SCL │ Pin 26
Pin 27 │ SPI1_CSn0 ─────────► CS  │ SPI1_CLK ──────────► CLK │ Pin 28
Pin 29 │ SPI1_RXD ─────────► BUSY │ SPI1_TXD ─────────► MOSI │ Pin 30
       └──────────────────────────┴──────────────────────────┘
```

> **注意**：`Pin 23/24` 是 **1.8 V** 电平的 `I2C1`，请勿误接；BME280 必须接在 **3.0 V** 电平的 `Pin 25/26`（`I2C4`）。墨水屏与 BME280 可共用 `Pin 7 (3.3V)` 与任意 `GND` 脚。

## 编译与部署

### 1. 安装依赖

```bash
sudo apt install -y gcc python3-pil fonts-dejavu-core fonts-wqy-zenhei
pip3 install --break-system-packages lunar-python
```

### 2. 编译底层驱动 `epd-test`

```bash
gcc -O2 -Wall -o epd-test epd-test.c
sudo install -m 755 epd-test /usr/local/bin/epd-test
```

部署前建议先进行空跑与引脚/BUSY 线检查：

```bash
# 模拟时序测试（不操作硬件）
epd-test --dry-run

# 检查 GPIO 占用情况
sudo epd-test --check

# 观察 BUSY 引脚电平 5 秒
sudo epd-test --busy

# 发送三色测试条纹验证实际刷新
sudo epd-test --test
```

### 3. 部署显示脚本与 systemd 服务

```bash
sudo mkdir -p /usr/local/lib/firefly-epd
sudo cp display.py sensor.py history.json /usr/local/lib/firefly-epd/
sudo install -m 755 epd-spi-bind /usr/local/lib/firefly-epd/epd-spi-bind

sudo cp systemd/firefly-epd.service systemd/firefly-epd-spi.service /etc/systemd/system/
sudo mkdir -p /etc/systemd/system/firefly-epd.service.d
sudo cp systemd/firefly-epd.service.d/spi1.conf /etc/systemd/system/firefly-epd.service.d/

sudo systemctl daemon-reload
sudo systemctl enable --now firefly-epd.service
```

> **提示**：如已合并 `firefly-epd-spi1.dtbo`，`firefly-epd-spi.service` 会在启动前将 `spi1.0` 绑定到 `spidev` 并放行 `/dev/spidev1.0` 设备权限，单帧图像传输耗时可大幅缩短。
