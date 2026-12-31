import os
import re
from pathlib import Path

route=Path(os.environ['CREDENTIALS_DIRECTORY'],'route')
output='plughw:rockchiprt5640c,0'
if route.is_file() and not route.is_symlink():
    value=route.read_text().strip()
    if re.fullmatch(r'FF_OUTPUT=(?:plughw|ff(?:0|44100|48000|88200|96000|176400|192000)_(?:AUTO|S16_LE|S24_LE|S24_3LE|S32_LE)):[A-Za-z0-9_-]+,[0-9]+',value):
        output=value.split('=',1)[1]
os.execl('/usr/bin/bluealsa-aplay','bluealsa-aplay','-S','--volume=software','--single-audio','-D',output)
