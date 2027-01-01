# Web 控制面板与多协议音频接收系统

本模块在 Firefly RK3399 上提供三路网络/无线音频接收服务，以及一个轻量级零外部 Web 框架依赖的 Python 控制面板（默认监听端口 **8787**）。

## 功能概览

- **三路独立音频接收**：
  - **AirPlay**：`shairport-sync`
  - **DLNA**：`gmediarender`
  - **蓝牙 A2DP 音频接收**：`BlueZ` + `BlueALSA` + 自动配对代理 `bt-agent.py`
- **动态路由与格式转换**：
  - 网页端可分别为三路服务切换输出声卡（板载 `rockchiprt5640c`、HDMI 或 USB DAC），并选择目标采样率（原始 / 44.1k / 48k / 88.2k / 96k / 176.4k / 192k）与位深（`AUTO` / `S16_LE` / `S24_LE` / `S24_3LE` / `S32_LE`）。
  - 通过 `systemd.path` 监听 `/var/lib/firefly-panel/{airplay,dlna,bluetooth}` 文件变更，自动平滑重启对应音频服务。
- **蓝牙安全配对与设备管理**：默认关闭可发现与可配对状态，需在面板中手动开启（120 秒超时自动关闭，仅允许音频相关 UUID）；面板支持查看蓝牙曲目、调节音量、播放控制以及断开/移除已配对设备。
- **三路播放控制与相册管理**：AirPlay、DLNA、蓝牙均支持在网页端执行上一曲 / 播放暂停 / 下一曲；墨水屏相册支持缩略图预览、切换与单张删除。
- **USB DAC 热插拔自动回退/恢复**：内置 `udev/99-firefly-audio.rules` 与 `scripts/firefly-audio-hotplug`，拔出 USB DAC 时自动将受影响路由回退到板载 `rockchiprt5640c,0`，重新插回后自动恢复原 DAC 路由。
- **系统监控与外设管理**：查看 CPU/GPU 温度、负载、内存/磁盘占用、BME280 24 小时温湿度曲线、板载 `work` LED 开关，支持 HTTPS 反向代理同源访问。

## 安装依赖

```bash
sudo apt update
sudo apt install -y \
  shairport-sync gmediarender bluez bluez-alsa-utils \
  python3 python3-dbus python3-gi alsa-utils
```

## 部署步骤

### 1. 创建专用账户与访问码

```bash
# 创建无登录 shell 的运行用户
sudo useradd --system --no-create-home --user-group fireflypanel

# 创建访问码（面板登录密码，请替换为你自己的 4~8 位数字或访问码）
sudo mkdir -p /etc/firefly-panel
printf '%s\n' '123456' | sudo tee /etc/firefly-panel/code >/dev/null
sudo chown root:root /etc/firefly-panel/code
sudo chmod 600 /etc/firefly-panel/code

# 初始化状态目录与默认路由
sudo mkdir -p /var/lib/firefly-panel
sudo cp defaults/airplay defaults/bluetooth defaults/dlna /var/lib/firefly-panel/
sudo chown -R fireflypanel:fireflypanel /var/lib/firefly-panel
sudo chmod 750 /var/lib/firefly-panel
```

### 2. 部署程序与系统配置

```bash
# 面板与蓝牙脚本
sudo mkdir -p /usr/local/lib/firefly-panel
sudo cp src/* /usr/local/lib/firefly-panel/

# ALSA 格式转换配置与 RT5640 混音器状态
sudo cp alsa/96-firefly.conf /etc/alsa/conf.d/
sudo cp alsa/asound.state /var/lib/alsa/asound.state
sudo alsactl restore

# Wi-Fi 模块参数（如使用板载 brcmfmac）
sudo cp modprobe/brcmfmac.conf /etc/modprobe.d/
```

### 3. 安装并启用 systemd 服务

```bash
# 复制主单元与 drop-in 覆盖配置
sudo cp systemd/*.service systemd/*.path systemd/*.timer /etc/systemd/system/
sudo mkdir -p \
  /etc/systemd/system/bluealsa.service.d \
  /etc/systemd/system/bluealsa-aplay.service.d \
  /etc/systemd/system/gmediarender.service.d \
  /etc/systemd/system/shairport-sync.service.d

sudo cp systemd/bluealsa.service.d/* /etc/systemd/system/bluealsa.service.d/
sudo cp systemd/bluealsa-aplay.service.d/* /etc/systemd/system/bluealsa-aplay.service.d/
sudo cp systemd/gmediarender.service.d/* /etc/systemd/system/gmediarender.service.d/
sudo cp systemd/shairport-sync.service.d/* /etc/systemd/system/shairport-sync.service.d/

sudo systemctl daemon-reload
sudo systemctl enable --now \
  firefly-panel.service \
  firefly-bt.service \
  firefly-airplay.path \
  firefly-dlna.path \
  firefly-bluetooth.path \
  firefly-led.path \
  firefly-led.timer \
  shairport-sync.service \
  gmediarender.service \
  bluealsa.service \
  bluealsa-aplay.service
```

## 访问与使用

1. 在局域网浏览器打开 `http://<板子IP>:8787`。
2. 输入你在 `/etc/firefly-panel/code` 中设置的访问码登录（首次登录后可在页面中修改 PIN）。
3. 若需调整板载耳机/扬声器增益，可使用 `alsamixer` 调好后执行 `sudo alsactl store` 保存。

## 可选进阶音频扩展

当前 ALSA 路由机制（`plughw:` / `ff<rate>_<fmt>:`）可按需扩展以下组件：

- **Spotify Connect**：安装 `librespot` 并将输出设备指向 `plughw:rockchiprt5640c,0` 或指定 USB DAC。
- **多房间同步播放**：配合 `snapclient`（Snapcast）或 `squeezelite` 接入局域网多房间音频系统。
- **软件 EQ / 房间声学校准**：在 ALSA 输出链前接入 `CamillaDSP`（使用 `snd-aloop` 环回设备）实现参数均衡与分频。
