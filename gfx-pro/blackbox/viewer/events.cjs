"use strict";
// Reuse the installed offline viewer. The input is data, never script.
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm");
const html=fs.readFileSync(path.join(__dirname,"黑匣子.html"),"utf8");
const code=html.split('<script id="core">')[1].split("</script>")[0];
const c=vm.runInNewContext(code+"\nBB",{TextEncoder,setTimeout});
async function run(){
  const files=JSON.parse(fs.readFileSync(0,"utf8")).map(([name,text])=>c.mock(name,text));
  const data=await c.load(files);
  if(!data.groups.length||data.items.some(f=>!c.inBox(f.version)))
    throw Error("请选择同一张卡的 GFXBOX 备份，保留原始文件名和 CSV 行。");
  const out=[];
  for(const s of data.groups){
    const partial=!!(s.flags.length||data.partial||data.incomplete||s.ambiguous);
    const base={version:s.pages[0].version,session:s.id,source:s.origin,partial};
    const first=s.rows[0];
    const summary=c.inspect(data,s,false);
    out.push({...base,kind:"本批概览",seq:0,block:first.id,lost:s.lost,
      reason:[summary.observed,...summary.hints].filter(Boolean).join(" ")||summary.meaning});
    for(const r of s.rows){
      if([1,13,14].includes(r.kind))continue;
      out.push({...base,seq:r.seq,block:r.id,tick10:r.tick,kind:c.eventLabel(r),
        code:[r.kind,r.a,r.b],reason:c.time(r.tick)+" · "+r.desc,partial:partial||!r.ok});
    }
  }
  process.stdout.write(JSON.stringify(out));
}
run().catch(e=>{console.error(e.message);process.exitCode=1;});
