# 板载红外遥控器控制（gpio-ir-receiver）

Firefly RK3399 板载红外接收头在主线设备树中已原生启用（`/sys/class/rc/rc1` / `/dev/input/by-path/platform-ir-receiver-event`），**无需修改 DTB**，也无需安装 `lircd`。

本模块直接读取 Linux 内核解码后的红外扫描码（支持 **NEC、RC-5、RC-6、Sony、JVC** 等绝大多数家用电视/功放/机顶盒/迷你遥控器），实现免手机物理遥控音频播放与墨水屏。

## 支持遥控的功能

| 动作名 | 说明 |
|---|---|
| `playpause` | 播放 / 暂停（自动作用于当前正在播放的 AirPlay / DLNA / 蓝牙） |
| `prev` / `next` | 上一曲 / 下一曲 |
| `vol_up` / `vol_down` | 音量 +5% / -5%（支持长按连发） |
| `mute` | 静音 / 恢复音量 |
| `epd_cycle` | 墨水屏循环切换页面（天气 / 日历 / 历史 / 正在播放 / 室内曲线 / 照片） |
| `epd_photo_next` | 墨水屏相框切换到下一张照片 |
| `bt_pairing` | 开关蓝牙 2 分钟配对模式 |
| `led_toggle` | 开关板载 `work` LED |

## 安装

通过仓库根目录的一键脚本安装（也可与其他模块组合）：

```bash
sudo bash install.sh --ir
```

## 学习你的遥控器按键

安装完成后，拿起任意闲置红外遥控器对准板子上的红外接收头，运行交互式学习向导：

```bash
sudo firefly-ir-learn
```

按提示依次按下想绑定的按键（不需要的功能直接按键盘 `Enter` 跳过），学习结果保存在 `/var/lib/firefly-panel/ir-map.json`，保存后自动生效。

### 调试：查看遥控器原始扫描码

如果想先确认遥控器是否被内核识别，可运行：

```bash
sudo python3 /usr/local/lib/firefly-ir/ir-remote.py --monitor
```

对准红外头按键，终端会实时打印类似 `scancode = 0x1040` 的编码。你也可以直接手动编辑 `/var/lib/firefly-panel/ir-map.json`（修改后自动热加载，无需重启服务）：

```json
{
  "keys": {
    "0x45": "playpause",
    "0x44": "prev",
    "0x40": "next",
    "0x15": "vol_up",
    "0x07": "vol_down",
    "0x47": "mute",
    "0x09": "epd_cycle"
  }
}
```
