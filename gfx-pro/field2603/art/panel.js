// SPDX-License-Identifier: GPL-2.0-only
// Extracted from the GFX PRO 0.23.00 panel editor.
function monochrome(gray,cut,dither,inverse) {
  const result=new Uint8Array(N), work=new Float32Array(N);
  for(let i=0;i<N;i++){
    const v=gray[i];
    if(!dither){result[i]=(v>=cut)^inverse;continue}
    // 分段映射保持黑、白端点，阈值决定中间调。误差不跨行回绕。
    const adjusted=v===255?255:v<cut?v*128/cut:128+(v-cut)*127/(255-cut);
    const x=i%W, t=adjusted+work[i], white=t>=128;
    result[i]=white^inverse;
    const e=(t-(white?255:0))/16;
    if(x<W-1) work[i+1]+=7*e;
    if(i+W<N){
      if(x>0) work[i+W-1]+=3*e;
      work[i+W]+=5*e;
      if(x<W-1) work[i+W+1]+=e;
    }
  }
  return result;
}
function pack(bits) {
  if(bits.length!==N) throw Error('肩屏尺寸必须是 304 × 230');
  const file=new Uint8Array(8+N/8);
  for(let i=0;i<8;i++) file[i]=MAGIC.charCodeAt(i);
  let whites=0;
  for(let i=0;i<N;i++){
    const bit=bits[N-1-i];
    if(bit!==0&&bit!==1) throw Error('只允许黑白像素');
    file[8+(i>>3)]|=bit<<(7-(i&7));
    whites+=bit;
  }
  if(!whites||whites===N) throw Error('画面为纯黑或纯白，请调整阈值或更换照片。');
  return file;
}
