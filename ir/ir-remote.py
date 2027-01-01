#!/usr/bin/env python3
"""Firefly RK3399 onboard IR remote daemon & interactive learning tool.

Reads Linux input_event (EV_MSC / MSC_SCAN) directly from gpio-ir-receiver
with zero third-party dependencies, controlling AirPlay, DLNA, Bluetooth,
e-paper display pages, Bluetooth pairing, and onboard LED.
"""
import argparse, json, os, select, socket, struct, subprocess, sys, time
import http.client, xml.etree.ElementTree as ET
from pathlib import Path

EVENT_DEV = Path('/dev/input/by-path/platform-ir-receiver-event')
STATE_DIR = Path('/var/lib/firefly-panel')
MAP_FILE = STATE_DIR / 'ir-map.json'
EVENT_FMT = 'llHHI'  # 64-bit Linux struct input_event (24 bytes)
EVENT_SIZE = struct.calcsize(EVENT_FMT)
EV_MSC = 4
MSC_SCAN = 4

ACTIONS = [
    ('playpause',      '播放 / 暂停（自动作用于当前活跃音源）'),
    ('prev',           '上一曲'),
    ('next',           '下一曲'),
    ('vol_up',         '音量 +5%'),
    ('vol_down',       '音量 -5%'),
    ('mute',           '静音 / 恢复音量'),
    ('epd_cycle',      '墨水屏循环切换页面（天气/日历/历史/正在播放/室内曲线/照片）'),
    ('epd_photo_next', '墨水屏相框下一张照片'),
    ('bt_pairing',     '开关蓝牙 2 分钟配对模式'),
    ('led_toggle',     '开关板载工作 LED'),
]

REPEAT_ACTIONS = {'vol_up', 'vol_down'}
last_vol_cache = {}

def unwrap(v):
    if isinstance(v, dict) and 'data' in v:
        return unwrap(v['data'])
    return v

def write_json(path, data):
    tmp = path.with_name(path.name + '.next')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    try:
        tmp.chmod(0o640)
    except OSError:
        pass
    tmp.replace(path)

def transport(addr, action, value=None):
    vol = action in ('GetVolume', 'SetVolume')
    service = 'RenderingControl' if vol else 'AVTransport'
    endpoint = 'rendercontrol1' if vol else 'rendertransport1'
    extra = '<Channel>Master</Channel>' if vol else ''
    if action == 'Play':
        extra += '<Speed>1</Speed>'
    if value is not None:
        extra += f'<DesiredVolume>{value}</DesiredVolume>'
    ns = f'urn:schemas-upnp-org:service:{service}:1'
    body = f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><u:{action} xmlns:u="{ns}"><InstanceID>0</InstanceID>{extra}</u:{action}></s:Body></s:Envelope>'
    con = http.client.HTTPConnection(*addr, timeout=1)
    try:
        con.request('POST', '/upnp/control/' + endpoint, body, {'Content-Type': 'text/xml', 'SOAPAction': f'"{ns}#{action}"'})
        res = con.getresponse()
        if res.status != 200:
            raise ValueError()
        return {e.tag.split('}')[-1]: e.text or '' for e in ET.fromstring(res.read(262144)).iter()}
    finally:
        con.close()

def find_dlna():
    for row in Path('/proc/net/tcp').read_text().splitlines()[1:]:
        fields = row.split()
        host, port = fields[1].split(':')
        if fields[3] == '0A' and 49494 <= int(port, 16) <= 49500 and host != '00000000':
            addr = (socket.inet_ntoa(bytes.fromhex(host)[::-1]), int(port, 16))
            try:
                st = transport(addr, 'GetTransportInfo')['CurrentTransportState']
                return addr, st
            except Exception:
                continue
    return None, ''

def bt_find(iface):
    try:
        out = subprocess.check_output(
            ['busctl', '--timeout=1', '--json=short', 'call', 'org.bluez', '/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects'],
            timeout=2, stderr=subprocess.DEVNULL
        )
        objs = (json.loads(out).get('data') or [{}])[0]
        return [(p, ifaces[iface]) for p, ifaces in objs.items() if p.startswith('/org/bluez/hci0/dev_') and iface in ifaces]
    except Exception:
        return []

def detect_active_source():
    # Priority: actively playing AirPlay -> DLNA -> Bluetooth, then paused, then AirPlay fallback
    candidates = []
    try:
        out = subprocess.check_output(
            ['busctl', '--timeout=1', '--json=short', 'get-property', 'org.mpris.MediaPlayer2.ShairportSync',
             '/org/mpris/MediaPlayer2', 'org.mpris.MediaPlayer2.Player', 'PlaybackStatus'],
            timeout=2, stderr=subprocess.DEVNULL
        )
        st = str(unwrap(json.loads(out)) or '').lower()
        if st in ('playing', 'paused'):
            candidates.append((0 if st == 'playing' else 1, 'airplay', st))
    except Exception:
        pass
    addr, dst = find_dlna()
    if addr and dst in ('PLAYING', 'PAUSED_PLAYBACK', 'TRANSITIONING'):
        candidates.append((0 if dst == 'PLAYING' else 1, 'dlna', dst))
    for path, props in bt_find('org.bluez.MediaPlayer1'):
        st = str(unwrap(props.get('Status')) or '').lower()
        if st in ('playing', 'paused'):
            candidates.append((0 if st == 'playing' else 1, 'bluetooth', (path, st)))
            break
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1], candidates[0][2]
    return 'airplay', 'idle'

def do_transport(action):
    src, meta = detect_active_source()
    if src == 'airplay':
        method = {'playpause': 'PlayPause', 'next': 'Next', 'prev': 'Previous'}[action]
        subprocess.run(['busctl', '--timeout=2', 'call', 'org.mpris.MediaPlayer2.ShairportSync',
                        '/org/mpris/MediaPlayer2', 'org.mpris.MediaPlayer2.Player', method],
                       timeout=3, stderr=subprocess.DEVNULL)
    elif src == 'dlna':
        addr, st = find_dlna()
        if not addr:
            return
        if action == 'playpause':
            transport(addr, 'Pause' if st == 'PLAYING' else 'Play')
        else:
            transport(addr, 'Next' if action == 'next' else 'Previous')
    elif src == 'bluetooth':
        players = bt_find('org.bluez.MediaPlayer1')
        if not players:
            return
        path, props = players[0]
        st = str(unwrap(props.get('Status')) or '').lower()
        method = ('Pause' if st == 'playing' else 'Play') if action == 'playpause' else ('Next' if action == 'next' else 'Previous')
        subprocess.run(['busctl', '--timeout=2', 'call', 'org.bluez', path, 'org.bluez.MediaPlayer1', method],
                       timeout=3, stderr=subprocess.DEVNULL)

def do_volume(delta=None, toggle_mute=False):
    src, _ = detect_active_source()
    if src == 'airplay':
        iface = 'org.gnome.ShairportSync'
        args = [iface, '/org/gnome/ShairportSync', iface, 'Volume']
        db = float(subprocess.check_output(['busctl', '--timeout=1', 'get-property', *args], timeout=2).split()[-1])
        cur = 0 if db < -30 else min(100, max(1, round((db + 30) / 0.3)))
        if toggle_mute:
            nxt = last_vol_cache.get('airplay', 40) if cur == 0 else 0
            if cur > 0:
                last_vol_cache['airplay'] = cur
        else:
            nxt = min(100, max(0, cur + delta))
        new_db = -144 if nxt == 0 else round(nxt * 0.3 - 30, 2)
        subprocess.run(['busctl', '--timeout=1', '--', 'set-property', *args, 'd', str(new_db)], timeout=2)
    elif src == 'dlna':
        addr, _ = find_dlna()
        if not addr:
            return
        cur = int(transport(addr, 'GetVolume')['CurrentVolume'])
        if toggle_mute:
            nxt = last_vol_cache.get('dlna', 40) if cur == 0 else 0
            if cur > 0:
                last_vol_cache['dlna'] = cur
        else:
            nxt = min(100, max(0, cur + delta))
        transport(addr, 'SetVolume', nxt)
    elif src == 'bluetooth':
        for path, props in bt_find('org.bluez.MediaTransport1'):
            vol = unwrap(props.get('Volume'))
            if vol is None:
                continue
            cur = min(100, max(0, round(int(vol) * 100 / 127)))
            if toggle_mute:
                nxt = last_vol_cache.get('bluetooth', 40) if cur == 0 else 0
                if cur > 0:
                    last_vol_cache['bluetooth'] = cur
            else:
                nxt = min(100, max(0, cur + delta))
            raw = min(127, max(0, round(nxt * 127 / 100)))
            subprocess.run(['busctl', '--timeout=1', 'set-property', 'org.bluez', path,
                            'org.bluez.MediaTransport1', 'Volume', 'q', str(raw)], timeout=2)
            break

def do_epd_cycle():
    cfg_path = STATE_DIR / 'display.json'
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    modes = ['calendar', 'history', 'nowplaying', 'sensor']
    if cfg.get('city') or cfg.get('lat') is not None:
        modes.insert(0, 'weather')
    if list(STATE_DIR.glob('slide-*.bin')) or (STATE_DIR / 'photo.bin').is_file():
        modes.append('photo')
    cur = cfg.get('mode', 'calendar')
    nxt = modes[(modes.index(cur) + 1) % len(modes)] if cur in modes else modes[0]
    cfg['mode'] = nxt
    cfg['revision'] = time.time()
    write_json(cfg_path, cfg)

def do_epd_photo_next():
    cfg_path = STATE_DIR / 'display.json'
    cfg = json.loads(cfg_path.read_text()) if cfg_path.exists() else {}
    first = STATE_DIR / 'photo.bin'
    items = ([first.name] if first.is_file() else []) + sorted(x.name for x in STATE_DIR.glob('slide-*.bin'))
    if not items:
        return
    order = cfg.get('order') if sorted(cfg.get('order', [])) == sorted(items) else items
    try:
        cur = Path('/run/firefly-epd/current').read_text().strip()
    except OSError:
        cur = cfg.get('start', '')
    nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else order[0]
    cfg.update(mode='photo', order=order, start=nxt, revision=time.time())
    write_json(cfg_path, cfg)

def do_bt_pairing():
    args = ['org.bluez', '/org/bluez/hci0', 'org.bluez.Adapter1']
    res = subprocess.check_output(['busctl', 'get-property', *args, 'Discoverable', 'Pairable'], timeout=2)
    enable = res.splitlines() != [b'b true', b'b true']
    for key in ('Pairable', 'Discoverable'):
        subprocess.run(['busctl', 'set-property', *args, key, 'b', str(enable).lower()], timeout=2)

def do_led_toggle():
    led_file = STATE_DIR / 'work-led-on'
    enable = not led_file.exists()
    if enable:
        led_file.touch()
    else:
        led_file.unlink(missing_ok=True)
    (STATE_DIR / 'work-led-apply').write_text('1' if enable else '0')

def dispatch(action):
    try:
        if action in ('playpause', 'prev', 'next'):
            do_transport(action)
        elif action == 'vol_up':
            do_volume(delta=5)
        elif action == 'vol_down':
            do_volume(delta=-5)
        elif action == 'mute':
            do_volume(toggle_mute=True)
        elif action == 'epd_cycle':
            do_epd_cycle()
        elif action == 'epd_photo_next':
            do_epd_photo_next()
        elif action == 'bt_pairing':
            do_bt_pairing()
        elif action == 'led_toggle':
            do_led_toggle()
        print(f'[IR] executed: {action}', flush=True)
    except Exception as exc:
        print(f'[IR] action {action} failed: {exc}', file=sys.stderr, flush=True)

def read_scancodes(dev_path):
    with open(dev_path, 'rb', buffering=0) as f:
        while True:
            raw = f.read(EVENT_SIZE)
            if len(raw) != EVENT_SIZE:
                break
            _, _, ev_type, ev_code, ev_val = struct.unpack(EVENT_FMT, raw)
            if ev_type == EV_MSC and ev_code == MSC_SCAN:
                yield f'0x{ev_val:x}'

def monitor(dev_path):
    print(f'监听红外扫描码 ({dev_path})，请对准板载红外接收头按遥控器按键（Ctrl+C 退出）...', flush=True)
    for code in read_scancodes(dev_path):
        print(f'  scancode = {code}', flush=True)

def learn(dev_path):
    print('=== Firefly RK3399 红外遥控器按键学习向导 ===')
    print(f'设备: {dev_path}')
    print('提示: 对准板载红外接收头按下对应按键；直接按键盘 Enter 可跳过该功能。\n')
    existing = {}
    if MAP_FILE.exists():
        try:
            existing = json.loads(MAP_FILE.read_text()).get('keys', {})
        except Exception:
            pass
    # Invert existing map for display
    by_action = {act: code for code, act in existing.items()}
    new_keys = dict(existing)

    fd = os.open(str(dev_path), os.O_RDONLY | os.O_NONBLOCK)
    try:
        for act, desc in ACTIONS:
            # Drain stale events
            while select.select([fd], [], [], 0.05)[0]:
                os.read(fd, EVENT_SIZE)
            cur_hint = f' [当前: {by_action[act]}]' if act in by_action else ''
            print(f'请按下 [{act}] ({desc}){cur_hint}，或按 Enter 跳过: ', end='', flush=True)
            captured = None
            while True:
                rlist, _, _ = select.select([fd, sys.stdin.fileno()], [], [])
                if sys.stdin.fileno() in rlist:
                    sys.stdin.readline()
                    print('  -> 已跳过')
                    break
                if fd in rlist:
                    raw = os.read(fd, EVENT_SIZE)
                    if len(raw) == EVENT_SIZE:
                        _, _, ev_type, ev_code, ev_val = struct.unpack(EVENT_FMT, raw)
                        if ev_type == EV_MSC and ev_code == MSC_SCAN:
                            captured = f'0x{ev_val:x}'
                            print(f'  -> 已记录 {captured}')
                            time.sleep(0.35)
                            break
            if captured:
                # Remove old binding for same action or same scancode
                new_keys = {k: v for k, v in new_keys.items() if v != act and k != captured}
                new_keys[captured] = act
    finally:
        os.close(fd)

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    write_json(MAP_FILE, {'keys': new_keys})
    print(f'\n已保存 {len(new_keys)} 个按键映射到 {MAP_FILE}。')
    print('正在重启 firefly-ir.service 使新映射生效...')
    subprocess.run(['systemctl', 'restart', 'firefly-ir.service'], check=False)

def daemon(dev_path):
    last_mtime = 0
    keymap = {}
    last_seen = {}
    while True:
        if not dev_path.exists():
            time.sleep(3)
            continue
        try:
            for code in read_scancodes(dev_path):
                try:
                    st = MAP_FILE.stat()
                    if st.st_mtime_ns != last_mtime:
                        keymap = json.loads(MAP_FILE.read_text()).get('keys', {})
                        last_mtime = st.st_mtime_ns
                except (OSError, ValueError):
                    pass
                action = keymap.get(code)
                if not action:
                    continue
                now = time.monotonic()
                cooldown = 0.14 if action in REPEAT_ACTIONS else 0.38
                if now - last_seen.get(code, 0) < cooldown:
                    continue
                last_seen[code] = now
                dispatch(action)
        except OSError as exc:
            print(f'[IR] device error: {exc}', file=sys.stderr, flush=True)
            time.sleep(3)

def main():
    p = argparse.ArgumentParser(description='Firefly RK3399 onboard IR remote control')
    p.add_argument('--device', default=str(EVENT_DEV), help='IR input event device path')
    p.add_argument('--monitor', action='store_true', help='Print raw IR scancodes')
    p.add_argument('--learn', action='store_true', help='Interactive remote button learning wizard')
    args = p.parse_args()
    dev = Path(args.device)
    if args.monitor:
        monitor(dev)
    elif args.learn:
        learn(dev)
    else:
        daemon(dev)

if __name__ == '__main__':
    main()
