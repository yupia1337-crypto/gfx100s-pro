// SPDX-License-Identifier: GPL-2.0-only
// Offline pixel and wire-format tests extracted from test-fine.cjs.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const lib=['panel.js','tone.js'].map(f=>fs.readFileSync(path.join(__dirname,f),'utf8')).join('\n');
const tests=`
const g=Uint8Array.from({length:N},(_,i)=>((i*77)%256));
for(const cut of [1,64,134,222,255])for(const invert of [0,1])for(const d of [0,1]){
 assert.deepEqual(renderBits(g,cut,100*d,invert),monochrome(g,cut,d,invert));
}
console.log('PASS 20 legacy endpoint combinations');
const gray=Uint8Array.from({length:N},(_,i)=>i%304<152?110:165);
const bw=renderBits(gray,128,0,0);
const counts=[0,10,25,50,75,90,100].map(v=>renderBits(gray,128,v,0).reduce((n,p,i)=>n+(p!==bw[i]),0));
assert.ok(counts.every((c,i)=>!i||c>counts[i-1]));
console.log('PASS ordered grain densities',counts.join(' '));
const eye={layer:0,points:[.3,.4,.6,.4],radius:.04,soft:35,erase:false};
const face={layer:1,points:[.45,.46],radius:.33,soft:80,erase:false};
const box=[0,0,W,H],m=raster([eye,face],box),slot=92*W+136;
assert.equal(m[0][slot],255);
assert.equal(raster([eye,{...eye,erase:true}],box)[0][slot],0);
assert.equal(raster([eye,{layer:0,clear:true}],box)[0].some(Boolean),false);
assert.equal(raster([eye],[-40,-10,608,460])[0][174*W+210],255);
for(const strength of [0,1,35,70,100]){
 const p={cut:128,strength,inverse:0},base=renderBits(g,p.cut,strength,0);
 const faceOnly=localBits(g,p,[new Uint8Array(N),m[1]],0,-35,base);
 const both=localBits(g,p,m,45,-35,base);
 const eyes=localBits(g,p,[m[0],new Uint8Array(N)],45,0,base);
 let edits=0;
 for(let i=0;i<N;i++){
  if(!m[0][i])assert.equal(faceOnly[i],both[i]);
  if(!m[0][i]&&!m[1][i])assert.equal(both[i],base[i]);
  if(m[0][i]===255)assert.equal(both[i],eyes[i]);
  edits+=both[i]!==base[i];
 }
 assert.ok(edits>200);
 assert.deepEqual(unpack64(btoa(String.fromCharCode(...pack(both)))),both);
}
console.log('PASS camera packing, layer independence, position, clear, erase');
`;
vm.runInNewContext('const W=304,H=230,N=W*H,MAGIC="GFXWALL1",clamp=(v,l=0,h=1)=>Math.min(h,Math.max(l,v));\n'+lib+'\n'+tests,{assert,atob,btoa,console});
