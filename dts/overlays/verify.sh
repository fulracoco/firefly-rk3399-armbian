#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
base=${1:-/boot/dtb/rockchip/rk3399-firefly.dtb}
ref=${2:-/boot/dtb/rockchip/rk3399-firefly-wifi50-rt5640.dtb}
# A kernel update can change regulator assignments. Refuse an unreviewed base.
echo '1777eb48f5ad19821bcc5e37e6fd7cbe36e0f53e3d876dc4284c5a6f741fdab6  '"$base" | sha256sum -c -
for n in firefly-wifi50 firefly-rt5640-power
do
 dtc -@ -I dts -O dtb -o "$n.dtbo" "$n.dts"
done
fdtoverlay -i "$base" -o merged.dtb firefly-wifi50.dtbo firefly-rt5640-power.dtbo
python3 - "$ref" <<'PY'
import subprocess,sys,re,difflib
def canonical(path):
    data=subprocess.check_output(['dtc','-qqq','-s','-I','dtb','-O','dts',path],text=True)
    return re.sub(r'\n\t__symbols__ \{.*?\n\t\};','',data,flags=re.S).splitlines()
a,b=canonical(sys.argv[1]),canonical('merged.dtb')
if a!=b:
    print('\n'.join(difflib.unified_diff(a,b))[:1400])
    sys.exit(1)
print('PASS: all nodes and properties match, excluding __symbols__.')
PY
