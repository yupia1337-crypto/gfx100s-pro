// SPDX-License-Identifier: GPL-2.0-only
const states=album.map(a=>fresh(a)),buttons=[];
const overlay=$('overlay').getContext('2d'),screen=$('screen');
const layerButtons=document.querySelectorAll('[data-layer]');
const brushSizes=[14,44],softness=[35,65],layers=['眼睛','面部'];
let selected=-1,layer=0,erase=false,comparison='',drawing=null,masks=null;
let boxKey='',globalKey='',base=null,currentBits=null,busyImport=false;
const current=()=>states[selected];
const signed=n=>(n>0?'+':'')+n;
const press=(el,on)=>el.setAttribute('aria-pressed',String(on));
function changed(s,a){
  if(!a.preset)return !!s.strokes.length||!identical(s.params,a.initial);
  const t=a.preset;
  return !identical(s.params,{...t,strength:t.strength??t.dither*100})||
    s.eye!==(t.eye??32)||s.face!==(t.face??-20)||JSON.stringify(s.strokes)!==JSON.stringify(t.strokes??[]);
}
function fresh(a){
  if(a.preset){
    const s=validateItem(a.preset,a);
    s.strokes=structuredClone(s.strokes);
    return {...s,points:s.strokes.reduce((n,t)=>n+(t.points?.length||0),0),redo:[],edited:false};
  }
  return {params:{...a.initial},eye:32,face:-20,strokes:[],points:0,redo:[],bin:null,edited:false};
}
function snapshot(){
  return {cover:settings.cover,zoom:settings.zoom,x:settings.x,y:settings.y,
    inverse:settings.inverse,cut:Number($('cut').value),strength:Number($('strength').value)};
}
function identical(a,b){return fields.every(k=>a[k]===b[k])}
function update(){
  const edited=states.filter(s=>s.edited);
  $('count').textContent=edited.length?'已改 '+edited.length+' 张':'已载入你的 '+album.length+' 张图';
  $('send').disabled=pending||busyImport||!edited.length||edited.some(s=>!s.bin);
  $('open').disabled=busyImport||pending;
  $('save').disabled=pending||busyImport||!!comparison||!fileBytes;
  $('undo').disabled=pending||!current()?.strokes.length;
  $('redo').disabled=pending||!current()?.redo.length;
  $('clear').disabled=pending||!masks||layer===2||!masks[layer].some(Boolean);
  for(let i=0;i<buttons.length;i++){
    buttons[i].classList.toggle('edited',states[i].edited);
    press(buttons[i],i===selected);
  }
}
function invalidate(){
  cachedGray=null;boxKey='';globalKey='';masks=null;base=null;currentBits=null;
}
function loadState(){
  const s=current(),p=s.params;
  Object.assign(settings,p);$('cut').value=p.cut;$('strength').value=p.strength;
  comparison='';invalidate();redraw();
}
function invalidateComparison(){
  comparison='';
  $('demo').textContent='查看卡版';$('before').textContent='隐藏局部';
  press($('demo'),false);press($('before'),false);
}
function finishStroke(){
  if(!drawing)return;
  const d=drawing;drawing=null;
  if(screen.hasPointerCapture(d.id))screen.releasePointerCapture(d.id);
  update();
}
async function select(i){
  if(busyImport)return;
  finishStroke();
  const id=++ticket, a=album[i];
  pending=true;update();
  $('pointer').hidden=true;
  message('正在本机读取图片…');
  try{
    const bytes=Uint8Array.from(atob(a.jpg),v=>v.charCodeAt(0));
    const img=await createImageBitmap(new Blob([bytes],{type:'image/jpeg'}),{imageOrientation:'from-image'});
    if(id!==ticket){img.close();return}
    photo?.close();photo=img;selected=i;
    $('name').textContent=a.slot+'　'+a.name;
    $('size').textContent='原图 '+a.iw+' × '+a.ih+'　·　肩屏 304 × 230';
    $('credit').href=a.source;
    $('choose').href='data:image/jpeg;base64,'+a.jpg;$('choose').download=a.local;
    $('save').textContent='导出当前壁纸　GFXW'+a.slot+'.BIN';
    pending=false;loadState();centerViewport();
  }catch(e){
    if(id!==ticket)return;
    pending=false;update();message('读取失败，'+e.message,true);
  }
}
function paintBits(ctx,bits){
  const pic=ctx.createImageData(W,H);
  for(let i=0;i<N;i++){
    pic.data[4*i]=pic.data[4*i+1]=pic.data[4*i+2]=bits[i]*255;pic.data[4*i+3]=255;
  }
  ctx.putImageData(pic,0,0);
}
function paintOverlay(){
  overlay.clearRect(0,0,W,H);
  if(comparison||layer===2||!masks||!$('mask').checked)return;
  const pic=overlay.createImageData(W,H),data=pic.data;
  for(let i=0;i<N;i++){
    const eye=masks[0][i],face=masks[1][i];if(!eye&&!face)continue;
    const j=i*4;
    data[j]=eye?255:0;data[j+1]=eye?93:189;data[j+2]=eye?25:171;
    data[j+3]=Math.round((eye||face)*((eye?0:1)===layer ? .55 : .24));
  }
  overlay.putImageData(pic,0,0);
}
function controls(){
  const s=current();
  for(const b of options)press(b,settings[b.dataset.key]===Number(b.dataset.v));
  for(const b of layerButtons)press(b,layer===Number(b.dataset.layer));
  $('value').textContent=$('cut').value;$('density').textContent=$('strength').value+'%';
  $('eyeValue').textContent=signed(s.eye);$('faceValue').textContent=signed(s.face);
  $('brush').hidden=layer===2;$('crop').hidden=layer!==2;
  screen.classList.toggle('paint',layer!==2&&!comparison);
  if(layer===2){
    $('region').textContent='选区跟随原图';
    $('method').textContent=settings.cover?'拖动预览调整位置':'完整显示原图';
    $('guide').textContent=settings.cover?'方向键移动 1 像素，按住 Shift 移动 8 像素。':'选择居中铺满可调整位置。';
    return;
  }
  press($('pen'),!erase);press($('rubber'),erase);
  const delta=layer===0?s.eye:s.face;
  $('localLabel').textContent=layers[layer]+'阈值';
  $('offset').value=delta;$('delta').textContent=signed(delta);
  $('radius').value=brushSizes[layer];$('diameter').textContent=brushSizes[layer]+' px';
  $('soft').value=softness[layer];$('softValue').textContent=softness[layer]+'%';
  const used=masks[layer].some(Boolean);
  $('region').textContent=used?'中心阈值 '+clamp(s.params.cut+delta,1,255):'尚未涂选';
  $('method').textContent=(erase?'擦除':'涂选')+' · '+layers[layer];
  $('guide').textContent='在大图上拖动画笔。橙色为眼睛，青色为面部。重叠处眼睛优先。';
  $('tip').textContent=settings.inverse?'反色下，正值变亮，负值变暗。':'正值加深线条，负值提亮肤色。单击数值滑块后可用方向键微调。';
}
function redraw(){
  if(!photo||pending||busyImport)return;
  invalidateComparison();
  const a=album[selected],s=current(),p=s.params=snapshot();
  const box=frame(photo.width,photo.height,p.cover),key=box.join('/');
  if(key!==boxKey){
    masks=raster(s.strokes,box);boxKey=key;cachedGray=null;paintPosition();
  }
  controls();
  const gkey=[key,p.cut,p.strength,p.inverse].join('|');
  if(globalKey!==gkey){
    base=identical(p,a.initial)&&a.exact?unpack64(a.exact):renderBits(pixels(),p.cut,p.strength,p.inverse);
    globalKey=gkey;
  }
  const touched=s.strokes.length>0;
  currentBits=touched?localBits(pixels(),p,masks,s.eye,s.face,base):base;
  s.edited=changed(s,a);
  if(!s.edited&&a.preset)currentBits=unpack64(a.preset.binBase64);
  paintBits(screenCtx,currentBits);paintOverlay();
  paintBits(buttons[selected].querySelector('canvas').getContext('2d'),currentBits);
  fileBytes=s.bin=null;
  try{
    fileBytes=s.bin=pack(currentBits);
    message('静态版 · 304 × 230 · '+(p.inverse?'反色':'正色')+' · 抖动 '+p.strength+'%');
  }catch(e){message(e.message,true)}
  update();
}
function syncLayer(i){
  finishStroke();layer=i;erase=false;$('pointer').hidden=true;redraw();
}
function centerViewport(){
  const v=$('viewport');v.scrollLeft=(v.scrollWidth-v.clientWidth)/2;v.scrollTop=(v.scrollHeight-v.clientHeight)/2;
}
function point(e){
  const rect=screen.getBoundingClientRect();
  return [clamp((e.clientX-rect.left)/rect.width)*W,clamp((e.clientY-rect.top)/rect.height)*H];
}
function cursor(e){
  const dot=$('pointer');
  dot.hidden=layer===2||!!comparison||pending||e.altKey||drawing?.pan===true;
  if(dot.hidden)return;
  const [x,y]=point(e);dot.style.left=x/W*100+'%';dot.style.top=y/H*100+'%';
  dot.style.width=brushSizes[layer]/W*100+'%';
  dot.style.borderColor=erase?'#46505a':layer===0?'#ff652c':'#00b59e';
}
function record(e){
  const st=drawing.stroke,p=st.points;
  const box=frame(photo.width,photo.height,settings.cover),[left,top,w,h]=box;
  const [x,y]=point(e);
  if((x<left||y<top||x>=left+w||y>=top+h)&&!p.length)return;
  const u=(clamp(Math.floor(x),left,left+w-1)+.5-left)/w;
  const v=(clamp(Math.floor(y),top,top+h-1)+.5-top)/h;
  if(p.length&&p[p.length-2]===u&&p[p.length-1]===v)return;
  const s=current();
  if((s.strokes.length>=2000&&!p.length)||s.points>=200000){
    message('这张图的选区已达到上限，请先撤销部分笔画。',true);return;
  }
  if(!p.length){s.strokes.push(st);s.redo=[]}
  p.push(u,v);s.points=(s.points||0)+2;
  stampSegment(masks[st.layer],box,st,p.length-2);redraw();
}
function bindBrush(){
  const start=screen.onpointerdown,move=screen.onpointermove,end=screen.onpointerup,key=screen.onkeydown;
  screen.onkeydown=e=>{if(!pending&&!comparison&&layer===2)key(e)};
  screen.onpointerdown=e=>{
    if(!photo||pending||busyImport||drawing||e.button!==0||!e.isPrimary)return;
    if(comparison)redraw();
    if(!e.altKey&&layer===2){start(e);return}
    e.preventDefault();screen.setPointerCapture(e.pointerId);
    const v=$('viewport'),box=frame(photo.width,photo.height,settings.cover);
    drawing={id:e.pointerId,pan:e.altKey,x:e.clientX,y:e.clientY,left:v.scrollLeft,top:v.scrollTop};
    if(e.altKey)return;
    drawing.stroke={layer,erase,soft:softness[layer],radius:brushSizes[layer]/(2*box[2]),points:[]};
    cursor(e);record(e);
  };
  screen.onpointermove=e=>{
    cursor(e);
    if(!drawing){if(layer===2)move(e);return}
    if(e.pointerId!==drawing.id)return;
    if(drawing.pan){
      const v=$('viewport');v.scrollLeft=drawing.left+drawing.x-e.clientX;v.scrollTop=drawing.top+drawing.y-e.clientY;
    }else record(e);
  };
  screen.onpointerleave=()=>{$('pointer').hidden=true};
  screen.onpointercancel=screen.onlostpointercapture=screen.onpointerup=e=>{
    if(drawing?.id===e.pointerId){finishStroke();$('pointer').hidden=true}
    end(e);
  };
  const mapDown=$('map').onpointerdown;
  $('map').onpointerdown=e=>{
    if(!busyImport&&!pending&&photo){
      if(layer!==2)syncLayer(2);
      mapDown(e);
    }
  };
}
function historyAction(op){
  if(pending||busyImport||!photo)return;
  finishStroke();
  const s=current();
  if(op==='clear'){
    if(layer===2||s.strokes.length>=2000)return;
    s.strokes.push({layer,clear:true});s.redo=[];
  }else{
    const [from,to]=op==='undo'?[s.strokes,s.redo]:[s.redo,s.strokes];
    if(!from.length)return;
    to.push(from.pop());
  }
  s.points=s.strokes.reduce((n,t)=>n+(t.points?.length||0),0);
  boxKey='';redraw();
}
function download(name,bytes,type){
  const link=document.createElement('a'),url=URL.createObjectURL(new Blob([bytes],{type}));
  link.download=name;link.href=url;document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function report(){
  const items=[];
  states.forEach((v,i)=>{
    if(!v.edited)return;
    if(!v.bin)throw Error('请检查 '+album[i].slot+' 的画面');
    items.push({slot:album[i].slot,original:album[i].local,...v.params,dither:Number(v.params.strength>0),
      eye:v.eye,face:v.face,strokes:v.strokes,file:'GFXW'+album[i].slot+'.BIN',
      binBase64:btoa(String.fromCharCode(...v.bin))});
  });
  return {format:MAGIC,version:'0.26.03',editor:'0.27.01',width:W,height:H,items};
}
async function importFile(file){
  if(!file||busyImport||pending)return;
  finishStroke();busyImport=true;update();
  try{
    if(file.size>64*1024*1024)throw Error('参数文件过大');
    const replacements=parseDocument(JSON.parse(await file.text()),album);
    const conflicts=[...replacements.keys()].filter(i=>states[i].edited);
    if(conflicts.length&&!confirm('替换 '+conflicts.map(i=>album[i].slot).join('、')+' 的本页调整？其他编号会保留。'))return;
    for(const [i,next] of replacements){
      const a=album[i];
      states[i]={...next,points:next.strokes.reduce((n,t)=>n+(t.points?.length||0),0),redo:[],
        edited:changed(next,a)};
      paintBits(buttons[i].querySelector('canvas').getContext('2d'),unpack64(btoa(String.fromCharCode(...next.bin))));
    }
    busyImport=false;
    await select(replacements.keys().next().value);
    if(fileBytes&&!pending)message('已载入 '+replacements.size+' 张图的参数和选区。');
  }catch(e){message('导入失败，'+e.message,true)}
  finally{busyImport=false;update()}
}
const reference=new Image();reference.src=plate;
function compare(kind){
  if(!photo||pending||busyImport)return;
  if(comparison===kind){redraw();return}
  if(kind==='card'&&!reference.naturalWidth)return;
  invalidateComparison();comparison=kind;
  if(kind==='card'){
    screenCtx.drawImage(reference,4+312*((Number(album[selected].slot)-7)%3),4+238*Math.floor((Number(album[selected].slot)-7)/3),W,H,0,0,W,H);
    $('demo').textContent='回到调参';press($('demo'),true);
    message('正在查看原卡版。');
  }else{
    paintBits(screenCtx,base);$('before').textContent='显示局部';press($('before'),true);
    message('正在查看仅应用全局设置的画面。');
  }
  $('pointer').hidden=true;paintOverlay();update();
}
$('demo').onclick=()=>compare('card');$('before').onclick=()=>compare('global');
$('open').onclick=()=>$('file').click();
$('file').onchange=e=>{const file=e.target.files[0];e.target.value='';importFile(file)};
$('send').onclick=()=>{
  if(pending||busyImport)return;
  try{
    const doc=report();if(!doc.items.length)return;
    download('肩屏精修-0.26.03.json',JSON.stringify(doc),'application/json');
    message('已请求下载 '+doc.items.length+' 张图的参数、选区和黑白画面。');
  }catch(e){message(e.message,true)}
};
$('save').onclick=()=>{
  if(!pending&&fileBytes&&!comparison)download('GFXW'+album[selected].slot+'.BIN',fileBytes,'application/octet-stream');
};
for(const b of options)b.onclick=()=>{
  if(!pending&&!busyImport){settings[b.dataset.key]=Number(b.dataset.v);redraw()}
};
$('cut').oninput=$('strength').oninput=redraw;
$('reset').onclick=()=>{
  if(!pending&&!busyImport&&selected>=0){
    if(current().edited&&!confirm('还原这张图保存的参数和局部选区？'))return;
    finishStroke();states[selected]=fresh(album[selected]);loadState();
  }
};
for(const b of layerButtons)b.onclick=()=>syncLayer(Number(b.dataset.layer));
$('offset').oninput=()=>{
  if(pending||busyImport||layer===2)return;
  current()[layer===0?'eye':'face']=Number($('offset').value);redraw();
};
$('radius').oninput=()=>{brushSizes[layer]=Number($('radius').value);controls()};
$('soft').oninput=()=>{softness[layer]=Number($('soft').value);controls()};
$('pen').onclick=()=>{erase=false;redraw()};
$('rubber').onclick=()=>{erase=true;redraw()};
$('mask').onchange=paintOverlay;
$('scale').onchange=()=>{
  const scale=Number($('scale').value);
  $('viewport').classList.toggle('enlarged',scale>1);
  $('surface').style.width=scale?W*scale+'px':'';centerViewport();
};
for(const op of ['undo','redo','clear'])$(op).onclick=()=>historyAction(op);
document.addEventListener('keydown',e=>{
  if(!(e.ctrlKey||e.metaKey)||e.altKey)return;
  if(e.key.toLowerCase()==='z'||e.key.toLowerCase()==='y'){
    e.preventDefault();historyAction(e.shiftKey||e.key.toLowerCase()==='y'?'redo':'undo');
  }
});
album.forEach((a,i)=>{
  const button=document.createElement('button'),thumb=document.createElement('canvas');
  thumb.width=W;thumb.height=H;button.append(thumb);
  const ctx=thumb.getContext('2d');
  if(a.exact)paintBits(ctx,unpack64(a.preset?.binBase64??a.exact));
  else reference.addEventListener('load',()=>{
    if(!states[i].edited)ctx.drawImage(reference,4+312*(i%3),4+238*Math.floor(i/3),W,H,0,0,W,H);
  });
  for(const [tag,text] of [['b',a.slot],['span',a.name]]){
    const el=document.createElement(tag);el.textContent=text;button.append(el);
  }
  button.title=a.name;button.onclick=()=>select(i);
  buttons.push(button);$('album').append(button);
});
bindPosition();bindBrush();select(0);
