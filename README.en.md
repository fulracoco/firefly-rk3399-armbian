# Firefly RK3399 (Original Rev) · Armbian Audio & E-Paper System

[简体中文](README.md) | English

Hardware fixes, DKMS driver patches, a zero-framework Web audio control panel, and a 7.5-inch tri-color e-paper display system for the **Firefly RK3399 (original revision)** running mainline Armbian from [ophub/amlogic-s9xxx-armbian](https://github.com/ophub/amlogic-s9xxx-armbian/) (tested on kernel `6.18.66-ophub`).

## Highlights

- **Device Tree (DTS & Overlays)**:
  - Caps onboard Wi-Fi `sdio0` at 50 MHz (`firefly-wifi50.dts`) paired with `brcmfmac.conf`.
  - Fixes RK808 PMIC regulator mapping (`LDO1` -> `vcc1v8_dvp`, `LDO7` -> `vcca1v8_codec` 1.8 V, `audio-supply` -> `LDO7`, `hdmi avdd-0v9-supply` -> `vcca_0v9`).
  - Enables `spi1` for the 7.5" e-paper display (`firefly-epd-spi1.dts`) and installs a safe `/etc/kernel/postinst.d/zz-firefly-dtb` hook that checks the base DTB hash on kernel upgrades.
- **RT5640 Audio Codec Fix (DKMS)**:
  - Fixes `clk_set_rate(rt5640->mclk, freq)` in `rt5640_set_dai_sysclk` (ignoring zero-rate stream release from `simple-card`) and adds an I2C probe retry on power-up.
- **Multi-Protocol Audio Receiver & Web Panel (Port 8787)**:
  - **AirPlay** (`shairport-sync`), **DLNA** (`gmediarender`), and **Bluetooth A2DP** (`BlueZ` + `BlueALSA`).
  - Per-source playback metadata, lyrics, volume sliders, transport controls (prev / play-pause / next), paired Bluetooth device management (disconnect / remove), dynamic output routing (onboard RT5640 / HDMI / USB DAC) with sample rate & format conversion, USB DAC hotplug auto-fallback & restore, album thumbnail management, 24h BME280 chart, work LED toggle, and HTTPS reverse-proxy support.
- **7.5" Tri-Color E-Paper Display (GDEY075Z08 / UC8179) + BME280**:
  - Weather (current + US AQI + 6h hourly + 6-day forecast + offline cache fallback), Chinese lunar calendar & solar terms, On This Day history, **Now Playing** audio linkage, 24h indoor temperature/humidity trend chart, tri-color photo frame with dithering, and configurable quiet hours.
- **Onboard IR Remote Control (`ir/`)**:
  - Uses the native `gpio-ir-receiver` with zero `lircd` bloat; supports NEC / RC-5 / RC-6 / Sony / JVC household remotes with an interactive learning wizard (`sudo firefly-ir-learn`) for playback, volume, e-paper page switching, Bluetooth pairing, and LED control.

## E-Paper Previews

| Weather & Hourly | Lunar Calendar | On This Day |
| :---: | :---: | :---: |
| ![Weather](docs/images/epd-weather.png) | ![Calendar](docs/images/epd-calendar.png) | ![History](docs/images/epd-history.png) |

## Quick Install

> **Hardware Warning**: The PMIC LDO regulator fix in `dts/` is verified specifically for the **original Firefly RK3399 revision**. Always verify your board revision and base DTB before applying power overlays.

```bash
git clone https://github.com/fulracoco/firefly-rk3399-armbian.git
cd firefly-rk3399-armbian

# Interactive menu
sudo bash install.sh

# Or modular CLI flags
sudo bash install.sh --all-audio --code 123456   # DTS/Wi-Fi + RT5640 DKMS + Audio Panel
sudo bash install.sh --all --code 123456         # Everything (including SPI1 & E-Paper)
sudo bash install.sh --check                     # System, DTB, audio, EPD & BME280 diagnostics
sudo bash install.sh --uninstall                 # Remove installed services & scripts
bash install.sh --all --dry-run                  # Preview commands without modifying the system
```

## Directory Layout

| Path | Description |
|---|---|
| `install.sh` | Interactive & CLI modular installer, `--check` diagnostics, and `--uninstall` |
| `dts/` | Baseline & patched DTS, `wifi50-rt5640.patch`, `overlays/`, offline `verify.sh`, and kernel postinst hook |
| `codec-fix/` | Patched `snd-soc-rt5640` Linux kernel module source and DKMS configuration (GPL-2.0) |
| `panel/` | Web control panel (`panel.py`, HTML/CSS/JS), Bluetooth agent, ALSA configs, udev USB DAC hotplug scripts, and systemd units |
| `epd/` | `epd-test.c` (Linux GPIO v2 + hardware SPI1), `sensor.py` (BME280 on `/dev/i2c-4` @ `0x76`), `display.py`, and systemd units |
| `ir/` | Onboard IR remote daemon (`ir-remote.py`), interactive `firefly-ir-learn` wizard, protocol init script, and systemd units |
| `boot-templates/` | Sanitized `extlinux.conf`, `armbianEnv.txt`, and `fstab` examples |

## Acknowledgements

- Many thanks to [ophub/amlogic-s9xxx-armbian](https://github.com/ophub/amlogic-s9xxx-armbian/) for maintaining mainline Armbian builds and kernels for Rockchip / Amlogic / Allwinner boards.

## License

- Original scripts, web panel, e-paper display code, and documentation: **MIT License** ([LICENSE](LICENSE)).
- `codec-fix/`: Derived from the Linux kernel ASoC RT5640 driver (**GPL-2.0**).
- `panel/src/marks.svg`: Lucide / Feather icons (**ISC / MIT**, see [panel/src/LICENSE](panel/src/LICENSE)).
