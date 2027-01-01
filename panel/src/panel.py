import json, time, secrets, threading, os, subprocess, re, ipaddress
import hmac, tempfile, shutil, http.client, socket
import xml.etree.ElementTree as ET
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import unquote, urlsplit

folder=Path('/var/lib/firefly-panel')
pin=Path(os.environ['CREDENTIALS_DIRECTORY'],'code').read_text().strip()
static=Path(__file__).parent
services={'airplay':'shairport-sync','dlna':'gmediarender','bluetooth':'bluealsa-aplay'}
lock=threading.Lock()
auth_lock=threading.Lock()
failures={}
pin_file=folder/'access.hmac'
PHOTO_RE=re.compile(r'^(photo|slide-[0-9]+-[0-9a-f]{64})[.]bin$')
BT_DEV_RE=re.compile(r'^/org/bluez/hci0/dev_[0-9A-F]{2}(?:_[0-9A-F]{2}){5}$')
TIME_RE=re.compile(r'^(?:[01][0-9]|2[0-3]):[0-5][0-9]$')

def verifier(value):
    return hmac.digest(pin.encode(),value.encode(),'sha256')

def set_code(value):
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
        tmp.write(verifier(value))
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,pin_file)
    failures.clear()

def write_json(path,data):
    tmp=folder/(path.name+'.next')
    tmp.write_text(json.dumps(data,ensure_ascii=False))
    tmp.chmod(0o640)
    tmp.replace(path)

def outputs():
    found={}
    for file in sorted(Path('/sys/class/sound').glob('pcmC*D*p')):
        m=re.fullmatch(r'pcmC(\d+)D(\d+)p',file.name)
        if not m: continue
        i,d=m.groups()
        try:
            cid=Path('/proc/asound/card'+i+'/id').read_text().strip()
        except OSError:
            continue
        if not re.fullmatch('[a-zA-Z0-9_-]+',cid) or cid=='PCM5102A': continue
        key=cid+','+d
        found[key]=dict(number=i,usb=Path('/proc/asound/card'+i+'/usbid').exists())
    return found

def proc(service):
    pid=subprocess.check_output(['systemctl','show','-p','MainPID','--value',service],text=True,timeout=3).strip()
    try:
        args=Path('/proc',pid,'cmdline').read_bytes().decode().split(chr(0))
    except OSError:
        return pid,''
    return pid,next((x.split('=',1)[-1] for x in args if x.startswith(('plughw:','ff','--gstout-audiodevice='))),'')

def pairing(enable=None):
    args=['org.bluez','/org/bluez/hci0','org.bluez.Adapter1']
    try:
        for service in ('firefly-bt','bluealsa','bluealsa-aplay'):
            subprocess.run(['systemctl','is-active','--quiet',service],check=True,timeout=2)
        if enable is not None:
            for key in ('Pairable','Discoverable'):
                subprocess.run(['busctl','set-property',*args,key,'b',str(enable).lower()],check=True,timeout=2)
        result=subprocess.check_output(['busctl','get-property',*args,'Discoverable','Pairable'],timeout=2)
        return result.splitlines()==[b'b true',b'b true']
    except (OSError,subprocess.SubprocessError):
        return None

def unwrap(v):
    if isinstance(v,dict) and 'data' in v: return unwrap(v['data'])
    if isinstance(v,list): return ' / '.join(map(str,v))
    return v

def bt_managed_objects():
    try:
        out=subprocess.check_output(
            ['busctl','--timeout=1','--json=short','call','org.bluez','/','org.freedesktop.DBus.ObjectManager','GetManagedObjects'],
            timeout=2,stderr=subprocess.DEVNULL
        )
        data=json.loads(out).get('data') or []
        return data[0] if data and isinstance(data[0],dict) else {}
    except (OSError,subprocess.SubprocessError,ValueError,IndexError):
        return {}

def bt_devices():
    objs=bt_managed_objects()
    items=[]
    for path,ifaces in sorted(objs.items()):
        if not BT_DEV_RE.match(path): continue
        dev=ifaces.get('org.bluez.Device1')
        if not isinstance(dev,dict): continue
        paired=bool(unwrap(dev.get('Paired')))
        connected=bool(unwrap(dev.get('Connected')))
        if not paired and not connected: continue
        name=str(unwrap(dev.get('Alias')) or unwrap(dev.get('Name')) or unwrap(dev.get('Address')) or path)
        addr=str(unwrap(dev.get('Address')) or '')
        items.append(dict(path=path,name=name[:60],address=addr,connected=connected,paired=paired))
    items.sort(key=lambda x:(not x['connected'],x['name'].lower()))
    return items

def bt_device_action(path,action):
    if not BT_DEV_RE.match(path) or action not in ('disconnect','remove'): return False
    try:
        if action=='disconnect':
            subprocess.run(['busctl','--timeout=3','call','org.bluez',path,'org.bluez.Device1','Disconnect'],check=True,timeout=4)
        else:
            subprocess.run(['busctl','--timeout=3','call','org.bluez','/org/bluez/hci0','org.bluez.Adapter1','RemoveDevice','o',path],check=True,timeout=4)
        return True
    except (OSError,subprocess.SubprocessError):
        return False

def bt_find_iface(iface_name):
    objs=bt_managed_objects()
    found=[]
    for path,ifaces in objs.items():
        if path.startswith('/org/bluez/hci0/dev_') and iface_name in ifaces:
            found.append((path,ifaces[iface_name]))
    return found

cpu_guard=threading.Lock()
cpu_sample=None
cpu_percent=None

def system_stats():
    global cpu_sample,cpu_percent
    info={}
    try:
        with cpu_guard:
            now=time.monotonic()
            if not cpu_sample or now-cpu_sample[0]>=1:
                ticks=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:9]))
                total,idle=sum(ticks),sum(ticks[3:5])
                if cpu_sample and total>cpu_sample[1]:
                    busy=100*(1-(idle-cpu_sample[2])/(total-cpu_sample[1]))
                    cpu_percent=round(max(0,min(100,busy)),1)
                cpu_sample=now,total,idle
            info['cpu']=cpu_percent
    except (OSError,ValueError,IndexError): pass
    for zone in Path('/sys/class/thermal').glob('thermal_zone*'):
        try:
            name=(zone/'type').read_text().strip()
            if name in ('cpu-thermal','gpu-thermal'):
                info[name]=round(int((zone/'temp').read_text())/1000,1)
        except (OSError,ValueError): pass
    try:
        m={line.split(':')[0]:int(line.split()[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith(('MemTotal:','MemAvailable:'))}
        info['ram']=[m['MemTotal']-m['MemAvailable'],m['MemTotal']]
        disk=shutil.disk_usage('/')
        info['disk']=[disk.used,disk.total,disk.free]
        info['minutes']=int(float(Path('/proc/uptime').read_text().split()[0])/60)
        info['load']=round(os.getloadavg()[0],2)
    except (OSError,ValueError,KeyError,IndexError): pass
    return info

def photos():
    first=folder/'photo.bin'
    return ([first.name] if first.is_file() else [])+sorted(x.name for x in folder.glob('slide-*.bin'))

def album_status(opt):
    items=photos()
    try: current=Path('/run/firefly-epd/current').read_text().strip()
    except OSError: current=''
    opt['count']=len(items)
    opt['number']=items.index(current)+1 if current in items else 0
    return opt

led_file=folder/'work-led-on'

def work_led():
    try:
        return int(Path('/sys/class/leds/work/brightness').read_text())>0
    except (OSError,ValueError):
        return None

def set_led(enable):
    if work_led() is None: return None
    if enable:
        led_file.touch()
    else:
        led_file.unlink(missing_ok=True)
    # Reapply even when the preference is unchanged but hardware has drifted.
    (folder/'work-led-apply').write_text('1' if enable else '0')
    for _ in range(40):
        if work_led() is enable: return enable
        time.sleep(.05)
    return None

def status():
    result={}
    for source,unit in services.items():
        active=proc(unit)[1]
        output=(folder/source).read_text().strip().split('=',1)[1]
        prefix,key=output.split(':')
        rate,fmt=('0','AUTO') if prefix=='plughw' else prefix[2:].split('_',1)
        result[source]=dict(key=key,active=active==output,rate=int(rate),fmt=fmt)
    try: opt=json.loads((folder/'display.json').read_text())
    except (OSError,ValueError): opt={'mode':'calendar'}
    try: opt['state']=Path('/run/firefly-epd/state').read_text()
    except OSError: opt['state']='等待刷新'
    try: opt['preview']=str(Path('/run/firefly-epd/screen.png').stat().st_mtime_ns)
    except OSError: pass
    if opt.get('coords') and 'lat' in opt and 'lon' in opt:
        opt['lonlat']=f"{opt['lon']}, {opt['lat']}"
    return dict(cards=outputs(),routes=result,pairing=pairing(),btDevices=bt_devices(),display=album_status(opt),system=system_stats(),led=work_led())

def commit(source,key):
    tmp=folder/(source+'.next')
    tmp.write_text('FF_OUTPUT='+key+'\n')
    tmp.replace(folder/source)

def switch(source,card,rate=0,fmt='AUTO'):
    cards=outputs()
    if source not in services or card not in cards: return False
    if type(rate)!=int or rate not in (0,44100,48000,88200,96000,176400,192000): return False
    if fmt not in ('AUTO','S16_LE','S24_LE','S24_3LE','S32_LE'): return False
    if card.startswith('rockchiprt5640c,') and (rate>96000 or fmt in ('S24_3LE','S32_LE')): return False
    prefix='plughw' if not rate and fmt=='AUTO' else f'ff{rate}_{fmt}'
    key=prefix+':'+card
    unit=services[source]
    previous=(folder/source).read_text().strip().split('=',1)[1]
    pid,active=proc(unit)
    if previous==active==key: return True
    commit(source,key)
    for _ in range(30):
        time.sleep(.35)
        current,active=proc(unit)
        if current!=pid and active==key:
            time.sleep(.75)
            if proc(unit)==(current,key) and card in outputs(): return True
            break
    commit(source,previous)
    return False

# Local read-only playback metadata & transport controls
def track(state,tags,pos,length):
    def get(*keys):
        return next((str(tags[k]).strip() for k in keys if tags.get(k)),'')
    return dict(state=state,title=get('title')[:300],artist=get('artist','creator','albumartist')[:300],
                album=get('album')[:300],position=max(0,pos),duration=max(0,length),
                lyrics=get('astext','lyrics','unsyncedlyrics','syncedlyrics')[:64000])

def air():
    mpris='org.mpris.MediaPlayer2'
    args=['busctl','--timeout=1','--json=short','get-property',mpris+'.ShairportSync','/org/mpris/MediaPlayer2',mpris+'.Player','Metadata','PlaybackStatus','Position']
    lines=subprocess.check_output(args,timeout=2,stderr=subprocess.DEVNULL).splitlines()
    tags,state,pos=[json.loads(s)['data'] for s in lines]
    tags={k.split(':')[-1].lower():unwrap(v) for k,v in tags.items()}
    if state not in ('Playing','Paused'): return {'state':'idle'}
    length=int(tags.get('length') or 0)/1e6
    return track(state.lower(),tags,float(pos)/1e6,length)

def seconds(value):
    try:
        h,m,s=value.split(':')
        return 3600*int(h)+60*int(m)+float(s)
    except (AttributeError,ValueError): return 0

def transport(addr,action,value=None):
    volume=action in ('GetVolume','SetVolume')
    service='RenderingControl' if volume else 'AVTransport'
    endpoint='rendercontrol1' if volume else 'rendertransport1'
    extra='<Channel>Master</Channel>' if volume else ''
    if action=='Play': extra+='<Speed>1</Speed>'
    if value is not None: extra+=f'<DesiredVolume>{value}</DesiredVolume>'
    ns=f'urn:schemas-upnp-org:service:{service}:1'
    body=f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><u:{action} xmlns:u="{ns}"><InstanceID>0</InstanceID>{extra}</u:{action}></s:Body></s:Envelope>'
    con=http.client.HTTPConnection(*addr,timeout=1)
    try:
        con.request('POST','/upnp/control/'+endpoint,body,{'Content-Type':'text/xml','SOAPAction':f'"{ns}#{action}"'})
        res=con.getresponse()
        if res.status!=200: raise ValueError()
        return {e.tag.split('}')[-1]:e.text or '' for e in ET.fromstring(res.read(262144)).iter()}
    finally:
        con.close()

def renderer():
    for row in Path('/proc/net/tcp').read_text().splitlines()[1:]:
        fields=row.split()
        host,port=fields[1].split(':')
        if fields[3]=='0A' and 49494<=int(port,16)<=49500 and host!='00000000':
            addr=(socket.inet_ntoa(bytes.fromhex(host)[::-1]),int(port,16))
            try:
                state=transport(addr,'GetTransportInfo')['CurrentTransportState']
            except (KeyError,ValueError,ET.ParseError,OSError,http.client.HTTPException):
                continue
            return addr,state
    raise OSError('No renderer')

def dlna():
    addr,state=renderer()
    if state not in ('PLAYING','PAUSED_PLAYBACK','TRANSITIONING'): return {'state':'idle'}
    return dlna_track(state,transport(addr,'GetPositionInfo'))

def bt_track():
    players=bt_find_iface('org.bluez.MediaPlayer1')
    if not players:
        devs=bt_devices()
        return {'state':'idle'} if any(d['connected'] for d in devs) else {'state':'idle'}
    for _,props in players:
        st=str(unwrap(props.get('Status')) or '').lower()
        if st in ('playing','paused'):
            raw_track=unwrap(props.get('Track')) or {}
            tags={k.lower():unwrap(v) for k,v in raw_track.items()} if isinstance(raw_track,dict) else {}
            pos=float(unwrap(props.get('Position')) or 0)/1000.0
            dur=float(tags.get('duration') or 0)/1000.0
            return track(st,tags,pos,dur)
    return {'state':'idle'}

volume_errors=(OSError,ValueError,KeyError,subprocess.SubprocessError,ET.ParseError,http.client.HTTPException)
def level(source,value=None):
    if source=='airplay':
        interface='org.gnome.ShairportSync'
        args=[interface,'/org/gnome/ShairportSync',interface,'Volume']
        if value is not None:
            db=-144 if value==0 else round(value*0.3-30,2)
            subprocess.run(['busctl','--timeout=1','--','set-property',*args,'d',str(db)],check=True,timeout=2)
        db=float(subprocess.check_output(['busctl','--timeout=1','get-property',*args],timeout=2).split()[-1])
        return 0 if db < -30 else min(100,max(1,round((db+30)/0.3)))
    if source=='bluetooth':
        transports=bt_find_iface('org.bluez.MediaTransport1')
        for path,props in transports:
            if str(unwrap(props.get('State')) or '').lower() in ('active','idle','pending'):
                if value is not None:
                    raw=min(127,max(0,round(value*127/100)))
                    subprocess.run(['busctl','--timeout=1','set-property','org.bluez',path,'org.bluez.MediaTransport1','Volume','q',str(raw)],check=True,timeout=2)
                    return value
                vol=unwrap(props.get('Volume'))
                if vol is None: return None
                return min(100,max(0,round(int(vol)*100/127)))
        return None
    addr,_=renderer()
    if value is not None: transport(addr,'SetVolume',value)
    return int(transport(addr,'GetVolume')['CurrentVolume'])

def control(source,action):
    if source not in ('airplay','dlna','bluetooth') or action not in ('playpause','next','prev'):
        return False
    try:
        if source=='airplay':
            method={'playpause':'PlayPause','next':'Next','prev':'Previous'}[action]
            mpris='org.mpris.MediaPlayer2'
            subprocess.run(['busctl','--timeout=2','call',mpris+'.ShairportSync','/org/mpris/MediaPlayer2',mpris+'.Player',method],check=True,timeout=3)
            return True
        if source=='dlna':
            addr,state=renderer()
            if action=='playpause':
                transport(addr,'Pause' if state=='PLAYING' else 'Play')
            else:
                transport(addr,'Next' if action=='next' else 'Previous')
            return True
        players=bt_find_iface('org.bluez.MediaPlayer1')
        if not players: return False
        path,props=players[0]
        st=str(unwrap(props.get('Status')) or '').lower()
        method=('Pause' if st=='playing' else 'Play') if action=='playpause' else ('Next' if action=='next' else 'Previous')
        subprocess.run(['busctl','--timeout=2','call','org.bluez',path,'org.bluez.MediaPlayer1',method],check=True,timeout=3)
        return True
    except volume_errors:
        return False

def dlna_track(state,info):
    tags={}
    try:
        for e in ET.fromstring(info.get('TrackMetaData') or '<empty/>').iter():
            tags.setdefault(e.tag.split('}')[-1].lower(),e.text or '')
    except ET.ParseError: pass
    if not tags.get('title'):
        name=unquote(urlsplit(info.get('TrackURI','')).path.rsplit('/',1)[-1])
        if re.search(r'\.(flac|mp3|m4a|wav|ogg|aac|opus|alac)$',name,re.I): tags['title']=name
    return track('paused' if state=='PAUSED_PLAYBACK' else 'playing',tags,seconds(info.get('RelTime')),seconds(info.get('TrackDuration')))

cache_time=0
cached={}
last_np=None
music_lock=threading.Lock()

def publish_nowplaying(snapshot):
    global last_np
    active=None
    for src,label in (('airplay','AirPlay'),('dlna','DLNA'),('bluetooth','蓝牙')):
        item=snapshot.get(src) or {}
        if item.get('state') in ('playing','paused') and (item.get('title') or item.get('artist')):
            active=dict(source=label,state=item['state'],title=item.get('title',''),artist=item.get('artist',''),album=item.get('album',''))
            break
    if active!=last_np:
        try:
            write_json(folder/'nowplaying.json',active or {'state':'idle'})
            last_np=active
        except OSError:
            pass

def music():
    global cache_time
    with music_lock:
        if time.monotonic()-cache_time>1.6:
            for key,func in [('airplay',air),('dlna',dlna),('bluetooth',bt_track)]:
                try: cached[key]=func()
                except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError,ET.ParseError,http.client.HTTPException):
                    cached[key]={'state':'unknown'}
                try: cached[key]['volume']=level(key)
                except volume_errors: cached[key]['volume']=None
            publish_nowplaying(cached)
            cache_time=time.monotonic()
        return cached.copy()

def sensor_history():
    try:
        items=json.loads((folder/'sensor-log.json').read_text())
        return items[-96:] if isinstance(items,list) else []
    except (OSError,ValueError):
        return []

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)
    def log_message(self,*args): pass
    def send(self,code,data,mime='application/json'):
        if not isinstance(data,bytes):
            data=json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)
    def auth(self):
        ip=self.client_address[0]
        now=time.monotonic()
        with auth_lock:
            recent=[t for t in failures.get(ip,[]) if now-t<60]
            if len(recent)>=5:
                self.send(429,{})
                return False
            expected=pin_file.read_bytes() if pin_file.exists() else verifier(pin)
            if not secrets.compare_digest(verifier(self.headers.get('X-Panel-Key','')),expected):
                failures[ip]=recent+[now]
                self.send(401,{})
                return False
            failures.pop(ip,None)
            return True
    def valid_origin(self):
        origin=self.headers.get('Origin','')
        host=self.headers.get('Host','')
        return bool(host) and origin in ('http://'+host,'https://'+host)
    def do_GET(self):
        if self.path=='/screen.png':
            if not self.auth(): return
            try: png=Path('/run/firefly-epd/screen.png').read_bytes()
            except OSError: return self.send(404,{})
            return self.send(200,png,'image/png')
        if self.path=='/photos':
            if not self.auth(): return
            try: current=Path('/run/firefly-epd/current').read_text().strip()
            except OSError: current=''
            return self.send(200,dict(items=photos(),current=current))
        if self.path.startswith('/photo/'):
            if not self.auth(): return
            name=self.path[7:]
            if not PHOTO_RE.match(name): return self.send(400,{})
            target=folder/name
            try: raw=target.read_bytes()
            except OSError: return self.send(404,{})
            return self.send(200,raw,'application/octet-stream')
        if self.path=='/sensor-history':
            if self.auth(): self.send(200,dict(items=sensor_history()))
            return
        if self.path=='/music':
            if self.auth(): self.send(200,music())
            return
        if self.path=='/status':
            if self.auth(): self.send(200,status())
            return
        assets={'/':('index.html','text/html'),'/panel.js':('panel.js','text/javascript'),'/panel.css':('panel.css','text/css'),'/marks.svg':('marks.svg','image/svg+xml'),'/license':('LICENSE','text/plain')}
        if self.path not in assets: return self.send(404,{})
        filename,mime=assets[self.path]
        self.send(200,(static/filename).read_bytes(),mime)
    def do_POST(self):
        global cache_time
        allowed=('/route','/code','/volume','/control','/pairing','/bt/device','/display','/photo/delete','/led')
        if self.path not in allowed: return self.send(404,{})
        if not self.auth(): return
        if not self.valid_origin(): return self.send(403,{})
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<(132000 if self.path=='/display' else 512): raise ValueError
            obj=json.loads(self.rfile.read(size))
            with lock:
                if not self.auth(): return
                if self.path=='/photo/delete':
                    name=obj.get('name','')
                    if not isinstance(name,str) or not PHOTO_RE.match(name): raise ValueError
                    target=folder/name
                    if not target.is_file(): return self.send(404,{})
                    target.unlink()
                    settings=folder/'display.json'
                    cfg=json.loads(settings.read_text()) if settings.exists() else {}
                    if isinstance(cfg.get('order'),list):
                        cfg['order']=[x for x in cfg['order'] if x!=name]
                        if cfg.get('start')==name:
                            cfg['start']=cfg['order'][0] if cfg['order'] else ''
                        write_json(settings,cfg)
                    return self.send(200,dict(items=photos(),display=album_status(cfg)))
                if self.path=='/display':
                    import urllib.request,urllib.parse,base64
                    if not isinstance(obj,dict): raise ValueError
                    settings=folder/'display.json'
                    saved=json.loads(settings.read_text()) if settings.exists() else {}
                    q_start=obj.get('quietStart',saved.get('quietStart',''))
                    q_end=obj.get('quietEnd',saved.get('quietEnd',''))
                    if not isinstance(q_start,str) or not isinstance(q_end,str): raise ValueError
                    if (q_start and not TIME_RE.match(q_start)) or (q_end and not TIME_RE.match(q_end)): raise ValueError
                    auto_np=bool(obj.get('autoNowPlaying',saved.get('autoNowPlaying',False)))
                    if obj.get('mode')=='photo':
                        cfg=saved.copy()
                        items=photos()
                        if obj.get('frame'):
                            import hashlib
                            frame=base64.b64decode(obj['frame'],validate=True)
                            if len(frame)!=96000:raise ValueError
                            digest=hashlib.sha256(frame).hexdigest()
                            name=next((x for x in items if x.endswith('-'+digest+'.bin')),None)
                            if not name:
                                if len(items)>=200:return self.send(409,{})
                                name=f'slide-{time.time_ns()}-{digest}.bin'
                                tmp=folder/'photo.next'
                                tmp.write_bytes(frame)
                                tmp.chmod(0o640)
                                tmp.replace(folder/name)
                                items=photos()
                            if obj.get('append'):return self.send(200,dict(name=name,count=len(items)))
                            obj['start']=name
                        if not items:return self.send(422,{})
                        action=obj.get('action','play')
                        if action not in ('prev','next','play','shuffle'):raise ValueError
                        period=obj.get('period',cfg.get('period',0))
                        if type(period)!=int or period not in (0,5,10,15,30,60,120):raise ValueError
                        order=cfg.get('order',[])
                        if sorted(order)!=sorted(items) or action=='shuffle' or (period and not cfg.get('period')):
                            order=items.copy()
                            if period or action=='shuffle':secrets.SystemRandom().shuffle(order)
                        try: current=Path('/run/firefly-epd/current').read_text().strip()
                        except OSError: current=''
                        start=obj.get('start') or current
                        if start not in order:start=order[0]
                        if action in ('prev','next','shuffle'):
                            start=order[(order.index(start)+(-1 if action=='prev' else 1))%len(order)]
                        cfg.update(mode='photo',revision=time.time(),order=order,start=start,period=period,quietStart=q_start,quietEnd=q_end,autoNowPlaying=auto_np)
                        write_json(settings,cfg)
                        return self.send(200,album_status(cfg))
                    if obj.get('mode') in ('history','nowplaying','sensor'):
                        cfg=saved.copy()
                        cfg.update(mode=obj['mode'],revision=time.time(),quietStart=q_start,quietEnd=q_end,autoNowPlaying=auto_np)
                        write_json(settings,cfg)
                        return self.send(200,album_status(cfg))
                    if not isinstance(obj.get('city'),str):raise ValueError
                    city=obj['city'].strip()
                    if obj['mode'] not in ('calendar','weather','alternate') or len(city)>30: raise ValueError
                    cfg=dict(mode=obj['mode'],city=city,revision=time.time(),quietStart=q_start,quietEnd=q_end,autoNowPlaying=auto_np)
                    if cfg['mode']=='alternate':
                        items=photos()
                        cfg['order']=saved.get('order') if sorted(saved.get('order',[]))==sorted(items) and items else items
                    for key in ('weatherMin','calendarMin','historyMin','photoMin'):
                        value=obj.get(key,saved.get(key,30)) if cfg['mode']=='alternate' else saved.get(key,30)
                        if type(value)!=int or not 5<=value<=1440:raise ValueError
                        cfg[key]=value
                    coords=obj.get('lonlat',obj.get('coords',''))
                    if not isinstance(coords,str):raise ValueError
                    if coords.strip():
                        lat,lon=map(float,coords.replace('，',',').split(','))
                        if 'lonlat' in obj:lat,lon=lon,lat
                        if not (-90<=lat<=90 and -180<=lon<=180):raise ValueError
                        cfg.update(city=city or '本地',lat=lat,lon=lon,coords=f'{lat}, {lon}',lonlat=f'{lon}, {lat}',place='固定坐标')
                    elif city:
                        try:
                            url='https://geocoding-api.open-meteo.com/v1/search?language=zh&count=1&name='+urllib.parse.quote(city.removesuffix('市'))
                            with urllib.request.urlopen(url,timeout=5) as f:
                                place=json.load(f)['results'][0]
                            cfg.update(lat=place['latitude'],lon=place['longitude'],place=place.get('admin1','')+' '+place['name'])
                        except (OSError,KeyError,ValueError,IndexError):return self.send(422,{})
                    elif cfg['mode']!='calendar':raise ValueError
                    write_json(settings,cfg)
                    return self.send(200,album_status(cfg))
                if self.path=='/led':
                    if type(obj['enable'])!=bool: raise ValueError
                    try: actual=set_led(obj['enable'])
                    except OSError: actual=None
                    return self.send(503 if actual is None else 200,{'led':actual})
                if self.path=='/pairing':
                    if type(obj['enable'])!=bool: raise ValueError
                    state=pairing(obj['enable'])
                    return self.send(200 if state==obj['enable'] else 503,{'pairing':state})
                if self.path=='/bt/device':
                    ok=bt_device_action(obj.get('path',''),obj.get('action',''))
                    return self.send(200 if ok else 503,{'btDevices':bt_devices()})
                if self.path=='/control':
                    ok=control(obj.get('source',''),obj.get('action',''))
                    if ok:
                        with music_lock: cache_time=0
                    return self.send(200 if ok else 503,{'ok':ok})
                if self.path=='/volume':
                    source,value=obj['source'],obj['volume']
                    if source not in ('airplay','dlna','bluetooth') or type(value)!=int or not 0<=value<=100: raise ValueError
                    with music_lock:
                        cache_time=0
                        try: actual=level(source,value)
                        except volume_errors: return self.send(503,{})
                    return self.send(200,{'volume':actual})
                if self.path=='/code':
                    if not re.fullmatch('[0-9]{4,8}',obj['code']): raise ValueError
                    with auth_lock:
                        set_code(obj['code'])
                    return self.send(200,{'saved':True})
                ok=switch(obj['source'],obj['key'],obj.get('rate',0),obj.get('fmt','AUTO'))
            self.send(200 if ok else 409,status())
        except (ValueError,KeyError,TypeError):
            self.send(400,{})

class Server(ThreadingHTTPServer):
    def verify_request(self,request,address):
        ip=ipaddress.ip_address(address[0])
        return ip.is_private and not ip.is_unspecified

if __name__=='__main__':
    Server(('0.0.0.0',8787),Handler).serve_forever()
