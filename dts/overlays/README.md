# 初版 Firefly RK3399 设备树覆盖层（Overlays）

- `firefly-wifi50.dts`：将 `sdio0` 限制为 50 MHz。
- `firefly-rt5640-power.dts`：同时调整 LDO1、LDO7、音频 IO 电压域和 HDMI 0.9 V 供电。
- `firefly-epd-spi1.dts`：启用 SPI1 并挂载 `gooddisplay,gdey075z08` 节点（用于 7.5 英寸墨水屏硬件 SPI 传输）。

前两份覆盖层按 `firefly-wifi50` -> `firefly-rt5640-power` 的顺序合并。

## 离线编译与一致性验证

在板端安装依赖：

```bash
sudo apt install device-tree-compiler python3
```

运行验证脚本（仅写入脚本所在目录，生成 `merged.dtb` 作为离线验证产物）：

```bash
bash verify.sh /boot/dtb/rockchip/rk3399-firefly.dtb /boot/dtb/rockchip/rk3399-firefly-wifi50-rt5640.dtb
```

`verify.sh` 会：
1. 校验基础 DTB 的 SHA-256 哈希，若内核升级导致原版 DTB 发生变化则拒绝执行，提醒你重新核对各电源节点；
2. 将 `firefly-wifi50.dts` 和 `firefly-rt5640-power.dts` 编译为 `.dtbo`；
3. 使用 `fdtoverlay` 合并为 `merged.dtb`，并与参考 DTB 反编译逐行比对（排除 `__symbols__` 差异）。

## 注意事项

- 基树的符号名保留原义，合并后 `vcca0v9_hdmi` 仍指向已改为 1.8 V 的 LDO7。不要再按旧电压名称叠加其他供电补丁。
- 仅修改设备树不足以让 RT5640 正常适配所有采样率，仍需配合 `codec-fix/` 中匹配当前内核的 `snd-soc-rt5640.ko` 模块。
- 测试新 DTB 前请务必保留原启动入口与可启动 SD 卡。
