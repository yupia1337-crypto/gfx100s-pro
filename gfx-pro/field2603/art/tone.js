// SPDX-License-Identifier: GPL-2.0-only
// Coordinate system: image fractions for points, fraction of image width for radii.
function stampSegment(mask,frameBox,stroke,i){
  const [x,y,w,h]=frameBox, p=stroke.points;
  const a=Math.max(0,i-2), x0=x+w*p[a], y0=y+h*p[a+1];
  const x1=x+w*p[i], y1=y+h*p[i+1],dx=x1-x0,dy=y1-y0;
  const r=Math.max(.5,stroke.radius*w), feather=Math.max(.01,r*stroke.soft/100);
  const left=Math.max(0,Math.floor(Math.min(x0,x1)-r));
  const right=Math.min(W,Math.ceil(Math.max(x0,x1)+r));
  const top=Math.max(0,Math.floor(Math.min(y0,y1)-r));
  const bottom=Math.min(H,Math.ceil(Math.max(y0,y1)+r));
  for(let v=top;v<bottom;v++)for(let u=left;u<right;u++){
    const ex=u+.5-x0,ey=v+.5-y0;
    const t=clamp((ex*dx+ey*dy)/(dx*dx+dy*dy||1));
    const d2=(ex-dx*t)**2+(ey-dy*t)**2;
    if(d2>=r*r)continue;
    const s=clamp((r-Math.sqrt(d2))/feather);
    const m=Math.round(255*s*s*(3-2*s)),j=v*W+u;
    mask[j]=stroke.erase?Math.min(mask[j],255-m):Math.max(mask[j],m);
  }
}
function raster(strokes,box){
  const masks=[new Uint8Array(N),new Uint8Array(N)];
  for(const st of strokes){
    if(st.clear){masks[st.layer].fill(0);continue}
    for(let i=0;i<st.points.length;i+=2)stampSegment(masks[st.layer],box,st,i);
  }
  return masks;
}
function localBits(gray,p,masks,eye,face,base){
  const [a,b]=masks;
  let result=base;
  if(face&&b.some(Boolean)){
    const map=Int16Array.from(b,w=>Math.round(w*face/255));
    result=renderBits(gray,p.cut,p.strength,p.inverse,map,base);
  }
  if(a.some(Boolean)){
    // Render eyes against their own error stream. Only feathered edges blend
    // the face threshold. An eye offset of zero protects the original eyes.
    const map=Int16Array.from(a,w=>Math.round(w*eye/255));
    const top=eye?renderBits(gray,p.cut,p.strength,p.inverse,map,base):base;
    if(result===base)return top;
    let overlap=false;
    for(let i=0;i<N;i++)if(a[i]&&a[i]<255&&b[i]){
      const alpha=a[i]/255;
      map[i]=Math.round(alpha*eye+(1-alpha)*b[i]/255*face);
      overlap=true;
    }
    const edge=overlap?renderBits(gray,p.cut,p.strength,p.inverse,map,base):top;
    for(let i=0;i<N;i++)if(a[i])result[i]=a[i]===255||!b[i]?top[i]:edge[i];
  }
  return result;
}
function propagate(work,i,e){
  const x=i%W;
  if(x<W-1)work[i+1]+=7*e;
  if(i+W<N){
    if(x>0)work[i+W-1]+=3*e;
    work[i+W]+=5*e;
    if(x<W-1)work[i+W+1]+=e;
  }
}
function tone(v,cut,amount){
  const adjusted=v===255?255:v<cut?v*128/cut:128+(v-cut)*127/(255-cut);
  return amount===1?adjusted:adjusted*amount+(v>=cut?255:0)*(1-amount);
}
// A separate error stream inside the mask prevents editing an eye from changing
// the dither pattern downstream, including across gaps between two eyes.
function renderBits(gray,cut,strength,inverse,delta,exact){
  const bits=new Uint8Array(N),amount=strength/100;
  const global=new Float32Array(N),local=delta?new Float32Array(N):null;
  for(let i=0;i<N;i++){
    const v=gray[i],change=delta?delta[i]:0;
    const c=change?clamp(cut+change,1,255):cut;
    if(!strength){
      bits[i]=(!change&&exact)?exact[i]:((v>=c)^inverse);
      continue;
    }
    const g=tone(v,cut,amount)+global[i],white=g>=128;
    const e=(g-(white?255:0))/16;
    propagate(global,i,e);
    if(change){
      const t=tone(v,c,amount)+local[i],on=t>=128;
      bits[i]=on^inverse;
      propagate(local,i,(t-(on?255:0))/16);
    }else{
      bits[i]=exact?exact[i]:white^inverse;
      if(local)propagate(local,i,e);
    }
  }
  return bits;
}
function unpack64(encoded){
  if(typeof encoded!=='string'||encoded.length!==11664)throw Error('肩屏文件长度错误');
  const b=atob(encoded);
  if(b.length!==8748||b.slice(0,8)!==MAGIC)throw Error('需要 304 × 230 静态壁纸');
  return Uint8Array.from({length:N},(_,i)=>{
    const bit=N-1-i;
    return (b.charCodeAt(8+(bit>>3))>>(7-(bit&7)))&1;
  });
}
const fields=['cover','zoom','x','y','inverse','cut','strength'];
function validateItem(t,a){
  const invalid=()=>{throw Error('请检查 '+a.slot+' 号图的参数与画笔数据')};
  if(t.file!=='GFXW'+a.slot+'.BIN'||t.original!==a.local)invalid();
  const bounded=(v,lo,hi)=>Number.isFinite(v)&&v>=lo&&v<=hi;
  const int=(v,lo,hi)=>Number.isInteger(v)&&bounded(v,lo,hi);
  if(!int(t.cover,0,1)||!int(t.inverse,0,1)||!int(t.dither,0,1)||!int(t.cut,1,255)||
     !bounded(t.zoom,1,3.5)||!bounded(t.x,0,1)||!bounded(t.y,0,1))invalid();
  const strength=t.strength??(100*t.dither);
  if(!int(strength,0,100))invalid();
  const params={cover:t.cover,inverse:t.inverse,x:t.x,y:t.y,zoom:t.zoom,cut:t.cut,strength};
  const eye=t.eye??32,face=t.face??-20,strokes=t.strokes??[];
  if(!int(eye,-128,128)||!int(face,-128,128)||!Array.isArray(strokes)||strokes.length>2000)invalid();
  let total=0;
  for(const st of strokes){
    if(!st||!int(st.layer,0,1))invalid();
    if(st.clear===true)continue;
    if(!bounded(st.radius,.0001,1)||!int(st.soft,0,100)||typeof st.erase!=='boolean'||
       !Array.isArray(st.points)||!st.points.length||st.points.length%2||
       (total+=st.points.length)>200000||!st.points.every(p=>bounded(p,0,1)))invalid();
  }
  const bits=unpack64(t.binBase64);pack(bits);
  return {params,eye,face,strokes,bin:pack(bits)};
}
function parseDocument(doc,entries){
  if(doc.format!==MAGIC||doc.width!==W||doc.height!==H||doc.version!=='0.26.03'||
    !Array.isArray(doc.items)||!doc.items.length||doc.items.length>entries.length)
    throw Error('请选择 0.26.03 肩屏图库导出的 JSON');
  const states=new Map();
  for(const t of doc.items){
    const i=entries.findIndex(e=>t.slot===e.slot);
    if(i<0||states.has(i))throw Error('编号重复或超出图库范围');
    states.set(i,validateItem(t,entries[i]));
  }
  return states;
}
