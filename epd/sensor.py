import os, fcntl, time, struct, json
from pathlib import Path

LOG_PATH = Path('/var/lib/firefly-panel/sensor-log.json')
LOG_INTERVAL = 900  # 15 minutes
LOG_MAX = 96        # 24 hours

def read_sensor_data():
 with open('/dev/i2c-4','r+b',buffering=0) as f:
  fcntl.ioctl(f,0x703,0x76)
  def read(r,n=1):
   f.write(bytes([r]))
   return f.read(n)
  if read(208)[0]!=96: raise ValueError('BME280')
  t1,t2,t3,p1,p2,p3,p4,p5,p6,p7,p8,p9=struct.unpack('<HhhHhhhhhhhh',read(0x88,24))
  h1=read(0xa1)[0]
  h2,h3,x,y,z,h6=struct.unpack('<hBbBbb',read(0xe1,7))
  h4=x*16+(y&15)
  h5=z*16+(y>>4)
  f.write(bytes([242,1]))
  f.write(bytes([244,37]))
  time.sleep(.06)
  d=read(247,8)
  P=int.from_bytes(d[:3],'big')>>4
  T=int.from_bytes(d[3:6],'big')>>4
  H=int.from_bytes(d[6:],'big')
  fine=(T/16384-t1/1024)*t2+(T/131072-t1/8192)**2*t3
  v=fine/2-64000
  w=(v*v*p6/32768+v*p5*2)/4+p4*65536
  v=(1+(p3*v*v/524288+p2*v)/524288/32768)*p1
  p=(1048576-P-w/4096)*6250/v
  p+=(p9*p*p/2147483648+p*p8/32768+p7)/16
  h=fine-76800
  h=(H-(h4*64+h5*h/16384))*(h2/65536*(1+h6*h/67108864*(1+h3*h/67108864)))
  temp=fine/5120
  hum=max(0.0,min(100.0,h*(1-h1*h/524288)))
  press=p/100
  return dict(temp=round(temp,1),hum=round(hum,1),press=round(press,1))

def record_sensor(sample):
 try:
  items=json.loads(LOG_PATH.read_text()) if LOG_PATH.exists() else []
  if not isinstance(items,list): items=[]
  now=int(time.time())
  if items and now-items[-1].get('t',0)<LOG_INTERVAL:
   return
  items.append(dict(t=now,temp=sample['temp'],hum=sample['hum'],press=sample['press']))
  items=items[-LOG_MAX:]
  tmp=LOG_PATH.with_name('sensor-log.next')
  tmp.write_text(json.dumps(items))
  tmp.chmod(0o640)
  tmp.replace(LOG_PATH)
 except OSError:
  pass

def read_sensor():
 s=read_sensor_data()
 record_sensor(s)
 return f"室内   {s['temp']:.1f}°C     湿度   {s['hum']:.0f}%     气压   {s['press']:.0f} hPa"
