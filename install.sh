#!/usr/bin/env bash
set -euo pipefail

# Firefly RK3399 (初版) · Armbian 音频与墨水屏系统安装脚本
# 支持交互式菜单和命令行参数，区分硬件修复、音频面板、墨水屏等安装选项。

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DTB_DEFAULT="/boot/dtb/rockchip/rk3399-firefly.dtb"
OUT_DTB_DEFAULT="/boot/dtb/rockchip/rk3399-firefly-wifi50-rt5640.dtb"
EXPECTED_DTB_SHA256="1777eb48f5ad19821bcc5e37e6fd7cbe36e0f53e3d876dc4284c5a6f741fdab6"

DO_DTS=0
DO_CODEC=0
DO_AUDIO=0
DO_EPD=0
WITH_SPI1=0
FORCE_DTS=0
DRY_RUN=0
ASSUME_YES=0
PANEL_CODE=""
BASE_DTB="$BASE_DTB_DEFAULT"
OUT_DTB="$OUT_DTB_DEFAULT"
APT_UPDATED=0

info()  { printf '\033[1;34m[INFO]\033[0m %s\n' "$*"; }
warn()  { printf '\033[1;33m[WARN]\033[0m %s\n' "$*"; }
ok()    { printf '\033[1;32m[ OK ]\033[0m %s\n' "$*"; }
err()   { printf '\033[1;31m[ERR ]\033[0m %s\n' "$*" >&2; }

run_cmd() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[DRY-RUN]'
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  "$@"
}

apt_install() {
  if [[ "$APT_UPDATED" -eq 0 ]]; then
    run_cmd apt-get update
    APT_UPDATED=1
  fi
  run_cmd env DEBIAN_FRONTEND=noninteractive apt-get install -y "$@"
}

usage() {
  cat <<'EOF'
用法:
  sudo bash install.sh                  # 进入交互式安装菜单
  sudo bash install.sh [选项...]        # 非交互式按模块安装

安装模块选项（可组合使用）:
  --dts               安装 Wi-Fi brcmfmac 参数并合并 DTS Overlays（Wi-Fi 50MHz + RT5640 供电）
  --with-spi1         合并 DTS 时一并加入 7.5" 墨水屏硬件 SPI1 Overlay（需配合 --dts 或 --all）
  --codec             通过 DKMS 编译并安装修改版 snd-soc-rt5640 内核驱动
  --audio             安装并启用 Web 控制面板 (8787) + AirPlay / DLNA / 蓝牙音频接收
  --epd               编译并安装 7.5" 三色墨水屏驱动 (epd-test) 与 BME280 显示服务
  --all-audio         等同于 --dts --codec --audio（完整音频系统，不含墨水屏）
  --all               等同于 --dts --with-spi1 --codec --audio --epd（全部组件）

附加参数:
  --code <PIN>        指定首次安装时 /etc/firefly-panel/code 的访问码（若已存在则不覆盖）
  --base-dtb <PATH>   指定基础 DTB 路径（默认 /boot/dtb/rockchip/rk3399-firefly.dtb）
  --out-dtb <PATH>    指定合并输出 DTB 路径（默认 /boot/dtb/rockchip/rk3399-firefly-wifi50-rt5640.dtb）
  --force-dts         基础 DTB 哈希与验证基线不一致时仍继续合并（请务必先核对原理图）
  --dry-run           仅打印将执行的命令，不修改系统
  -y, --yes           跳过确认提示
  -h, --help          显示此帮助信息

示例:
  sudo bash install.sh --all-audio --code 123456
  sudo bash install.sh --dts --with-spi1 --epd
  bash install.sh --all --dry-run
EOF
}

confirm() {
  local prompt="$1"
  if [[ "$ASSUME_YES" -eq 1 || "$DRY_RUN" -eq 1 ]]; then
    return 0
  fi
  local ans=""
  read -r -p "$prompt [y/N]: " ans
  [[ "$ans" =~ ^[Yy]$ ]]
}

check_root() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    return 0
  fi
  if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
    err "请使用 root 权限运行，例如: sudo bash install.sh"
    exit 1
  fi
}

interactive_menu() {
  cat <<'EOF'

============================================================
  Firefly RK3399 (初版) · Armbian 音频与墨水屏安装向导
============================================================
  1) 仅安装硬件基础修复        [DTS/Wi-Fi + RT5640 DKMS 驱动]
  2) 仅安装音频与 Web 控制面板 [AirPlay + DLNA + 蓝牙 + 8787 面板]
  3) 仅安装 7.5" 墨水屏服务    [epd-test + BME280 + 显示服务]
  4) 完整安装（仅音频系统）    [DTS/Wi-Fi + RT5640 + Web 音频面板]
  5) 完整安装（全部组件）      [DTS/Wi-Fi(含SPI1) + RT5640 + 音频面板 + 墨水屏]
  6) 自定义选择模块
  0) 退出
------------------------------------------------------------
EOF

  local choice=""
  read -r -p "请输入选项编号 [0-6]: " choice
  case "$choice" in
    1)
      DO_DTS=1; DO_CODEC=1
      if confirm "合并 DTS 时是否一并启用 7.5\" 墨水屏 SPI1 节点？"; then
        WITH_SPI1=1
      fi
      ;;
    2)
      DO_AUDIO=1
      ;;
    3)
      DO_EPD=1
      if confirm "是否同时重新合并包含 SPI1 节点的 DTB？"; then
        DO_DTS=1; WITH_SPI1=1
      fi
      ;;
    4)
      DO_DTS=1; DO_CODEC=1; DO_AUDIO=1
      ;;
    5)
      DO_DTS=1; WITH_SPI1=1; DO_CODEC=1; DO_AUDIO=1; DO_EPD=1
      ;;
    6)
      confirm "安装 DTS 供电/Wi-Fi 修复与 brcmfmac 参数？" && DO_DTS=1 || true
      if [[ "$DO_DTS" -eq 1 ]]; then
        confirm "  └─ 一并合并墨水屏 SPI1 Overlay？" && WITH_SPI1=1 || true
      fi
      confirm "编译安装 RT5640 内核驱动（DKMS）？" && DO_CODEC=1 || true
      confirm "安装 Web 控制面板与 AirPlay / DLNA / 蓝牙服务？" && DO_AUDIO=1 || true
      confirm "安装 7.5\" 三色墨水屏驱动与 BME280 显示服务？" && DO_EPD=1 || true
      ;;
    0)
      info "已取消安装。"
      exit 0
      ;;
    *)
      err "无效选项: $choice"
      exit 1
      ;;
  esac

  if [[ "$DO_DTS$DO_CODEC$DO_AUDIO$DO_EPD" == "0000" ]]; then
    warn "未选择任何安装模块，已退出。"
    exit 0
  fi
}

install_dts() {
  info "=== [1/4] 安装 Wi-Fi 模块参数与设备树（DTS Overlays） ==="

  run_cmd install -d /etc/modprobe.d
  run_cmd install -m 644 "$SCRIPT_DIR/panel/modprobe/brcmfmac.conf" /etc/modprobe.d/brcmfmac.conf
  ok "已安装 /etc/modprobe.d/brcmfmac.conf"

  if ! command -v dtc >/dev/null 2>&1 || ! command -v fdtoverlay >/dev/null 2>&1; then
    info "安装 device-tree-compiler..."
    apt_install device-tree-compiler
  fi

  if [[ "$DRY_RUN" -eq 0 ]]; then
    if [[ ! -f "$BASE_DTB" ]]; then
      err "未找到基础 DTB: $BASE_DTB（可使用 --base-dtb 指定）"
      exit 1
    fi

    local actual_sha=""
    actual_sha="$(sha256sum "$BASE_DTB" | awk '{print $1}')"
    if [[ "$actual_sha" != "$EXPECTED_DTB_SHA256" ]]; then
      warn "基础 DTB 哈希与已验证基线不一致！"
      warn "  期望: $EXPECTED_DTB_SHA256"
      warn "  实际: $actual_sha"
      warn "内核升级或不同主板版本可能导致 PMIC 电源轨定义变化，请务必先核对电源节点！"
      if [[ "$FORCE_DTS" -ne 1 ]]; then
        if ! confirm "确认当前主板为 Firefly RK3399 初版且已核对基线 DTB，仍要继续合并？"; then
          err "已中止 DTS 合并。如需非交互强制继续，请添加 --force-dts。"
          exit 1
        fi
      fi
    else
      ok "基础 DTB SHA-256 校验通过。"
    fi
  fi

  local tmpdir
  tmpdir="$(mktemp -d)"
  # shellcheck disable=SC2064
  trap "rm -rf '$tmpdir'" RETURN

  local overlays=("firefly-wifi50" "firefly-rt5640-power")
  if [[ "$WITH_SPI1" -eq 1 ]]; then
    overlays+=("firefly-epd-spi1")
  fi

  local dtbos=()
  local name
  for name in "${overlays[@]}"; do
    run_cmd dtc -@ -I dts -O dtb -o "$tmpdir/$name.dtbo" "$SCRIPT_DIR/dts/overlays/$name.dts"
    dtbos+=("$tmpdir/$name.dtbo")
  done

  run_cmd fdtoverlay -i "$BASE_DTB" -o "$tmpdir/merged.dtb" "${dtbos[@]}"
  run_cmd install -d "$(dirname "$OUT_DTB")"
  run_cmd install -m 644 "$tmpdir/merged.dtb" "$OUT_DTB"
  ok "已生成合并设备树: $OUT_DTB（包含: ${overlays[*]}）"

  warn "请检查 /boot/extlinux/extlinux.conf，确保启动项指向新的 FDT 路径（例如 /dtb/rockchip/$(basename "$OUT_DTB")），并保留原版启动项用于回退。参考 boot-templates/extlinux.conf.example。"
}

install_codec() {
  info "=== [2/4] 编译并安装 RT5640 音频驱动（DKMS） ==="

  local kver
  kver="$(uname -r)"
  if [[ "$DRY_RUN" -eq 0 && ! -d "/lib/modules/$kver/build" ]]; then
    err "未找到当前内核头文件目录: /lib/modules/$kver/build"
    err "请先安装对应内核头文件包（例如 linux-headers-$kver）后重试。"
    exit 1
  fi

  apt_install dkms build-essential

  local src_dir="/usr/src/firefly-rt5640-1.0"
  if [[ "$DRY_RUN" -eq 0 ]] && dkms status -m firefly-rt5640 -v 1.0 2>/dev/null | grep -q "firefly-rt5640"; then
    info "检测到已安装的 firefly-rt5640/1.0，先移除旧注册..."
    run_cmd dkms remove -m firefly-rt5640 -v 1.0 --all
  fi

  run_cmd install -d "$src_dir"
  run_cmd install -m 644 \
    "$SCRIPT_DIR/codec-fix/dkms.conf" \
    "$SCRIPT_DIR/codec-fix/Kbuild" \
    "$SCRIPT_DIR/codec-fix/rl6231.h" \
    "$SCRIPT_DIR/codec-fix/rt5640.c" \
    "$SCRIPT_DIR/codec-fix/rt5640.h" \
    "$src_dir/"

  run_cmd dkms add -m firefly-rt5640 -v 1.0
  run_cmd dkms build -m firefly-rt5640 -v 1.0
  run_cmd dkms install -m firefly-rt5640 -v 1.0
  run_cmd depmod -a
  ok "RT5640 DKMS 模块已安装，重启后生效。"
}

install_audio() {
  info "=== [3/4] 安装 Web 控制面板与多协议音频接收服务 ==="

  apt_install shairport-sync gmediarender bluez bluez-alsa-utils python3 python3-dbus python3-gi alsa-utils

  if ! id -u fireflypanel >/dev/null 2>&1; then
    run_cmd useradd --system --no-create-home --user-group fireflypanel
    ok "已创建系统账户 fireflypanel"
  else
    info "账户 fireflypanel 已存在，跳过创建。"
  fi

  # 访问码（若已存在则保留）
  if [[ ! -f /etc/firefly-panel/code ]]; then
    local code="$PANEL_CODE"
    if [[ -z "$code" && "$DRY_RUN" -eq 0 ]]; then
      if [[ "$ASSUME_YES" -eq 1 ]]; then
        code="123456"
        warn "未通过 --code 指定访问码，已使用默认访问码 123456（请登录后尽快修改）。"
      else
        read -r -s -p "请设置 Web 面板访问码（留空默认 123456）: " code
        printf '\n'
        code="${code:-123456}"
      fi
    fi
    run_cmd install -d -m 755 /etc/firefly-panel
    if [[ "$DRY_RUN" -eq 1 ]]; then
      printf '[DRY-RUN] write /etc/firefly-panel/code (chmod 600)\n'
    else
      printf '%s\n' "$code" > /etc/firefly-panel/code
      chown root:root /etc/firefly-panel/code
      chmod 600 /etc/firefly-panel/code
    fi
    ok "已初始化访问码文件 /etc/firefly-panel/code"
  else
    info "检测到已有 /etc/firefly-panel/code，保留原访问码。"
  fi

  # 状态目录与默认输出路由
  run_cmd install -d -m 750 /var/lib/firefly-panel
  local f
  for f in airplay bluetooth dlna; do
    if [[ ! -f "/var/lib/firefly-panel/$f" ]]; then
      run_cmd install -m 640 "$SCRIPT_DIR/panel/defaults/$f" "/var/lib/firefly-panel/$f"
    fi
  done
  run_cmd chown -R fireflypanel:fireflypanel /var/lib/firefly-panel

  # 面板程序与前端资源
  run_cmd install -d /usr/local/lib/firefly-panel
  run_cmd cp -a "$SCRIPT_DIR/panel/src/." /usr/local/lib/firefly-panel/

  # ALSA 配置与混音器状态
  run_cmd install -d /etc/alsa/conf.d /var/lib/alsa
  run_cmd install -m 644 "$SCRIPT_DIR/panel/alsa/96-firefly.conf" /etc/alsa/conf.d/96-firefly.conf
  run_cmd install -m 644 "$SCRIPT_DIR/panel/alsa/asound.state" /var/lib/alsa/asound.state
  if [[ "$DRY_RUN" -eq 0 ]]; then
    alsactl restore || warn "alsactl restore 返回非零（若尚未加载新 DTB/RT5640 驱动，重启后会自动生效）。"
  else
    run_cmd alsactl restore
  fi

  # systemd 单元与 drop-in
  run_cmd install -m 644 \
    "$SCRIPT_DIR"/panel/systemd/*.service \
    "$SCRIPT_DIR"/panel/systemd/*.path \
    "$SCRIPT_DIR"/panel/systemd/*.timer \
    /etc/systemd/system/

  local dropin
  for dropin in bluealsa.service.d bluealsa-aplay.service.d gmediarender.service.d shairport-sync.service.d; do
    run_cmd install -d "/etc/systemd/system/$dropin"
    run_cmd install -m 644 "$SCRIPT_DIR/panel/systemd/$dropin/"* "/etc/systemd/system/$dropin/"
  done

  run_cmd systemctl daemon-reload
  run_cmd systemctl enable --now \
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

  ok "Web 控制面板与三路音频接收服务已部署（面板端口 8787）。"
}

install_epd() {
  info "=== [4/4] 编译并安装 7.5\" 墨水屏驱动与 BME280 显示服务 ==="

  apt_install gcc python3-pil fonts-dejavu-core fonts-wqy-zenhei python3-pip

  if [[ "$DRY_RUN" -eq 0 ]]; then
    if ! python3 -c "import lunar_python" >/dev/null 2>&1; then
      run_cmd pip3 install --break-system-packages lunar-python
    else
      info "Python 包 lunar-python 已安装，跳过。"
    fi
  else
    run_cmd pip3 install --break-system-packages lunar-python
  fi

  # 确保 fireflypanel 组存在（firefly-epd.service 使用 SupplementaryGroups=fireflypanel）
  if ! getent group fireflypanel >/dev/null 2>&1; then
    run_cmd groupadd --system fireflypanel
  fi

  local tmpdir
  tmpdir="$(mktemp -d)"
  # shellcheck disable=SC2064
  trap "rm -rf '$tmpdir'" RETURN

  run_cmd gcc -O2 -Wall -o "$tmpdir/epd-test" "$SCRIPT_DIR/epd/epd-test.c"
  run_cmd install -m 755 "$tmpdir/epd-test" /usr/local/bin/epd-test
  run_cmd /usr/local/bin/epd-test --dry-run

  run_cmd install -d /usr/local/lib/firefly-epd
  run_cmd install -m 644 \
    "$SCRIPT_DIR/epd/display.py" \
    "$SCRIPT_DIR/epd/sensor.py" \
    "$SCRIPT_DIR/epd/history.json" \
    /usr/local/lib/firefly-epd/
  run_cmd install -m 755 "$SCRIPT_DIR/epd/epd-spi-bind" /usr/local/lib/firefly-epd/epd-spi-bind

  run_cmd install -m 644 \
    "$SCRIPT_DIR/epd/systemd/firefly-epd.service" \
    "$SCRIPT_DIR/epd/systemd/firefly-epd-spi.service" \
    /etc/systemd/system/
  run_cmd install -d /etc/systemd/system/firefly-epd.service.d
  run_cmd install -m 644 \
    "$SCRIPT_DIR/epd/systemd/firefly-epd.service.d/spi1.conf" \
    /etc/systemd/system/firefly-epd.service.d/spi1.conf

  run_cmd systemctl daemon-reload
  run_cmd systemctl enable --now firefly-epd.service

  ok "墨水屏与 BME280 显示服务已部署。"
  info "如需单独测试硬件接线，可执行: sudo epd-test --check / sudo epd-test --test / sudo i2cdetect -y 4"
}

parse_args() {
  if [[ $# -eq 0 ]]; then
    interactive_menu
    return
  fi

  while [[ $# -gt 0 ]]; do
    case "$1" in
      --dts)        DO_DTS=1 ;;
      --with-spi1)  WITH_SPI1=1 ;;
      --codec)      DO_CODEC=1 ;;
      --audio)      DO_AUDIO=1 ;;
      --epd)        DO_EPD=1 ;;
      --all-audio)  DO_DTS=1; DO_CODEC=1; DO_AUDIO=1 ;;
      --all)        DO_DTS=1; WITH_SPI1=1; DO_CODEC=1; DO_AUDIO=1; DO_EPD=1 ;;
      --force-dts)  FORCE_DTS=1 ;;
      --dry-run)    DRY_RUN=1 ;;
      -y|--yes)     ASSUME_YES=1 ;;
      --code)
        shift
        [[ $# -gt 0 ]] || { err "--code 需要提供参数"; exit 1; }
        PANEL_CODE="$1"
        ;;
      --base-dtb)
        shift
        [[ $# -gt 0 ]] || { err "--base-dtb 需要提供路径"; exit 1; }
        BASE_DTB="$1"
        ;;
      --out-dtb)
        shift
        [[ $# -gt 0 ]] || { err "--out-dtb 需要提供路径"; exit 1; }
        OUT_DTB="$1"
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        err "未知参数: $1"
        usage
        exit 1
        ;;
    esac
    shift
  done

  if [[ "$DO_DTS$DO_CODEC$DO_AUDIO$DO_EPD" == "0000" ]]; then
    interactive_menu
  fi
}

main() {
  parse_args "$@"
  check_root

  info "本次将执行的安装模块:"
  [[ "$DO_DTS"   -eq 1 ]] && info "  - DTS / Wi-Fi 参数（含 SPI1 Overlay: $([[ "$WITH_SPI1" -eq 1 ]] && echo 是 || echo 否)）"
  [[ "$DO_CODEC" -eq 1 ]] && info "  - RT5640 DKMS 内核驱动"
  [[ "$DO_AUDIO" -eq 1 ]] && info "  - Web 控制面板 (8787) + AirPlay / DLNA / 蓝牙音频"
  [[ "$DO_EPD"   -eq 1 ]] && info "  - 7.5\" 三色墨水屏驱动 + BME280 显示服务"

  if ! confirm "确认开始安装？"; then
    info "已取消。"
    exit 0
  fi

  [[ "$DO_DTS"   -eq 1 ]] && install_dts
  [[ "$DO_CODEC" -eq 1 ]] && install_codec
  [[ "$DO_AUDIO" -eq 1 ]] && install_audio
  [[ "$DO_EPD"   -eq 1 ]] && install_epd

  printf '\n'
  ok "所选模块安装完成！"
  if [[ "$DO_DTS" -eq 1 || "$DO_CODEC" -eq 1 ]]; then
    warn "已更新设备树或内核驱动，请确认 /boot/extlinux/extlinux.conf 后执行 sudo reboot 重启生效。"
  fi
}

main "$@"
