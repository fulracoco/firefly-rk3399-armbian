const el=id=>document.getElementById(id)
let pin=sessionStorage.getItem('ff')||'',data,waiting=false
const names={rockchiprt5640c:'ALC5640 · 3.5 mm',HDMI:'HDMI',SPDIF:'S/PDIF',x20:'xDuoo · USB DAC'}
const options=el('options'),prefs=el('prefs')
let timer,cap,step,delay,rate
try{
 const saved=JSON.parse(localStorage.getItem('ff-prefs')||'{}')
 for(const input of options.elements){
  if(!input.name||!(input.name in saved))continue
  input.value=saved[input.name]
  if(!input.value||!input.validity.valid)options.reset()
 }
}catch{}
function applyOptions(){
 const values=Object.fromEntries(new FormData(options))
 cap=parseInt(values.cap)
 step=parseInt(values.step)
 delay=Number(values.delay)
 rate=Number(values.rate)
 document.documentElement.style.setProperty('--lyrics',parseInt(values.size)+'px')
 clearInterval(timer)
 timer=setInterval(poll,rate)
 for(const deck of Object.values(decks)){
  deck.configure()
  if(deck.track)tick(deck)
 }
 return values
}
el('prefsOpen').onclick=()=>{
 const snapshot=Object.fromEntries(new FormData(options))
 prefs.onclose=()=>{if(prefs.returnValue!=='saved')for(const [k,v] of Object.entries(snapshot))options.elements.namedItem(k).value=v}
 prefs.returnValue=''
 prefs.showModal()
}
el('dismiss').onclick=()=>prefs.close()
options.onsubmit=e=>{
 e.preventDefault()
 localStorage.setItem('ff-prefs',JSON.stringify(applyOptions()))
 prefs.close('saved')
 message('已保存偏好设置')
}
const views={}
const icon=id=>'<svg aria-hidden="true"><use href="/marks.svg#'+id+'"/></svg>'
for(const [key,title,symbol] of [['airplay','AirPlay','airplay'],['dlna','DLNA','cast'],['bluetooth','蓝牙','bluetooth']]){
 const row=document.createElement('article')
 row.innerHTML='<div class="name">'+icon(symbol)+'<div><b>'+title+'</b><span></span></div></div><select aria-label="'+title+' 输出"></select><button class="solid" disabled>'+icon('check')+'应用</button>'
 el('routes').append(row)
 const select=row.querySelector('select'),btn=row.querySelector('button')
 const params=document.createElement('div')
 params.className='params'
 params.innerHTML='<label>目标采样率<select aria-label="'+title+' 目标采样率"></select></label><label>目标位深<select aria-label="'+title+' 目标位深"></select></label>'
 row.append(params)
 const [rate,fmt]=params.querySelectorAll('select')
 for(const hz of [0,44100,48000,88200,96000,176400,192000])rate.add(new Option(hz?hz/1000+' kHz':'自动',hz))
 for(const [id,text] of Object.entries({AUTO:'自动',S16_LE:'16 位',S24_LE:'24 位',S24_3LE:'24 位紧凑',S32_LE:'32 位'}))fmt.add(new Option(text,id))
 const view=views[key]={select,btn,rate,fmt,status:row.querySelector('span')}
 select.onchange=()=>{rate.value='0';fmt.value='AUTO';view.dirty=true;render()}
 fmt.onchange=rate.onchange=()=>{view.dirty=true;render()}
 btn.onclick=()=>load({source:key,key:select.value,rate:Number(rate.value),fmt:fmt.value})
}
function label(id){
 const [name,port]=id.split(',')
 return (names[name]||name)+(port!=='0'?' · '+port:'')
}
function message(text,bad=false){
 clearTimeout(message.timer)
 if(text&&!bad)message.timer=setTimeout(()=>message(''),3500)
 el('notice').textContent=text
 el('notice').className=bad?'warn':''
}
const bt=document.createElement('div')
bt.className='line pairing'
bt.innerHTML='<div>Firefly Audio <span></span></div><button></button>'
views.bluetooth.select.parentElement.append(bt)
const btList=document.createElement('div')
btList.className='bt-list'
btList.hidden=true
views.bluetooth.select.parentElement.append(btList)
const pair=bt.querySelector('button')
let changing=false
pair.onclick=async()=>{
 changing=pair.disabled=true
 try{
  const r=await fetch('/pairing',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({enable:!data.pairing}),signal:AbortSignal.timeout(8000)})
  if(!r.ok)throw Error()
  data.pairing=(await r.json()).pairing
  message('')
 }catch{message('蓝牙配对设置失败，请刷新重试',true)}
 finally{changing=false;render()}
}
async function btAction(path,action){
 try{
  const r=await fetch('/bt/device',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({path,action}),signal:AbortSignal.timeout(8000)})
  if(!r.ok)throw Error()
  data.btDevices=(await r.json()).btDevices||[]
  render()
  message(action==='remove'?'已移除配对设备':'已断开蓝牙连接')
 }catch{message('蓝牙设备操作失败',true)}
}
function renderBtDevices(list){
 btList.replaceChildren()
 btList.hidden=!list?.length
 if(!list?.length)return
 for(const d of list){
  const item=document.createElement('div')
  item.className='bt-item'
  const info=document.createElement('div')
  info.textContent=d.name
  const tag=document.createElement('small')
  tag.textContent=d.connected?'已连接':'已配对'
  if(d.connected)tag.style.color='#106950'
  info.append(tag)
  const ops=document.createElement('div')
  ops.className='bt-ops'
  if(d.connected){
   const disc=document.createElement('button')
   disc.type='button'
   disc.textContent='断开'
   disc.onclick=()=>btAction(d.path,'disconnect')
   ops.append(disc)
  }
  const rem=document.createElement('button')
  rem.type='button'
  rem.textContent='移除'
  rem.onclick=()=>{if(confirm('确定移除已配对设备 '+d.name+'？'))btAction(d.path,'remove')}
  ops.append(rem)
  item.append(info,ops)
  btList.append(item)
 }
}
const screenBox=document.createElement('form')
screenBox.className='deck'
screenBox.innerHTML='<div class="line"><strong>墨水屏</strong><span id="epState"></span></div><div class="params"><label>显示页面<select id="pageMode"><option value="calendar">日历</option><option value="history">历史上的今天</option><option value="photo">全屏照片</option><option value="weather">天气</option><option value="nowplaying">正在播放</option><option value="sensor">室内环境曲线</option><option value="alternate">天气 → 日历 → 历史上的今天 → 照片</option></select></label><label>显示地名<input id="epCity" placeholder="输入所在城市" maxlength="30"></label></div><div class="line"><small id="epPlace"></small><button class="solid">保存并刷新</button></div>'
const quietBox=document.createElement('div')
quietBox.innerHTML='<div class="params"><label>夜间静默开始（可选）<input id="quietStart" type="time"></label><label>夜间静默结束（可选）<input id="quietEnd" type="time"></label></div><label class="check-row"><input id="autoNP" type="checkbox"> 播放音乐时自动切屏显示「正在播放」</label>'
screenBox.querySelector('.line:last-child').before(quietBox)
const geo=document.createElement('label')
geo.textContent='固定位置（可选，WGS84 经度, 纬度）'
const coords=document.createElement('input')
coords.placeholder='例如 120.1551, 30.2741'
coords.maxLength=50
coords.autocomplete='off'
geo.append(coords)
geo.style.fontSize='14px'
screenBox.querySelector('.params').after(geo)
const durations=document.createElement('div')
durations.className='params'
durations.innerHTML='<label>天气（分钟）<input id="weatherMin" type="number" min="5" max="1440" step="1" value="30" required></label><label>日历（分钟）<input id="calendarMin" type="number" min="5" max="1440" step="1" value="30" required></label><label>历史上的今天（分钟）<input id="historyMin" type="number" min="5" max="1440" step="1" value="30" required></label><label>照片（分钟）<input id="photoMin" type="number" min="5" max="1440" step="1" value="30" required></label>'
geo.before(durations)
function showDurations(){
 durations.hidden=el('pageMode').value!=='alternate'
 for(const input of durations.querySelectorAll('input'))input.disabled=durations.hidden||uploading
}
el('hint').after(screenBox)
const photoUi=document.createElement('div')
photoUi.innerHTML='<div class="params"><label>选择照片<input id="epFile" multiple type="file" accept="image/jpeg,image/png,image/webp"></label><label>构图<select id="epFit"><option value="cover">铺满裁切</option><option value="contain">完整显示</option></select></label></div><div class="params"><label>旋转<select id="epTurn"><option value="0">原方向</option><option value="90">顺时针 90°</option><option value="180">旋转 180°</option><option value="270">逆时针 90°</option></select></label><label>模糊<select id="epBlur"><option value="none">关闭</option><option value="soft">柔和模糊</option><option value="horizontal">横向动感</option><option value="vertical">纵向动感</option><option value="background">背景虚化</option></select></label></div><div class="params"><label>强度<select id="epStrength" disabled><option value="2">轻微</option><option value="5" selected>适中</option><option value="10">强烈</option></select></label><label>抖动方式<select id="epInk"><option value="fs">Floyd–Steinberg</option><option value="atkinson">Atkinson</option><option value="ordered">Bayer 网点</option><option value="plain">无抖动</option></select></label></div><div class="params"><label>红色显示<select id="epRed"><option value="strict">仅鲜红</option><option value="off">纯黑白</option><option value="wide">宽松</option></select></label></div><div id="epCrop" hidden><div class="params"><label>缩放 <output>100%</output><input id="epZoom" type="range" min="100" max="500" value="100"></label><button type="button" id="epReset">重置取景</button></div><div class="params"><label>阈值 <output>128</output><input type="range" id="epCut" min="32" max="224" value="128"></label><label>对比度 <output>100%</output><input type="range" id="epContrast" min="25" max="250" value="100"></label></div><small>拖动预览图取景。铺满时向没有余量的方向拖动会自动放大。</small></div><canvas hidden></canvas><small>选择 JPG、PNG 或 WebP 图片，可多选，首张按预览裁切，其余共用参数并居中。相册最多 200 张。</small>'
geo.after(photoUi)
const album=document.createElement('div')
album.innerHTML='<div class="params"><label>随机轮播<select id="epPeriod"><option value="0">关闭</option>'+[5,10,15,30,60,120].map(n=>'<option value="'+n+'">每 '+n+' 分钟</option>').join('')+'</select></label><span id="epCount"></span></div><div class="line"><button type="button" data-move="prev">上一张</button><button type="button" data-move="shuffle">随机一张</button><button type="button" data-move="next">下一张</button></div>'
photoUi.prepend(album)
const albumMgr=document.createElement('details')
albumMgr.id='albumManage'
albumMgr.innerHTML='<summary>管理已上传照片（查看 / 删除）</summary><div class="album-grid" id="albumGrid"></div>'
photoUi.append(albumMgr)
function decodeBinToCanvas(raw,cvs){
 cvs.width=200;cvs.height=120
 const c=cvs.getContext('2d'),img=c.createImageData(200,120),d=img.data
 for(let y=0;y<120;y++){
  const sy=y*4
  for(let x=0;x<200;x++){
   const sx=x*4,bit=sy*800+sx,idx=bit>>3,mask=128>>(bit&7)
   const bw=raw[idx]&mask,red=raw[48000+idx]&mask
   const k=(y*200+x)*4
   if(!bw){d[k]=d[k+1]=d[k+2]=0}
   else if(!red){d[k]=210;d[k+1]=d[k+2]=0}
   else{d[k]=d[k+1]=d[k+2]=255}
   d[k+3]=255
  }
 }
 c.putImageData(img,0,0)
}
async function loadAlbumGrid(){
 if(!albumMgr.open||!pin)return
 const grid=el('albumGrid')
 grid.textContent='加载相册中…'
 try{
  const r=await fetch('/photos',{headers:{'X-Panel-Key':pin},signal:AbortSignal.timeout(8000)})
  if(!r.ok)throw Error()
  const {items,current}=await r.json()
  grid.replaceChildren()
  if(!items.length){grid.textContent='暂无已上传照片';return}
  for(const name of items){
   const card=document.createElement('div')
   card.className='album-card'+(name===current?' active':'')
   const cvs=document.createElement('canvas')
   const ops=document.createElement('div')
   ops.className='card-ops'
   const showBtn=document.createElement('button')
   showBtn.type='button';showBtn.textContent='显示'
   showBtn.onclick=async()=>{
    try{
     data.display=await photoRequest({action:'play',start:name,period:Number(el('epPeriod').value)})
     pending=Date.now()+6000;render();message('已切换照片，刷新约需 30 秒')
    }catch(e){message(e.message,true)}
   }
   const delBtn=document.createElement('button')
   delBtn.type='button';delBtn.className='danger';delBtn.textContent='删除'
   delBtn.onclick=async()=>{
    if(!confirm('确定删除这张照片？'))return
    try{
     const dr=await fetch('/photo/delete',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({name}),signal:AbortSignal.timeout(8000)})
     if(!dr.ok)throw Error()
     const res=await dr.json()
     data.display=res.display
     card.remove()
     render()
     message('已删除照片')
    }catch{message('删除失败',true)}
   }
   ops.append(showBtn,delBtn)
   card.append(cvs,ops)
   grid.append(card)
   fetch('/photo/'+encodeURIComponent(name),{headers:{'X-Panel-Key':pin},signal:AbortSignal.timeout(8000)})
    .then(res=>res.ok?res.arrayBuffer():null)
    .then(buf=>{if(buf&&buf.byteLength===96000)decodeBinToCanvas(new Uint8Array(buf),cvs)})
    .catch(()=>{})
  }
 }catch{grid.textContent='无法加载相册列表'}
}
albumMgr.ontoggle=loadAlbumGrid
let uploading=false
async function photoRequest(body){
 const r=await fetch('/display',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({mode:'photo',...body}),signal:AbortSignal.timeout(20000)})
 if(!r.ok)throw Error(r.status===409?'相册已满':r.status===422?'请先上传照片':'照片保存失败')
 return r.json()
}
async function playPhotos(action){
 if(uploading)return
 const files=action==='play'?[...el('epFile').files]:[]
 const original=bitmap,xy=[panX,panY],session=pin
 let done=0,start
 uploading=true
 screenBox.querySelectorAll('input,select,button').forEach(x=>x.disabled=true)
 try{
  for(const file of files){
   if(file.size>24*1024*1024)throw Error('单张照片不能超过 24 MB')
   if(done){
    bitmap=await createImageBitmap(file)
    panX=panY=0
    prepare()
    bitmap.close()
   }
   if(pin!==session)return
   el('epCount').textContent='上传中 '+(done+1)+' / '+files.length
   const r=await photoRequest({append:true,frame:encoded})
   if(!start)start=r.name
   done++
  }
  if(pin!==session)return
  data.display=await photoRequest({action,start,period:Number(el('epPeriod').value)})
  pending=Date.now()+6000
  message((done?'已处理 '+done+' 张，':'')+'屏幕刷新约需 30 秒')
 }catch(e){message('已处理 '+done+' 张，'+e.message,true)}
 finally{
  uploading=false
  screenBox.querySelectorAll('input,select,button').forEach(x=>x.disabled=false)
  if(pin===session){bitmap=original;[panX,panY]=xy;prepare();render()}
 }
}
for(const btn of album.querySelectorAll('button'))btn.onclick=()=>playPhotos(btn.dataset.move)
const canvas=photoUi.querySelector('canvas'),ctx=canvas.getContext('2d',{willReadFrequently:true})
const isPhoto=()=>el('pageMode').value==='photo'
let bitmap=null,encoded='',generation=0
let panX=0,panY=0,drag=null
function cropRoom(){
 const rotated=Number(el('epTurn').value)%180
 const w=rotated?bitmap.height:bitmap.width,h=rotated?bitmap.width:bitmap.height
 const scale=Math.max(800/w,480/h)*Number(el('epZoom').value)/100
 return [w*scale-800,h*scale-480]
}
const clamp=(v,max)=>Math.min(max,Math.max(-max,v))
function resetCrop(){
 panX=panY=0
 el('epZoom').value=100
 prepare()
}
el('epReset').onclick=resetCrop
for(const key of ['epZoom','epContrast','epCut'])el(key).oninput=prepare
canvas.style.touchAction='none'
canvas.style.cursor='grab'
canvas.onpointerdown=e=>{
 if(uploading||!e.isPrimary||e.button!==0)return
 canvas.setPointerCapture(e.pointerId)
 drag={id:e.pointerId,x:e.clientX,y:e.clientY,auto:true}
}
canvas.onpointermove=e=>{
 if(drag?.id!==e.pointerId)return
 const dx=e.clientX-drag.x,dy=e.clientY-drag.y
 if(drag.auto&&el('epFit').value==='cover'&&el('epBlur').value!=='background'){
  if(Math.max(Math.abs(dx),Math.abs(dy))<3)return
  const [rx,ry]=cropRoom()
  if((rx<1&&Math.abs(dx)>=Math.abs(dy))||(ry<1&&Math.abs(dy)>=Math.abs(dx))){
   el('epZoom').value=125
   panX*=1.25
   panY*=1.25
  }
  drag.auto=false
 }
 panX+=dx*800/canvas.clientWidth
 panY+=dy*480/canvas.clientHeight
 drag.x=e.clientX
 drag.y=e.clientY
 prepare()
}
canvas.onlostpointercapture=()=>{drag=null}
canvas.tabIndex=0
canvas.setAttribute('aria-label','拖动或使用方向键取景')
canvas.onkeydown=e=>{
 if(!bitmap||uploading||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return
 e.preventDefault()
 const dx=Number(e.key==='ArrowRight')-Number(e.key==='ArrowLeft')
 const dy=Number(e.key==='ArrowDown')-Number(e.key==='ArrowUp')
 const [rx,ry]=cropRoom()
 if(el('epFit').value==='cover'&&el('epBlur').value!=='background'&&((dx&&rx<1)||(dy&&ry<1)))el('epZoom').value=125
 panX+=dx*8
 panY+=dy*8
 prepare()
}
function prepare(){
 const mode=el('pageMode').value
 const weather=['weather','alternate'].includes(mode)
 showDurations()
 photoUi.hidden=!isPhoto()
 geo.hidden=el('epCity').parentElement.hidden=!weather
 el('epPlace').hidden=!weather
 const blur=el('epBlur').value
 el('epStrength').disabled=blur==='none'
 el('epFit').disabled=blur==='background'
 encoded=''
 el('epCrop').hidden=canvas.hidden=!bitmap||!isPhoto()
 if(canvas.hidden)return
 for(const key of ['epZoom','epContrast','epCut']){
  const input=el(key)
  input.previousElementSibling.value=input.value+(key==='epCut'?'':'%')
 }
 const zoom=Number(el('epZoom').value)/100,threshold=Number(el('epCut').value),contrast=Number(el('epContrast').value)/100
 const w=canvas.width=800,h=canvas.height=480
 const turn=Number(el('epTurn').value),strength=Number(el('epStrength').value)
 const bw=turn%180?bitmap.height:bitmap.width,bh=turn%180?bitmap.width:bitmap.height
 function drawPhoto(cover,back=false){
  const scale=(cover?Math.max:Math.min)(w/bw,h/bh)*(back?1:zoom)
  if(!back){
   panX=clamp(panX,Math.abs(bw*scale-w)/2)
   panY=clamp(panY,Math.abs(bh*scale-h)/2)
  }
  const W=bitmap.width*scale,H=bitmap.height*scale
  ctx.save()
  ctx.translate(w/2+(back?0:panX),h/2+(back?0:panY))
  ctx.rotate(turn*Math.PI/180)
  ctx.drawImage(bitmap,-W/2,-H/2,W,H)
  ctx.restore()
 }
 function smooth(radius,vertical){
  const image=ctx.getImageData(0,0,w,h),dest=image.data,source=dest.slice()
  const n=vertical?h:w,m=vertical?w:h,stride=vertical?w*4:4
  for(let row=0;row<m;row++){
   for(let c=0;c<3;c++){
    const base=row*(vertical?4:w*4)+c
    let total=0
    for(let j=-radius;j<=radius;j++)total+=source[base+Math.max(0,j)*stride]
    for(let col=0;col<n;col++){
     dest[base+col*stride]=total/(radius*2+1)
     total+=source[base+Math.min(n-1,col+radius+1)*stride]-source[base+Math.max(0,col-radius)*stride]
    }
   }
  }
  ctx.putImageData(image,0,0)
 }
 ctx.fillStyle='#fff'
 ctx.fillRect(0,0,w,h)
 drawPhoto(blur==='background'||el('epFit').value==='cover',blur==='background')
 if(blur==='soft'||blur==='background'){
  const radius=blur==='background'?strength*3:strength
  for(let j=0;j<2;j++){smooth(radius,false);smooth(radius,true)}
  if(blur==='background')drawPhoto(false)
 }else if(blur!=='none')smooth(strength*3,blur==='vertical')
 const inkMode=el('epInk').value,redMode=el('epRed').value
 const bayer=[0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5]
 const frame=ctx.getImageData(0,0,w,h),p=frame.data
 const ink=new Uint8Array(w*h/4).fill(255),errors=new Float32Array(w*h+2*w)
 for(let i=0;i<w*h;i++){
  const k=i*4,r=p[k],g=p[k+1],b=p[k+2],x=i%w
  // Reject orange/brown hues and weakly saturated highlights.
  const chroma=r-Math.min(g,b)
  const red=redMode==='wide'?r>100&&r>g*1.48&&r>b*1.35:
   redMode==='strict'&&r>=125&&chroma>=r*.55&&Math.abs(g-b)<=chroma*.23
  const light=Math.min(255,Math.max(0,128+contrast*(.299*r+.587*g+.114*b-128)))+errors[i]
  const cutoff=inkMode==='ordered'?Math.max(1,Math.min(255,threshold-120+16*bayer[(Math.floor(i/w)%4)*4+x%4])):threshold
  const dark=!red&&light<cutoff
  if(red||dark)ink[(i>>3)+(red?w*h/8:0)]&=~(128>>(i%8))
  if(!red&&inkMode==='fs'){
   const e=(light-(dark?0:255))/16
   if(x<w-1){errors[i+1]+=7*e;errors[i+w+1]+=e}
   if(x)errors[i+w-1]+=3*e
   errors[i+w]+=5*e
  }
  if(!red&&inkMode==='atkinson'){
   const e=(light-(dark?0:255))/8
   if(x<w-1){errors[i+1]+=e;errors[i+w+1]+=e}
   if(x<w-2)errors[i+2]+=e
   if(x)errors[i+w-1]+=e
   errors[i+w]+=e
   errors[i+2*w]+=e
  }
  p[k]=dark?0:red?220:255
  p[k+1]=p[k+2]=dark||red?0:255
 }
 ctx.putImageData(frame,0,0)
 let bytes=''
 for(let j=0;j<ink.length;j+=4096)bytes+=String.fromCharCode(...ink.subarray(j,j+4096))
 encoded=btoa(bytes)
 canvas.hidden=false
}
for(const key of ['pageMode','epFit','epTurn','epBlur','epStrength','epInk','epRed'])el(key).onchange=prepare
el('epTurn').onchange=el('epFit').onchange=resetCrop
el('epFile').onchange=async e=>{
 const file=e.target.files[0],id=++generation
 bitmap?.close()
 bitmap=null
 prepare()
 if(!file)return
 try{
  if(file.size>24*1024*1024)throw Error()
  const image=await createImageBitmap(file)
  if(id!==generation){image.close();return}
  bitmap=image
  resetCrop()
 }catch{message('请选择小于 24 MB 的 JPG、PNG 或 WebP 图片',true)}
}
prepare()
function clearPhoto(){
 generation++
 bitmap?.close()
 bitmap=null
 el('epFile').value=''
 prepare()
}
let initialized=false
screenBox.onsubmit=async e=>{
 e.preventDefault()
 const btn=screenBox.querySelector('.solid')
 if(posting||uploading||btn.disabled)return
 const city=el('epCity').value.trim(),mode=el('pageMode').value
 if(isPhoto()&&el('epFile').files.length&&!encoded)return message('请等待图片预览或重新选图',true)
 if(isPhoto())return playPhotos("play")
 if(['weather','alternate'].includes(mode)&&!city&&!coords.value.trim())return message('请先输入天气城市',true)
 posting=btn.disabled=true
 try{
  const response=await fetch('/display',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify(isPhoto()?{mode,frame:encoded,quietStart:el('quietStart').value,quietEnd:el('quietEnd').value,autoNowPlaying:el('autoNP').checked}:{mode,city,lonlat:coords.value.trim(),weatherMin:Number(el('weatherMin').value)||30,calendarMin:Number(el('calendarMin').value)||30,historyMin:Number(el('historyMin').value)||30,photoMin:Number(el('photoMin').value)||30,quietStart:el('quietStart').value,quietEnd:el('quietEnd').value,autoNowPlaying:el('autoNP').checked})})
  if(isPhoto()&&!response.ok)return message('请先选择有效图片再保存',true)
  if(response.status===400)return message('请检查经度和纬度，按经度、纬度顺序填写',true)
  if(!response.ok)throw Error()
  data.display=await response.json()
  pending=Date.now()+6000
  message('已保存，刷新约需 30 秒')
 }catch{message('保存失败，请检查城市名称和网络',true)}
 finally{posting=false;render()}
}
screenBox.id='epSettings'
el('epState').setAttribute('role','status')
const photoOptions=document.createElement('details')
photoOptions.innerHTML='<summary>旋转、虚化与抖动设置</summary>'
const rows=[...photoUi.children].filter(x=>x.classList.contains('params'))
rows[0].after(photoOptions)
for(const row of rows.slice(1))photoOptions.append(row)
const health=document.createElement('section')
health.className='deck health'
health.innerHTML='<div class="line"><strong>系统状态</strong><small></small></div><div class="metrics"></div>'
screenBox.after(health)
const nav=document.createElement('nav')
nav.innerHTML='<button type="button">'+icon('audio-lines')+'音频</button><button type="button">'+icon('sliders-horizontal')+'墨水屏</button>'
el('panel').prepend(nav)
const audioPage=document.createElement('div')
nav.after(audioPage)
for(const node of [el('now').parentElement,el('tracks'),el('refresh').parentElement,el('routes'),el('hint')])audioPage.append(node)
const displayPage=document.createElement('div')
displayPage.className='displayPage'
screenBox.before(displayPage)
const lastScreen=document.createElement('section')
lastScreen.className='deck lastScreen'
lastScreen.innerHTML='<div class="line"><strong>最近成功刷新</strong><button type="button" title="放大预览">放大</button></div><canvas width="800" height="480" hidden></canvas><p>暂无预览</p>'
displayPage.append(screenBox,lastScreen)
const shot=lastScreen.querySelector('canvas'),zoomShot=lastScreen.querySelector('button')
zoomShot.onclick=()=>{
 const big=displayPage.classList.toggle('large')
 zoomShot.textContent=big?'缩小':'放大'
 if(big)lastScreen.scrollIntoView({block:'nearest'})
}
let version='',fetching=false,posting=false,pending=0
async function previewScreen(){
 const rev=data?.display?.preview
 if(displayPage.hidden||fetching||!pin||!rev||rev===version)return
 fetching=true
 const session=pin
 try{
  const response=await fetch('/screen.png',{headers:{'X-Panel-Key':pin},signal:AbortSignal.timeout(6000)})
  if(!response.ok)throw Error()
  const img=await createImageBitmap(await response.blob())
  if(session===pin){
   shot.getContext('2d').drawImage(img,0,0)
   shot.hidden=lastScreen.querySelector('p').hidden=false
   lastScreen.querySelector('p').hidden=true
   version=rev
  }
  img.close()
 }catch{lastScreen.querySelector('p').textContent='暂时无法读取画面'}
 finally{fetching=false}
}
function switchTab(screen){
 audioPage.hidden=screen
 displayPage.hidden=!screen
 for(const [i,b] of [...nav.children].entries())b.setAttribute('aria-pressed',String(i===Number(screen)))
 sessionStorage.setItem('ff-tab',screen?'screen':'audio')
 if(screen)previewScreen()
 else if(data)poll()
}
nav.firstChild.onclick=()=>switchTab(false)
nav.lastChild.onclick=()=>switchTab(true)
switchTab(sessionStorage.getItem('ff-tab')==='screen')
const metrics=['CPU 温度','CPU 使用率','内存占用','eMMC 根分区'].map(title=>{
 const cell=document.createElement('div')
 cell.innerHTML='<div>'+title+'</div><b></b><small></small><progress max="100" hidden></progress>'
 health.lastChild.append(cell)
 return (value,detail,percent)=>{
  cell.querySelector('b').textContent=value
  cell.querySelector('small').textContent=detail
  const meter=cell.querySelector('progress')
  meter.hidden=!Number.isFinite(percent)
  if(!meter.hidden)meter.value=percent
 }
})
const ledRow=document.createElement('div')
ledRow.className='line pairing'
ledRow.innerHTML='<strong>板载 LED</strong><button type="button" role="switch" aria-label="板载 LED" disabled>读取中</button>'
health.append(ledRow)
const sensorChart=document.createElement('div')
sensorChart.className='sensor-chart'
sensorChart.hidden=true
sensorChart.innerHTML='<div class="sensor-legend"><span>24 小时室内环境趋势（BME280）</span><span id="sensorSummary"></span></div><svg viewBox="0 0 600 110" preserveAspectRatio="none"></svg>'
health.append(sensorChart)
async function loadSensorHistory(){
 if(!pin||el('panel').hidden)return
 try{
  const r=await fetch('/sensor-history',{headers:{'X-Panel-Key':pin},signal:AbortSignal.timeout(6000)})
  if(!r.ok)return
  const {items}=await r.json()
  if(!items||items.length<2){sensorChart.hidden=true;return}
  sensorChart.hidden=false
  const temps=items.map(x=>x.temp),hums=items.map(x=>x.hum)
  const tMin=Math.min(...temps),tMax=Math.max(...temps),tSpan=Math.max(1,tMax-tMin)
  const hMin=Math.min(...hums),hMax=Math.max(...hums),hSpan=Math.max(5,hMax-hMin)
  const pts=(arr,lo,span)=>arr.map((v,i)=>`${(i*600/(arr.length-1)).toFixed(1)},${(100-((v-lo)/span)*86).toFixed(1)}`).join(' ')
  const last=items[items.length-1]
  el('sensorSummary').textContent=`温度 ${tMin.toFixed(1)}~${tMax.toFixed(1)}°C（当前 ${last.temp.toFixed(1)}°C） · 湿度 ${Math.round(hMin)}~${Math.round(hMax)}%（当前 ${Math.round(last.hum)}%）`
  sensorChart.querySelector('svg').innerHTML=`<polyline fill="none" stroke="#c8432b" stroke-width="2.2" points="${pts(temps,tMin,tSpan)}"/><polyline fill="none" stroke="#2c6eb5" stroke-width="2" stroke-dasharray="4 3" points="${pts(hums,hMin,hSpan)}"/>`
 }catch{}
}
const ledButton=ledRow.querySelector('button')
let ledBusy=false
function showLed(value){
 ledButton.disabled=ledBusy||value==null
 ledButton.setAttribute('aria-checked',String(value===true))
 ledButton.textContent=ledBusy?'切换中…':value==null?'不可用':value?'已开启':'已关闭'
}
ledButton.onclick=async()=>{
 if(ledBusy||data.led==null)return
 const enable=!data.led
 ledBusy=true
 showLed(data.led)
 try{
  const r=await fetch('/led',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({enable}),signal:AbortSignal.timeout(8000)})
  if(!r.ok||(await r.json()).led!==enable)throw Error()
  data.led=enable
 }catch{message('LED 切换失败，请刷新查看状态',true)}
 finally{ledBusy=false;showLed(data?.led)}
}
function showHealth(s){
 const m=s.minutes
 health.querySelector('small').textContent=m==null?'等待更新':'已运行 '+(m>=1440?Math.floor(m/1440)+' 天 ':'')+Math.floor(m%1440/60)+' 时 '+m%60+' 分'
 const temp=k=>s[k]==null?'—':s[k].toFixed(1)+' °C'
 metrics[0](temp('cpu-thermal'),'GPU '+temp('gpu-thermal'))
 metrics[1](s.cpu==null?'采样中':s.cpu+'%','1 分钟负载 '+(s.load??'—'),s.cpu)
 for(const [i,key] of [[2,'ram'],[3,'disk']]){
  const [used,total,free]=s[key]||[]
  if(!total){metrics[i]('—','暂无数据');continue}
  const pct=100*used/(free==null?total:used+free)
  const unit=i===2?1048576:1073741824
  const fmt=n=>(n/unit).toFixed(i===2?0:1)
  metrics[i](pct.toFixed(1)+'%',fmt(used)+' / '+fmt(total)+(i===2?' MiB':' GiB'),pct)
 }
}
function render(reset=''){
 showHealth(data.system||{})
 showLed(data.led)
 if(data.display){
  if(!initialized){
   el('epPeriod').value=data.display.period||0
   el('weatherMin').value=data.display.weatherMin||30
   el('calendarMin').value=data.display.calendarMin||30
   el('historyMin').value=data.display.historyMin||data.display.calendarMin||30
   el('photoMin').value=data.display.photoMin||data.display.calendarMin||30
   coords.value=data.display.lonlat||''
   el('epCity').value=data.display.city||''
   el('pageMode').value=data.display.mode
   el('quietStart').value=data.display.quietStart||''
   el('quietEnd').value=data.display.quietEnd||''
   el('autoNP').checked=!!data.display.autoNowPlaying
   prepare()
   initialized=true
  }
  if(!uploading){
   const n=data.display.count||0
   el('epCount').textContent=(data.display.number?'第 '+data.display.number+' 张 / ':'')+'共 '+n+' 张'
   for(const btn of album.querySelectorAll('button'))btn.disabled=n<2||data.display.state?.includes('正在刷新')
  }
  const state=data.display.state||'等待刷新'
  const busy=/正在刷新|重试/.test(state)
  if(busy)pending=0
  const queued=Date.now()<pending
  el('epState').textContent=queued?'已提交，等待屏幕响应':state
  el('epState').className=queued||busy?'working':/失败|未响应|未完成/.test(state)?'warn':''
  const save=screenBox.querySelector('.solid')
  save.disabled=busy||queued||posting||uploading
  save.textContent=uploading?'正在上传…':posting?'提交中…':queued?'已提交':busy?'刷新中…':'保存并刷新'
  if(save.disabled)for(const btn of album.querySelectorAll('button'))btn.disabled=true
  previewScreen()
  el('epPlace').textContent=(data.display.place||'')+' · Open-Meteo'
 }
 pair.disabled=changing||waiting||data.pairing==null
 pair.innerHTML=icon(data.pairing?'x':'bluetooth-searching')+(data.pairing?'停止配对':'配对 2 分钟')
 bt.querySelector('span').textContent=data.pairing==null?'未就绪':data.pairing?'可被发现':'配对已关闭'
 renderBtDevices(data.btDevices)
 for(const [k,v] of Object.entries(views)){
  const r=data.routes[k],s=v.select,online=!!data.cards[r.key]
  if(reset===k||!data.cards[s.value]||(!v.dirty&&s.value===v.last)){
   v.dirty=false
   v.rate.value=r.rate??0
   v.fmt.value=r.fmt??'AUTO'
  }
  const chosen=reset===k||!data.cards[s.value]||s.value===v.last?r.key:s.value
  v.last=r.key
  const choices=Object.keys(data.cards)
  if(!online) choices.unshift(r.key)
  const signature=JSON.stringify([choices,online,r.key])
  if(s.dataset.signature!==signature){
   s.replaceChildren()
   for(const id of choices){
    const o=new Option(label(id),id)
    o.disabled=!data.cards[id]
    s.add(o)
   }
   s.dataset.signature=signature
  }
  s.value=chosen
  v.status.textContent=!r.active?'服务未就绪':!online?'设备离线':s.value!==r.key?'当前 '+label(r.key):'输出就绪'
  v.status.className=online&&r.active?'':'warn'
  s.disabled=waiting
  const board=s.value.startsWith('rockchiprt5640c,')
  for(const o of v.rate.options)o.disabled=board&&Number(o.value)>96000
  for(const o of v.fmt.options)o.disabled=board&&['S24_3LE','S32_LE'].includes(o.value)
  v.rate.disabled=v.fmt.disabled=waiting||!data.cards[s.value]
  const same=s.value===r.key&&Number(v.rate.value)===(r.rate??0)&&v.fmt.value===(r.fmt??'AUTO')
  v.dirty=!same
  if(!same&&s.value===r.key)v.status.textContent='格式待应用'
  v.btn.disabled=waiting||!data.cards[s.value]||(same&&r.active)
 }
 const selected=Object.values(views).map(v=>v.select.value)
 el('hint').textContent=new Set(selected).size<selected.length?'共用同一张声卡时，请先停止其他来源的播放。':''
 el('foot').textContent=Object.keys(data.cards).length+' 张可用声卡 · '+location.hostname
}
function logout(){
 version=''
 shot.hidden=true
 shot.getContext('2d').clearRect(0,0,800,480)
 lastScreen.querySelector('p').hidden=false
 clearPhoto()
 initialized=false
 prefs.close()
 el('settings').close()
 sessionStorage.removeItem('ff')
 pin=''
 el('code').value=''
 el('panel').hidden=el('leave').hidden=true
 el('login').hidden=false
 message('')
}
async function load(change,manual=false){
 if(waiting||!pin||el('settings').open)return
 waiting=true
 if(data)render()
 if(change)message('正在应用输出格式…')
 try{
  const res=await fetch(change?'/route':'/status',{method:change?'POST':'GET',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:change?JSON.stringify(change):undefined,signal:AbortSignal.timeout(18000)})
  if(res.status===429){logout();message('尝试次数过多，请一分钟后重试',true);return}
  if(res.status===401){logout();message('访问码不正确或已更改',true);return}
  if(!res.ok)throw Error()
  data=await res.json()
  sessionStorage.setItem('ff',pin)
  const first=el('panel').hidden
  el('login').hidden=true
  el('panel').hidden=el('leave').hidden=false
  if(first||manual){poll();loadSensorHistory()}
  if(change)message('已应用输出设置 · '+label(change.key))
  else if(manual||el('notice').textContent==='连接失败，请重试')message('')
 }catch(e){message(change?'切换未完成，请刷新确认':'连接失败，请重试',true)}
 finally{
  waiting=false
  if(data)render(change?.source)
 }
}
el('leave').onclick=logout
const modal=el('settings')
el('edit').onclick=()=>{modal.showModal();el('newPin').focus()}
modal.onclose=()=>{el('settingsForm').reset();el('error').textContent=''}
el('cancel').onclick=()=>modal.close()
modal.oncancel=e=>{if(el('save').disabled)e.preventDefault()}
el('settingsForm').onsubmit=async e=>{
 e.preventDefault()
 const code=el('newPin').value
 if(code!==el('repeatPin').value){el('error').textContent='两次输入不一致';return}
 if(waiting){el('error').textContent='正在刷新，请稍后再试';return}
 el('save').disabled=el('cancel').disabled=true
 try{
  const r=await fetch('/code',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({code}),signal:AbortSignal.timeout(10000)})
  if(r.status===401||r.status===429){logout();message('请稍后重新登录',true);return}
  if(!r.ok)throw Error()
  pin=code
  sessionStorage.setItem('ff',pin)
  el('code').value=''
  modal.close()
  message('访问码已更新')
 }catch{el('error').textContent='未确认保存结果，请刷新后重试'}
 finally{el('save').disabled=el('cancel').disabled=false}
}
el('login').onsubmit=e=>{e.preventDefault();pin=el('code').value.trim();load(null,true)}
el('refresh').onclick=()=>load(null,true)
setInterval(()=>{if(!el('panel').hidden&&!document.hidden)load()},5000)
const decks={}
for(const [id,name,sym] of [['airplay','AirPlay','airplay'],['dlna','DLNA','cast'],['bluetooth','蓝牙','bluetooth']]){
 const box=document.createElement('section')
 box.className='deck'
 box.innerHTML='<div class="line"><strong>'+icon(sym)+name+'</strong><span class="state"></span></div><div class="song"></div><div class="by"></div><div class="timing"><time></time><progress></progress><time></time></div><div class="transport"><button type="button" data-act="prev" title="上一曲" aria-label="'+name+' 上一曲">'+icon('skip-back')+'</button><button type="button" data-act="playpause" title="播放/暂停" aria-label="'+name+' 播放或暂停">'+icon('play')+'</button><button type="button" data-act="next" title="下一曲" aria-label="'+name+' 下一曲">'+icon('skip-forward')+'</button></div><div class="words" tabindex="0"></div><div class="actions"><span></span><button title="导入本地 LRC 或 TXT" aria-label="导入歌词">'+icon('upload')+'导入歌词</button><button title="移除本地歌词">移除</button><input type="file" hidden accept=".lrc,.txt"></div>'
 el('tracks').append(box)
 const [pick,clear]=box.querySelectorAll('.actions button'),file=box.querySelector('input')
 const ctrlBtns=[...box.querySelectorAll('.transport button')]
 for(const cb of ctrlBtns)cb.onclick=async()=>{
  cb.disabled=true
  try{
   const r=await fetch('/control',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({source:id,action:cb.dataset.act}),signal:AbortSignal.timeout(5000)})
   if(!r.ok)throw Error()
   setTimeout(poll,400)
  }catch{message(name+' 播放控制失败',true)}
  finally{cb.disabled=false}
 }
 const deck=decks[id]={box,clear,key:'',file,ctrlBtns}
 const bar=document.createElement('div')
 bar.className='volume'
 bar.innerHTML='<button disabled>'+icon('volume-2')+'</button><button disabled>'+icon('minus')+'</button><input type="range" min="0" max="100" value="0" disabled aria-label="'+name+' 音量"><button disabled>'+icon('plus')+'</button><output>--</output>'
 box.querySelector('.timing').after(bar)
 const slider=bar.querySelector('input'),out=bar.querySelector('output')
 const [mute,down,up]=bar.querySelectorAll('button')
 let editing=false,revision=0,last=0,actual=null
 function describe(btn,title){
  btn.title=title
  btn.setAttribute('aria-label',name+' '+title)
 }
 deck.configure=()=>{
  slider.max=cap
  describe(down,'降低 '+step+'%')
  describe(up,'提高 '+step+'%')
  if(!editing)show(actual)
 }
 function adjust(value){
  if(editing||slider.disabled)return
  slider.value=Math.min(cap,Math.max(0,value))
  slider.onchange()
 }
 mute.onclick=()=>adjust(actual?0:last)
 down.onclick=()=>adjust(actual-step)
 up.onclick=()=>adjust(actual+step)
 function show(v){
  actual=v
  if(v>0)last=v
  slider.disabled=!Number.isInteger(v)
  down.disabled=slider.disabled||!v
  up.disabled=slider.disabled||v>=cap
  mute.disabled=slider.disabled||(!v&&!last)
  mute.innerHTML=icon(v===0?'volume-x':'volume-2')
  describe(mute,v===0?'恢复音量':'静音')
  out.classList.toggle('warn',v>cap)
  out.title=v>cap?'设备音量超过网页调音上限':'网页调音上限 '+cap+'%'
  slider.value=v??0
  out.textContent=slider.disabled?'不可用':v===0?'静音':v+'%'
 }
 deck.sync=v=>{if(!editing)show(v)}
 deck.version=()=>revision
 slider.oninput=()=>{editing=true;out.textContent=slider.value==='0'?'静音':slider.value+'%'}
 slider.onpointercancel=()=>{editing=false;show(actual)}
 slider.onblur=()=>{if(editing&&!slider.disabled){editing=false;show(actual)}}
 slider.onchange=async()=>{
  editing=true
  revision++
  mute.disabled=down.disabled=up.disabled=slider.disabled=true
  try{
   const r=await fetch('/volume',{method:'POST',headers:{'X-Panel-Key':pin,'Content-Type':'application/json'},body:JSON.stringify({source:id,volume:Number(slider.value)}),signal:AbortSignal.timeout(6500)})
   if(!r.ok)throw Error()
   show((await r.json()).volume)
   message('')
  }catch{show(null);message(name+' 音量调整失败',true)}
  finally{editing=false;revision++}
 }
 pick.onclick=()=>{file.dataset.track=deck.key;file.click()}
 clear.onclick=()=>{localStorage.removeItem(deck.key);updateLyrics(deck)}
 file.onchange=async()=>{
  const f=file.files[0],key=file.dataset.track
  file.value=''
  if(!f||!key||key!==deck.key)return
  try{
   if(f.size>128000)throw Error()
   const txt=await f.text()
   if(!txt.trim()||txt.includes('\0')||key!==deck.key)throw Error()
   localStorage.setItem(key,txt)
   updateLyrics(deck)
   message('已在本浏览器保存歌词')
  }catch{message('导入失败，请选择小于 128 KB 的 UTF-8 歌词文件',true)}
 }
}
function updateLyrics(d){
 const words=d.box.querySelector('.words'),saved=d.key&&localStorage.getItem(d.key)
 d.clear.hidden=!saved
 const txt=saved||d.track.lyrics||''
 const offset=Number(txt.match(/\[offset:([+-]?\d+)\]/i)?.[1]||0)/1000
 const lines=[]
 for(const line of txt.split(/\r?\n/)){
  const words=line.replace(/\[\d+:\d+(?:[.:]\d+)?\]/g,'').trim()
  for(const m of line.matchAll(/\[(\d+):(\d+)(?:[.:](\d+))?\]/g)){
   if(words)lines.push([60*Number(m[1])+Number(m[2])+Number('0.'+(m[3]||'0'))-offset,words])
  }
 }
 d.lines=lines.sort((a,b)=>a[0]-b[0]).slice(0,2500)
 d.last=-1
 words.textContent=''
 if(d.lines.length&&d.timed){
  for(const [,line] of d.lines){
   const item=document.createElement('div')
   item.textContent=line
   words.append(item)
  }
 }else words.textContent=d.lines.length?d.lines.map(l=>l[1]).join('\n'):txt
 words.hidden=!txt
 words.scrollTop=0
 d.box.querySelector('.actions span').textContent=saved?'本地歌词':txt?'随曲歌词':'暂无歌词'
}
function clock(t){
 return Math.floor(t/60)+':'+String(Math.floor(t%60)).padStart(2,'0')
}
function draw(d,t){
 const b=d.box,active=['playing','paused'].includes(t.state)
 b.querySelector('.state').textContent=({playing:'播放中',paused:'已暂停',idle:'待机',unknown:'未连接'})[t.state]
 b.querySelector('.song').textContent=active?(t.title||'未提供曲名'):t.state==='idle'?'暂无播放':'暂时无法获取状态'
 b.querySelector('.by').textContent=[t.artist,t.album].filter(Boolean).join(' · ')
 b.querySelector('.actions').hidden=!active
 b.querySelector('.transport').hidden=!active
 const pp=b.querySelector('.transport button[data-act="playpause"]')
 if(pp)pp.innerHTML=icon(t.state==='playing'?'pause':'play')
 b.querySelector('.timing').hidden=!active||!(t.duration||t.position)
 b.dataset.state=t.state
 b.classList.toggle('live',active)
 const key=t.title?'firefly-lrc:'+JSON.stringify([t.title,t.artist,t.album]):''
 b.querySelector('.actions button').hidden=!key
 const reload=d.key!==key||d.track?.lyrics!==t.lyrics||d.timed!==!!t.position||!d.track?.state||!['playing','paused'].includes(d.track.state)
 d.track=t
 d.timed=!!t.position
 d.key=key
 d.at=performance.now()
 if(!active){b.querySelector('.words').hidden=true;d.lines=[];return}
 if(reload)updateLyrics(d)
 tick(d)
}
function tick(d){
 const t=d.track
 if(!t||!(t.duration||t.position))return
 const pos=Math.min(t.duration||Infinity,t.position+(d.timed&&t.state==='playing'?Math.min(rate/1000+0.5,(performance.now()-d.at)/1000):0))
 const [a,z]=d.box.querySelectorAll('time'),p=d.box.querySelector('progress')
 a.textContent=clock(pos)
 z.textContent=t.duration?clock(t.duration):'--:--'
 if(t.duration){p.max=t.duration;p.value=pos}else p.removeAttribute('value')
 if(!d.timed||!d.lines?.length)return
 const i=d.lines.findLastIndex(l=>l[0]+delay<=pos)
 if(i===d.last)return
 const w=d.box.querySelector('.words')
 w.children[d.last]?.classList.remove('current')
 d.last=i
 const node=w.children[i]
 if(node){node.classList.add('current');w.scrollTop=node.offsetTop-(w.clientHeight-node.offsetHeight)/2}
 else w.scrollTop=0
}
let polling=false
async function poll(){
 if(polling||audioPage.hidden||document.hidden||el('panel').hidden||!pin)return
 polling=true
 const current=pin
 const versions=Object.fromEntries(Object.entries(decks).map(([k,d])=>[k,d.version()]))
 try{
  const response=await fetch('/music',{headers:{'X-Panel-Key':pin},signal:AbortSignal.timeout(5500)})
  if(!response.ok)throw Error()
  const info=await response.json()
  if(current===pin)for(const [k,d] of Object.entries(decks)){
   draw(d,info[k])
   if(versions[k]===d.version())d.sync(info[k].volume)
  }
 }catch{for(const d of Object.values(decks))draw(d,{state:'unknown'})}
 finally{polling=false}
}
applyOptions()
setInterval(()=>{if(!document.hidden&&!el('panel').hidden)Object.values(decks).forEach(tick)},250)
document.addEventListener('visibilitychange',poll)
if(pin)load()
