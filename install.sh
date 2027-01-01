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
DO_IR=0
DO_CHECK=0
DO_UNINSTALL=0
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
  --ir                安装板载红外遥控器控制服务（含 firefly-ir-learn 按键学习命令）
  --all-audio         等同于 --dts --codec --audio（完整音频系统，不含墨水屏）
  --all               等同于 --dts --with-spi1 --codec --audio --epd --ir（全部组件）
  --check             一键自检硬件、DTB、RT5640 声卡、音频服务、墨水屏与传感器状态
  --uninstall         卸载已部署的服务、脚本与配置（保留访问码与相册数据，除非手动确认）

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
  5) 完整安装（全部组件）      [DTS/Wi-Fi(含SPI1) + RT5640 + 音频面板 + 墨水屏 + 红外遥控]
  6) 自定义选择模块
  7) 一键系统与硬件自检        [检查 DTB / 声卡 / 服务 / 墨水屏 / BME280]
  8) 卸载已安装组件
  0) 退出
------------------------------------------------------------
EOF

  local choice=""
  read -r -p "请输入选项编号 [0-8]: " choice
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
      DO_DTS=1; WITH_SPI1=1; DO_CODEC=1; DO_AUDIO=1; DO_EPD=1; DO_IR=1
      ;;
    6)
      confirm "安装 DTS 供电/Wi-Fi 修复与 brcmfmac 参数？" && DO_DTS=1 || true
      if [[ "$DO_DTS" -eq 1 ]]; then
        confirm "  └─ 一并合并墨水屏 SPI1 Overlay？" && WITH_SPI1=1 || true
      fi
      confirm "编译安装 RT5640 内核驱动（DKMS）？" && DO_CODEC=1 || true
      confirm "安装 Web 控制面板与 AirPlay / DLNA / 蓝牙服务？" && DO_AUDIO=1 || true
      confirm "安装 7.5\" 三色墨水屏驱动与 BME280 显示服务？" && DO_EPD=1 || true
      confirm "安装板载红外遥控器控制服务？" && DO_IR=1 || true
      ;;
    7)
      DO_CHECK=1
      return
      ;;
    8)
      DO_UNINSTALL=1
      return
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

  if [[ "$DO_DTS$DO_CODEC$DO_AUDIO$DO_EPD$DO_IR" == "00000" ]]; then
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
  run_cmd install -d "$(dirname "$OUT_DTB")" /usr/local/share/firefly-dts /etc/kernel/postinst.d
  run_cmd install -m 644 "$tmpdir/merged.dtb" "$OUT_DTB"
  for name in "${overlays[@]}"; do
    run_cmd install -m 644 "$tmpdir/$name.dtbo" "/usr/local/share/firefly-dts/$name.dtbo"
  done
  run_cmd install -m 755 "$SCRIPT_DIR/dts/kernel-postinst-firefly-dtb" /etc/kernel/postinst.d/zz-firefly-dtb
  ok "已生成合并设备树: $OUT_DTB（包含: ${overlays[*]}），并已安装内核升级校验钩子。"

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
  run_cmd install -d /usr/local/lib/firefly-panel /etc/udev/rules.d
  run_cmd cp -a "$SCRIPT_DIR/panel/src/." /usr/local/lib/firefly-panel/
  run_cmd install -m 755 "$SCRIPT_DIR/panel/scripts/firefly-audio-hotplug" /usr/local/lib/firefly-panel/firefly-audio-hotplug
  run_cmd install -m 644 "$SCRIPT_DIR/panel/udev/99-firefly-audio.rules" /etc/udev/rules.d/99-firefly-audio.rules
  if [[ "$DRY_RUN" -eq 0 ]] && command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
  fi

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

install_ir() {
  info "=== [5/5] 安装板载红外遥控器控制服务 ==="

  if ! id -u fireflypanel >/dev/null 2>&1; then
    run_cmd useradd --system --no-create-home --user-group fireflypanel
  fi

  run_cmd install -d /usr/local/lib/firefly-ir /usr/local/bin
  run_cmd install -m 755 "$SCRIPT_DIR/ir/ir-init" /usr/local/lib/firefly-ir/ir-init
  run_cmd install -m 755 "$SCRIPT_DIR/ir/ir-remote.py" /usr/local/lib/firefly-ir/ir-remote.py

  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '[DRY-RUN] install /usr/local/bin/firefly-ir-learn\n'
  else
    cat <<'EOF' > /usr/local/bin/firefly-ir-learn
#!/bin/sh
exec /usr/bin/python3 /usr/local/lib/firefly-ir/ir-remote.py --learn "$@"
EOF
    chmod 755 /usr/local/bin/firefly-ir-learn
  fi

  run_cmd install -m 644 \
    "$SCRIPT_DIR/ir/systemd/firefly-ir-init.service" \
    "$SCRIPT_DIR/ir/systemd/firefly-ir.service" \
    /etc/systemd/system/

  run_cmd systemctl daemon-reload
  run_cmd systemctl enable --now firefly-ir.service
  ok "板载红外遥控服务已部署。请运行 sudo firefly-ir-learn 绑定你的遥控器按键。"
}

run_diagnostics() {
  info "=== Firefly RK3399 系统与硬件一键自检 ==="
  printf '\n[1] 内核与设备树\n'
  printf '  内核版本: %s\n' "$(uname -r)"
  if [[ -r /sys/firmware/devicetree/base/i2c@ff3c0000/pmic@1b/regulators/LDO_REG7/regulator-name ]]; then
    printf '  PMIC LDO7: %s\n' "$(tr -d '\0' < /sys/firmware/devicetree/base/i2c@ff3c0000/pmic@1b/regulators/LDO_REG7/regulator-name)"
  else
    warn "  未读取到 PMIC LDO7 节点（可能非 Firefly RK3399 或未启用新 DTB）"
  fi
  if [[ -d /sys/firmware/devicetree/base/spi@ff1d0000/display@0 ]]; then
    ok "  SPI1 墨水屏节点: 已启用 (/dev/spidev1.0: $( [[ -c /dev/spidev1.0 ]] && echo 存在 || echo 未绑定 ))"
  else
    info "  SPI1 墨水屏节点: 未启用（epd-test 将使用 GPIO bit-bang 模式）"
  fi

  printf '\n[2] 音频驱动与声卡\n'
  if modinfo snd-soc-rt5640 >/dev/null 2>&1; then
    printf '  rt5640 模块: %s\n' "$(modinfo -n snd-soc-rt5640 2>/dev/null || echo unknown)"
  else
    warn "  未找到 snd-soc-rt5640 模块"
  fi
  if command -v aplay >/dev/null 2>&1; then
    aplay -l 2>/dev/null | sed 's/^/  /' || warn "  未检测到可用 ALSA 播放设备"
  fi

  printf '\n[3] 系统服务状态\n'
  local svc
  for svc in firefly-panel shairport-sync gmediarender bluealsa bluealsa-aplay firefly-bt firefly-epd firefly-ir; do
    if systemctl is-active --quiet "$svc.service" 2>/dev/null; then
      ok "  $svc.service: active"
    elif systemctl list-unit-files "$svc.service" >/dev/null 2>&1; then
      warn "  $svc.service: $(systemctl is-active "$svc.service" 2>/dev/null || echo inactive)"
    else
      info "  $svc.service: 未安装"
    fi
  done

  printf '\n[4] 面板端口与外设\n'
  if ss -tln 2>/dev/null | grep -q ':8787 '; then
    ok "  Web 面板端口 8787: 监听中"
  else
    warn "  Web 面板端口 8787: 未监听"
  fi
  if [[ -c /dev/i2c-4 ]]; then
    if command -v i2cdetect >/dev/null 2>&1 && i2cdetect -y 4 2>/dev/null | grep -q ' 76 '; then
      ok "  BME280 (/dev/i2c-4 @ 0x76): 已检测到"
    else
      info "  /dev/i2c-4 存在，但未扫到 0x76（可能未接 BME280 或未安装 i2c-tools）"
    fi
  fi
  if [[ -e /dev/input/by-path/platform-ir-receiver-event ]]; then
    ok "  板载红外接收头: 已就绪 (/dev/input/by-path/platform-ir-receiver-event)"
  else
    info "  板载红外接收头: 未检测到"
  fi
  if [[ -x /usr/local/bin/epd-test ]]; then
    info "  epd-test GPIO 检查:"
    /usr/local/bin/epd-test --check 2>&1 | sed 's/^/    /' || true
  fi
}

run_uninstall() {
  warn "即将卸载 Firefly Audio / EPD systemd 服务、程序文件、udev 规则与内核钩子。"
  if ! confirm "确认继续卸载？"; then
    info "已取消卸载。"
    exit 0
  fi

  local units=(
    firefly-panel.service firefly-bt.service
    firefly-airplay.path firefly-airplay.service
    firefly-dlna.path firefly-dlna.service
    firefly-bluetooth.path firefly-bluetooth.service
    firefly-led.path firefly-led.service firefly-led.timer
    firefly-epd.service firefly-epd-spi.service
    firefly-ir.service firefly-ir-init.service
  )
  local u
  for u in "${units[@]}"; do
    run_cmd systemctl disable --now "$u" 2>/dev/null || true
    run_cmd rm -f "/etc/systemd/system/$u"
  done
  run_cmd rm -rf \
    /etc/systemd/system/bluealsa.service.d/receiver.conf \
    /etc/systemd/system/bluealsa-aplay.service.d/player.conf \
    /etc/systemd/system/gmediarender.service.d/zzzz-panel.conf \
    /etc/systemd/system/shairport-sync.service.d/zzzz-panel.conf \
    /etc/systemd/system/firefly-epd.service.d/spi1.conf \
    /usr/local/lib/firefly-panel \
    /usr/local/lib/firefly-epd \
    /usr/local/lib/firefly-ir \
    /usr/local/bin/epd-test \
    /usr/local/bin/firefly-ir-learn \
    /usr/local/share/firefly-dts \
    /etc/udev/rules.d/99-firefly-audio.rules \
    /etc/kernel/postinst.d/zz-firefly-dtb \
    /etc/alsa/conf.d/96-firefly.conf

  run_cmd systemctl daemon-reload
  if [[ "$DRY_RUN" -eq 0 ]] && command -v udevadm >/dev/null 2>&1; then
    udevadm control --reload-rules || true
  fi

  if confirm "是否一并卸载 RT5640 DKMS 驱动模块 (firefly-rt5640/1.0)？"; then
    run_cmd dkms remove -m firefly-rt5640 -v 1.0 --all || true
    run_cmd rm -rf /usr/src/firefly-rt5640-1.0
    run_cmd depmod -a
  fi

  ok "卸载完成。/etc/firefly-panel/code、/var/lib/firefly-panel 与 /boot/dtb 下的文件已保留，如需彻底清理请手动删除。"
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
      --ir)         DO_IR=1 ;;
      --all-audio)  DO_DTS=1; DO_CODEC=1; DO_AUDIO=1 ;;
      --all)        DO_DTS=1; WITH_SPI1=1; DO_CODEC=1; DO_AUDIO=1; DO_EPD=1; DO_IR=1 ;;
      --check)      DO_CHECK=1 ;;
      --uninstall)  DO_UNINSTALL=1 ;;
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

  if [[ "$DO_DTS$DO_CODEC$DO_AUDIO$DO_EPD$DO_IR$DO_CHECK$DO_UNINSTALL" == "0000000" ]]; then
    interactive_menu
  fi
}

main() {
  parse_args "$@"
  if [[ "$DO_CHECK" -eq 1 ]]; then
    run_diagnostics
    exit 0
  fi
  check_root
  if [[ "$DO_UNINSTALL" -eq 1 ]]; then
    run_uninstall
    exit 0
  fi

  info "本次将执行的安装模块:"
  [[ "$DO_DTS"   -eq 1 ]] && info "  - DTS / Wi-Fi 参数（含 SPI1 Overlay: $([[ "$WITH_SPI1" -eq 1 ]] && echo 是 || echo 否)）"
  [[ "$DO_CODEC" -eq 1 ]] && info "  - RT5640 DKMS 内核驱动"
  [[ "$DO_AUDIO" -eq 1 ]] && info "  - Web 控制面板 (8787) + AirPlay / DLNA / 蓝牙音频"
  [[ "$DO_EPD"   -eq 1 ]] && info "  - 7.5\" 三色墨水屏驱动 + BME280 显示服务"
  [[ "$DO_IR"    -eq 1 ]] && info "  - 板载红外遥控器控制服务 (firefly-ir)"

  if ! confirm "确认开始安装？"; then
    info "已取消。"
    exit 0
  fi

  [[ "$DO_DTS"   -eq 1 ]] && install_dts
  [[ "$DO_CODEC" -eq 1 ]] && install_codec
  [[ "$DO_AUDIO" -eq 1 ]] && install_audio
  [[ "$DO_EPD"   -eq 1 ]] && install_epd
  [[ "$DO_IR"    -eq 1 ]] && install_ir

  printf '\n'
  ok "所选模块安装完成！"
  if [[ "$DO_DTS" -eq 1 || "$DO_CODEC" -eq 1 ]]; then
    warn "已更新设备树或内核驱动，请确认 /boot/extlinux/extlinux.conf 后执行 sudo reboot 重启生效。"
  fi
}

main "$@"
