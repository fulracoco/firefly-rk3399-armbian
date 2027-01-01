import calendar,datetime as dt,json,time,sys,urllib.request,urllib.parse,subprocess,traceback
from pathlib import Path
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFont,ImageChops
from lunar_python import Solar
from lunar_python.util import HolidayUtil
from sensor import read_sensor, LOG_PATH

cache=Path('/run/firefly-epd')
cfg=Path('/var/lib/firefly-panel/display.json')
np_file=Path('/var/lib/firefly-panel/nowplaying.json')
weather_cache=cache/'weather-cache.json'
red=(220,0,0)
black=(0,0,0)
white=(255,255,255)
week='一二三四五六日'

@lru_cache
def font(n,bold):
 return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',n)

def slide(opt,previous=None):
 order=opt.get('order') or ['photo.bin']
 if previous in order:return order[(order.index(previous)+1)%len(order)]
 return opt.get('start',order[0])

def photo_page(mode,name='photo.bin'):
 import re
 if not re.fullmatch(r'(photo|slide-[0-9]+-[0-9a-f]{64})[.]bin',name):raise ValueError('invalid filename')
 size=(800,480)
 raw=(cfg.parent/name).read_bytes()
 n=size[0]*size[1]//8
 if len(raw)!=2*n:raise ValueError('image length')
 im=Image.new('RGB',size,white)
 for data,color in [(raw[n:],red),(raw[:n],black)]:
  im.paste(color,(0,0,*size),ImageChops.invert(Image.frombytes('1',size,data)))
 return im,raw

def in_quiet_hours(opt,now=None):
 qs,qe=opt.get('quietStart',''),opt.get('quietEnd','')
 if not qs or not qe or qs==qe:return False
 try:
  sh,sm=map(int,qs.split(':'))
  eh,em=map(int,qe.split(':'))
 except ValueError:
  return False
 now=now or dt.datetime.now()
 cur=now.hour*60+now.minute
 start,end=sh*60+sm,eh*60+em
 return (start<=cur<end) if start<end else (cur>=start or cur<end)

def read_nowplaying():
 try:
  data=json.loads(np_file.read_text())
  if isinstance(data,dict) and data.get('state') in ('playing','paused') and (data.get('title') or data.get('artist')):
   return data
 except (OSError,ValueError):
  pass
 return None

def fetch_weather(lat,lon):
 query=urllib.parse.urlencode(dict(
  latitude=lat,longitude=lon,timezone='auto',forecast_days=6,
  hourly='temperature_2m,precipitation_probability,weather_code',
  current='temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m',
  daily='weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset'
 ))
 cached_flag=False
 try:
  with urllib.request.urlopen('https://api.open-meteo.com/v1/forecast?'+query,timeout=12) as f:
   w=json.load(f)
  aqi=None
  try:
   aq_q=urllib.parse.urlencode(dict(latitude=lat,longitude=lon,current='us_aqi,pm2_5'))
   with urllib.request.urlopen('https://air-quality-api.open-meteo.com/v1/air-quality?'+aq_q,timeout=6) as af:
    aqi=json.load(af).get('current')
  except Exception:
   pass
  w['_aqi']=aqi
  w['_at']=dt.datetime.now().strftime('%H:%M')
  try: weather_cache.write_text(json.dumps(w))
  except OSError: pass
  return w,cached_flag
 except Exception:
  if weather_cache.exists():
   return json.loads(weather_cache.read_text()),True
  raise

def wrap_lines(text,size,max_w,max_lines=2):
 f=font(size,False)
 lines,cur=[],''
 for ch in text:
  if f.getlength(cur+ch)>max_w and cur:
   lines.append(cur)
   cur=ch
   if len(lines)==max_lines:
    lines[-1]=lines[-1][:-1]+'…'
    return lines
  else:
   cur+=ch
 if cur:lines.append(cur)
 return lines[:max_lines]

def render(page,city='',lat=0,lon=0):
 now=dt.datetime.now()
 today=now.date()
 solar=Solar.fromYmd(today.year,today.month,today.day)
 moon=solar.getLunar()
 lunar=moon.getMonthInChinese()+'月'+moon.getDayInChinese()
 im=Image.new('RGB',(800,480),white)
 d=ImageDraw.Draw(im)
 # Render ink coverage before quantizing to the panel's three colors.
 d.fontmode='L'
 def put(x,y,v,size=22,c=black,b=False,anchor='mm'):
  f=font(size,b)
  xy=(round(x),round(y))
  label=str(v)
  left,top,right,bottom=d.textbbox(xy,label,font=f,anchor=anchor)
  mask=Image.new('L',(max(1,right-left+4),max(1,bottom-top+4)))
  ImageDraw.Draw(mask).text((xy[0]-left+2,xy[1]-top+2),label,font=f,anchor=anchor,fill=255)
  # Keep faint parts of diagonals and horizontal strokes on the 1-bit planes.
  threshold=112 if b else 83 if size<=18 else 76
  mask=mask.point(lambda a:255 if a>=threshold else 0,'1')
  im.paste(c,(left-2,top-2,right+2,bottom+2),mask)
 def line(x,y,X,Y,w=2,c=black):
  d.line((x,y,X,Y),fill=c,width=w)
 try: room=read_sensor()
 except Exception:
  traceback.print_exc()
  room='室内传感器暂不可用'
 titles={'history':'历史上的今天','calendar':now.strftime('%Y 年 %m 月'),'nowplaying':'正在播放','sensor':'室内环境趋势'}
 heading=titles.get(page,(city[:10] or '本地')+'天气')
 put(20,32,heading,32,red if page in ('history','nowplaying') else black,False,'lm')
 put(778,32,now.strftime('%m 月 %d 日')+'   星期'+week[now.weekday()]+'   农历'+lunar,22,black,False,'rm')
 line(20,63,780,63,3)
 footer_right=now.strftime('%H:%M 更新')

 if page=='nowplaying':
  np=read_nowplaying()
  if not np:
   put(400,220,'当前暂无音频播放',36,black)
   put(400,275,'通过 AirPlay / DLNA / 蓝牙推流后自动展示曲目',22,red)
  else:
   badge=f"{np.get('source','音频')} · {'播放中' if np.get('state')=='playing' else '已暂停'}"
   d.rounded_rectangle((40,95,280,140),10,red)
   put(160,118,badge,22,white)
   title_lines=wrap_lines(np.get('title') or '未知曲目',40,720,2)
   y0=205 if len(title_lines)==1 else 185
   for idx,tl in enumerate(title_lines):
    put(400,y0+idx*56,tl,40,black)
   artist=np.get('artist') or ''
   album_name=np.get('album') or ''
   sub='  ·  '.join(x for x in (artist,album_name) if x)
   if sub:
    for idx,sl in enumerate(wrap_lines(sub,24,700,2)):
     put(400,320+idx*34,sl,24,red if idx==0 else black)
 elif page=='sensor':
  try:
   pts=json.loads(LOG_PATH.read_text()) if LOG_PATH.exists() else []
   if not isinstance(pts,list): pts=[]
  except (OSError,ValueError):
   pts=[]
  if len(pts)<2:
   put(400,225,'传感器历史数据采集中（每 15 分钟记录一次）',26,black)
   put(400,275,room,22,red)
  else:
   pts=pts[-96:]
   temps=[p['temp'] for p in pts]
   hums=[p['hum'] for p in pts]
   t_min,t_max=min(temps),max(temps)
   h_min,h_max=min(hums),max(hums)
   t_span=max(1.0,t_max-t_min)
   h_span=max(5.0,h_max-h_min)
   put(35,92,f"温度（红线） {t_min:.1f} ~ {t_max:.1f}°C",20,red,False,'lm')
   put(765,92,f"湿度（黑线） {h_min:.0f} ~ {h_max:.0f}%",20,black,False,'rm')
   x0,y0,x1,y1=55,120,755,365
   line(x0,y0,x0,y1,2)
   line(x0,y1,x1,y1,2)
   for g in range(1,4):
    gy=y0+round((y1-y0)*g/4)
    for gx in range(x0+4,x1,12):
     line(gx,gy,min(gx+5,x1),gy,1)
   n=len(pts)
   t_coords=[(x0+round((x1-x0)*i/(n-1)),y1-round((p['temp']-t_min)/t_span*(y1-y0-16))-8) for i,p in enumerate(pts)]
   h_coords=[(x0+round((x1-x0)*i/(n-1)),y1-round((p['hum']-h_min)/h_span*(y1-y0-16))-8) for i,p in enumerate(pts)]
   for i in range(n-1):
    line(*t_coords[i],*t_coords[i+1],3,red)
    line(*h_coords[i],*h_coords[i+1],2,black)
   t_start=dt.datetime.fromtimestamp(pts[0]['t']).strftime('%H:%M')
   t_end=dt.datetime.fromtimestamp(pts[-1]['t']).strftime('%H:%M')
   put(x0,392,t_start,18,black,True,'lm')
   put((x0+x1)//2,392,f'共 {n} 个采样点',18,black)
   put(x1,392,t_end,18,black,True,'rm')
 elif page=='history':
  events=json.loads(Path(__file__).with_name('history.json').read_text())[today.strftime('%m%d')]
  line(133,94,133,394)
  for i,(year,title) in enumerate(events):
   y=94+round(i*300/max(1,len(events)-1))
   put(68,y,year,29,red,True)
   d.ellipse((127,y-6,139,y+6),fill=red)
   size=next((s for s in range(26,19,-1) if font(s,False).getlength(title)<=620),20)
   put(155,y,title,size,black,False,'lm')
  footer_right='历史资料选编' if today.strftime('%m%d')=='0229' else '资料来源：百度百科'
 elif page=='calendar':
  rows=calendar.monthcalendar(now.year,now.month)
  h=310//len(rows)
  for j,w in enumerate(week):
   put(54+78*j,89,w,21,red if j>4 else black)
  for i,row in enumerate(rows):
   for j,day in enumerate(row):
    if not day:continue
    x,y=54+78*j,110+i*h
    s=Solar.fromYmd(now.year,now.month,day)
    m=s.getLunar()
    holiday=HolidayUtil.getHoliday(now.year,now.month,day)
    special=m.getJieQi() or next(iter(m.getFestivals()+s.getFestivals()),'')
    label=special or (m.getMonthInChinese()+'月' if m.getDay()==1 else m.getDayInChinese())
    mark=day==now.day
    if mark:d.rounded_rectangle((x-36,y,x+36,y+h-2),8,red)
    put(x,y+h*.32,day,23,white if mark else red if j>=5 else black,True)
    put(x,y+h*.76,label[:4],17,white if mark else red if special else black)
    if holiday:put(x+25,y+11,'班' if holiday.isWork() else '休',14,white if mark else red)
  line(573,84,573,403)
  put(680,114,'今 日',25)
  put(680,195,now.strftime('%d'),94,red,True)
  put(680,277,moon.getYearInGanZhi()+'年 · '+moon.getYearShengXiao(),24)
  term=moon.getNextJieQi()
  put(680,340,term.getName(),31,red)
  put(680,382,term.getSolar().toYmd()[5:].replace('-',' / '),21,black,True)
 else:
  if not city:raise ValueError('请先设置城市')
  w,from_cache=fetch_weather(lat,lon)
  def desc(n):
   return ('晴','晴间多云','多云','阴')[n] if n<=3 else '雾' if n<50 else '毛毛雨' if n<60 else '雨' if n<66 else '冻雨' if n<70 else '雪' if n<80 else '阵雨' if n<85 else '阵雪' if n<90 else '雷雨'
  c,a=w['current'],w['daily']
  put(132,109,str(round(c['temperature_2m'],1))+'°',52,black,True)
  aqi=w.get('_aqi') or {}
  aqi_str=f" · AQI {round(aqi['us_aqi'])}" if aqi.get('us_aqi') is not None else ''
  put(132,157,desc(c['weather_code'])+aqi_str,22,red)
  line(254,78,254,166)
  put(390,91,f"体感  {c['apparent_temperature']}°C",20)
  put(650,91,f"湿度  {c['relative_humidity_2m']}%",20)
  put(390,124,f"风速  {c['wind_speed_10m']} km/h",20)
  put(650,124,f"今日降水  {a['precipitation_probability_max'][0]}%",20)
  put(390,157,'日出  '+a['sunrise'][0][-5:],20)
  put(650,157,'日落  '+a['sunset'][0][-5:],20)
  line(20,184,780,184)
  hourly=w.get('hourly',{})
  times=hourly.get('time',[])
  upcoming=[(j,t) for j,t in enumerate(times) if t>now.isoformat(timespec='minutes')][:6]
  def field(name,j):
   values=hourly.get(name) or []
   return values[j] if j<len(values) else None
  for y,title in [(206,'逐小时'),(233,'天气'),(260,'气温'),(287,'降水概率'),(331,'六日'),(362,'天气'),(394,'低 / 高')]:
   put(65,y,title,18,red if y in (206,331) else black)
  line(114,197,114,296,1)
  line(114,322,114,409,1)
  line(20,309,780,309)
  if not upcoming:put(445,249,'暂无逐小时预报',20)
  for i in range(6):
   x=170+i*111
   if i<len(upcoming):
    j,t=upcoming[i]
    code=field('weather_code',j)
    temp=field('temperature_2m',j)
    pop=field('precipitation_probability',j)
    put(x,206,t[-5:],19,red if t.endswith('00:00') else black,True)
    put(x,233,desc(code) if code is not None else '—',19)
    put(x,260,f'{temp:.1f}°' if temp is not None else '—',18,black,True)
    put(x,287,f'{pop}%' if pop is not None else '—',17,red if (pop or 0)>=50 else black,True)
   date=dt.date.fromisoformat(a['time'][i])
   put(x,331,'今天' if i==0 else '周'+week[date.weekday()],19,red if i==0 else black)
   put(x,362,desc(a['weather_code'][i]),19)
   put(x,394,f"{round(a['temperature_2m_min'][i])}° / {round(a['temperature_2m_max'][i])}°",17,black,True)
  if from_cache:
   footer_right=f"{w.get('_at','--:--')} 缓存"

 line(20,424,780,424)
 put(20,451,room,22,black,False,'lm')
 put(780,451,footer_right,19,black,False,'rm')
 bw=im.getchannel(0).point(lambda v:255 if v else 0,'1')
 accent=im.getchannel(1).point(lambda v:255 if v else 0,'1')
 accent=ImageChops.logical_or(accent,ImageChops.invert(bw))
 return im,bw.tobytes()+accent.tobytes()

def note(s):
 (cache/'state').write_text(s)

def album():
 import re
 return sorted(p.name for p in cfg.parent.glob('*.bin')
               if re.fullmatch(r'(photo|slide-[0-9]+-[0-9a-f]{64})[.]bin',p.name) and p.stat().st_size==96000)

def rotation(opt,now):
 pages=['weather','calendar','history']
 if opt.get('order'):pages.append('photo')
 slots=[(page,opt.get(page+'Min',opt.get('calendarMin',30))*60) for page in pages]
 cycle=sum(seconds for _,seconds in slots)
 turn,elapsed=divmod(max(0,now-opt.get('revision',now-now%3600)),cycle)
 for page,seconds in slots:
  if elapsed<seconds:
   target=opt['order'][int(turn)%len(opt['order'])] if page=='photo' else None
   return page,seconds-elapsed,target
  elapsed-=seconds

def run():
 current=None
 last=None
 last_np_sig=None
 due=0
 labels={'photo':'全屏照片','weather':'天气','calendar':'日历','history':'历史上的今天','nowplaying':'正在播放','sensor':'室内环境趋势'}
 while True:
  opt={}
  raw=None
  due_at=time.monotonic()+300
  try:
   raw=cfg.read_text() if cfg.exists() else '{}'
   opt=json.loads(raw)
   np=read_nowplaying()
   np_sig=(np.get('source'),np.get('title'),np.get('artist')) if np else None
   auto_np=bool(opt.get('autoNowPlaying'))
   mode=opt.get('mode','calendar')
   config_changed=raw!=last
   np_changed=(mode=='nowplaying' or auto_np) and np_sig!=last_np_sig
   timed_due=time.monotonic()>=due

   if timed_due and not config_changed and not np_changed and in_quiet_hours(opt):
    note('夜间静默时段，暂停自动刷新')
    due=time.monotonic()+300
    time.sleep(3)
    continue

   if config_changed or np_changed or timed_due:
    page='nowplaying' if (auto_np and np_sig) else mode
    today_rendered=dt.date.today()
    target=None
    if page=='alternate':
     items=album()
     if sorted(opt.get('order',[]))!=items:opt['order']=items
     page,remaining,target=rotation(opt,time.time())
     due_at=time.monotonic()+remaining
    elif page=='photo':
     target=slide(opt,current if last==raw else None)
    im,frame=photo_page(page,target) if page=="photo" else render(page,opt.get('city',''),opt.get('lat'),opt.get('lon'))
    assert len(frame)==96000
    im.save(cache/'next.png')
    note('正在刷新，约需 30 秒')
    for attempt in range(2):
     try:
      subprocess.run(['/usr/local/bin/epd-test','--frame'],input=frame,check=True,timeout=150)
      break
     except subprocess.CalledProcessError as err:
      if err.returncode!=3 or attempt:raise
      note('屏幕上电无响应，3 秒后重试')
      time.sleep(3)
    (cache/'next.png').replace(cache/'screen.png')
    if target:
     current=target
     (cache/'current').write_text(current)
    note(labels.get(page,page)+dt.datetime.now().strftime(' · %H:%M 已刷新'))
    last=raw
    last_np_sig=np_sig
    due=time.monotonic()+1800
    if mode=='history' and page=='history':
     midnight=dt.datetime.combine(today_rendered+dt.timedelta(days=1),dt.time())
     due=time.monotonic()+max(60,midnight.timestamp()-time.time())
    elif page=='photo':
     due=time.monotonic()+60*opt['period'] if opt.get('period') and len(opt.get('order',[]))>1 else float('inf')
    elif mode=='alternate' and not (auto_np and np_sig):
     due=max(time.monotonic()+60,due_at)
    elif page=='nowplaying':
     due=time.monotonic()+1800
    elif dt.datetime.now().hour==23:
     due=time.monotonic()+max(120,1800-time.time()%1800)
  except Exception as e:
   traceback.print_exc()
   last=raw
   due=time.monotonic()+1800
   if raw and opt.get('mode')=='alternate':due=max(time.monotonic()+60,due_at)
   note('上电未响应，检查 RST、DC 和 BUSY' if getattr(e,'returncode',0)==3 else '刷新未完成，请检查接线' if isinstance(e,subprocess.SubprocessError) else '获取天气或生成页面失败，稍后重试')
  time.sleep(3)

if __name__=='__main__':run()
