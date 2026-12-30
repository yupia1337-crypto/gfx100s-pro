"use strict";
// Run the shipped offline parser, with no browser input or camera access.
const fs=require("node:fs"), path=require("node:path"), vm=require("node:vm");
const assert=require("node:assert/strict");
const here=__dirname, bb=path.dirname(here), pro=path.dirname(bb);
const html=fs.readFileSync(path.join(here,"黑匣子.html"),"utf8");
const script=id=>html.split('<script id="'+id+'">')[1].split("</script>")[0];
const c=vm.runInNewContext(script("core")+"\nBB",{TextEncoder,setTimeout});
new vm.Script(script("ui"));
// Run display() against an in-memory text tree, without browser or input events.
function rendered(sample){
  const nodes=new Map();
  const element=()=>({parentElement:{},children:[],append(n){this.children.push(n)},replaceChildren(){this.children=[]}});
  const get=id=>{if(!nodes.has(id))nodes.set(id,element());return nodes.get(id)};
  const ui=script("ui").replace(/\}\)\(\);\s*$/,"display(sample);\n})();");
  vm.runInNewContext(ui,{BB:c,sample,document:{getElementById:get,createElement:element},window:{addEventListener(){}}});
  const rows=get("timeline").children.slice(1);
  return {stage:get("stage").textContent,last:get("duration").textContent,observed:get("observed").textContent,
    timeline:rows.map(li=>li.children[3].textContent),details:rows.map(li=>li.children[4].textContent),
    warnings:rows.map(li=>li.children[3].className.includes("warn"))};
}
const enc=new TextEncoder();
function input(name,bytes){
  return {name,size:bytes.length,slice(a,b){return {arrayBuffer:()=>bytes.slice(a,b)}}};
}
function page({id=1,s=id,origin="SIM",seq=1,body=[[10,1],[10,14],[20,2]],count=body.length,change=x=>x,name}={}){
  const rows=body.map(([t,k,a=0,b=0,lost=0,n=seq++])=>[c.VERSION,origin,s,id,count,n,t,k,a,b,lost]);
  const end=rows.at(-1).slice();end.splice(7,3,16,0,0);
  return c.mock(name||"BB"+String(id).padStart(6,"0")+".CSV",change([c.HEADER,...rows,end,""].join("\r\n")));
}
function bundle(dir){
  const root=path.resolve(dir);
  const allowed=[bb,path.join(pro,"work","0.09.00")];
  if(!allowed.some(p=>root.startsWith(p+path.sep)||root===p))throw Error("Only local BB simulator output is accepted");
  if(fs.realpathSync.native(root)!==root)throw Error("Redirected input");
  return fs.readdirSync(root,{withFileTypes:true}).filter(d=>d.isFile()&&(/\.CSV$/i.test(d.name)||/^(ENABLE|BLACKBOX)\.TXT$/i.test(d.name)))
    .slice(0,c.LIMIT.entries+1).map(d=>{
      if(!/^(BB|GP)\d{6}\.CSV$/i.test(d.name))return {name:d.name};
      const p=path.join(root,d.name);
      if(fs.realpathSync.native(p)!==p)throw Error("Redirected file");
      return {name:d.name,size:fs.statSync(p).size,slice(a,b){return {arrayBuffer:()=>{
        const fd=fs.openSync(p,"r");
        try{const buf=Buffer.alloc(b-a);return buf.subarray(0,fs.readSync(fd,buf,0,buf.length,a))}
        finally{fs.closeSync(fd)}
      }}}};
    });
}
async function readBundle(dir){
  const data=await c.load(bundle(dir));
  data.simulated=true;
  return data;
}
function summary(d,confirmed=false){
  const label=r=>r?c.eventLabel(r):null;
  return {viewer:c.VIEWER,source:"SIM fixture",partial:d.incomplete,issues:c.notes(d),scope:c.scopeText(d),events:d.count,
    gp:{camera:d.gp.CAMERA,sim:d.gp.SIM,routeB:d.gp.B,ambiguous:d.gp.conflict,candidates:c.canGP(d,confirmed)?d.gp.match:null},
    sessions:d.groups.map(s=>({origin:s.origin,session:s.id,blocks:s.pages.length,
      ...c.inspect(d,s,confirmed),kind:s.stage?.kind??null,stageLabel:label(s.stage),stageTick:s.stage?.tick??null,
      action:s.action?.kind??null,actionLabel:label(s.action),actionTick:s.action?.tick??null,actionText:s.action?.desc??null,
      lastKind:s.last?.kind??null,lastLabel:label(s.last),tick:s.last?.tick??null,delta:s.last?.delta??null,
      priorBlock:s.prior?.a??null,priorResult:s.prior?.b??null,lostMax:s.last?s.lost:null}))};
}
module.exports={core:c,page,input,readBundle,summary};

async function validateSamples(dir,args){
  const root=path.resolve(dir);
  const staged=path.dirname(root)===path.join(bb,"samples")&&/^run-\d{8}-\d{6}-\d{6}$/.test(path.basename(root));
  const repeated=path.dirname(root)===path.join(pro,"work","0.09.00","rechecks")&&
    /^run-\d{8}-\d{6}-\d{6}-\d{8}-\d{6}-\d{6}-SIM$/.test(path.basename(root));
  if(!staged&&!repeated)
    throw Error("Expected gfx-pro/blackbox/samples/run-...");
  const slots=["slot-a","slot-b"];
  const cases=args.includes("--video-only")?["video"]:["first","sessions","damaged"];
  if(!cases.includes("video")&&!args.includes("--boots-only")){
    cases.push("journey","photos");
    if(args.includes("--with-video")||slots.some(slot=>fs.existsSync(path.join(root,slot,"video"))))cases.push("video");
  }
  for(const slot of ["slot-a","slot-b"]){
    for(const scenario of cases){
      const p=path.join(root,slot,scenario);
      if(!fs.existsSync(p))throw Error("Missing simulator scenario "+slot+"/"+scenario);
      const d=await readBundle(p),out=summary(d,true),ss=out.sessions;
      assert.ok(ss.length&&ss.every(s=>s.origin==="SIM"),"Expected SIM sessions");
      assert.ok(!d.gp.bad&&!d.gp.CAMERA&&!d.gp.conflict);
      assert.doesNotMatch(c.report(d,true),/DSCF|_DSF|GP\d+\.CSV|BB\d+\.CSV|确认死机|已成功关机/);
      if(scenario==="damaged"){
        assert.equal(ss.length,3);assert.ok(d.incomplete&&d.bad===1);
        assert.equal(ss[0].priorResult,4);assert.equal(ss[0].priorBlock,ss[0].session-1);
        assert.ok(ss[0].uncertain&&ss[1].uncertain);
        assert.doesNotMatch(c.report(d,true),/互证|已到退出阶段|收到关机请求/);
        assert.match(c.report(d,true),/截断/);
      }else{
        assert.ok(!d.incomplete&&!d.bad);
        if(scenario==="first"){
          assert.equal(ss.length,1);assert.equal(ss[0].priorResult,0);
          assert.equal(ss[0].priorBlock,0);assert.match(ss[0].prior,/首次可见/);
          assert.equal(d.count,2);assert.equal(ss[0].action,null);
        }else if(scenario==="sessions"){
          assert.deepEqual(Array.from(ss,x=>x.priorResult),[2,1,0]);
          assert.equal(ss[1].state,"收到关机请求");
          for(const s of ss.slice(0,2)){
            assert.equal(s.priorBlock,s.session-1);assert.match(s.prior,/互证/);
          }
          assert.match(ss[1].prior,/上次未见正常结束，原因未知/);
        }else if(scenario==="video"){
          assert.equal(ss.length,2);assert.equal(ss[0].priorResult,1);assert.match(ss[0].prior,/互证/);
          const video=d.groups[1].rows.filter(r=>r.kind===17);
          assert.deepEqual(Array.from(video,r=>[r.a,r.b]),[[1,6],[3,6],[2,9375],[3,167],[4,18735]]);
          assert.match(video[0].desc,/界面 UI 拒绝/);assert.match(video[1].desc,/录制服务 拒绝/);
          assert.match(video[2].desc,/转交机身.*23.98 fps.*起录结果未知/);
          assert.match(video[3].desc,/23.98 fps.*24 fps.*不一致/);
          assert.match(video[4].desc,/转交机身.*24 fps.*起录结果未知/);
          assert.doesNotMatch(c.report(d,true),/已起录|已开始录像|录制成功/);
        }else if(scenario==="journey"){
          assert.equal(ss.length,2);assert.equal(ss[0].priorResult,2);assert.match(ss[0].prior,/互证/);
          assert.equal(ss[1].state,"收到关机请求");assert.equal(out.gp.candidates,1);
          const rows=d.groups[1].rows;
          for(const k of [1,5,6,7,11,12,14,15,3])assert.ok(rows.some(r=>r.ok&&r.kind===k));
          assert.equal(rows.at(-1).kind,3);
          assert.deepEqual(Array.from(rows.filter(r=>r.kind===7),r=>[r.a,r.b]),[[1,6],[4,6],[2,6],[5,6]]);
        }else{
          assert.equal(ss.length,1);assert.equal(out.gp.sim,13);assert.equal(out.gp.candidates,13);
          assert.equal(d.gp.unmatched,0);assert.equal(d.gp.loss,0);assert.equal(ss[0].lostMax,0);
          const rows=d.groups[0].rows;
          for(const k of [1,5,6,7,11,12,14,15])assert.ok(rows.some(r=>r.ok&&r.kind===k));
          for(const a of [1,2,5])for(let b=4;b<=9;b++)
            assert.ok(rows.some(r=>r.kind===7&&r.a===a&&r.b===b),"Missing tested LUT operation");
          assert.equal(rows.filter(r=>r.kind===15).length,13);
          assert.doesNotMatch(c.report(d,false),/唯一候选 [1-9]| · (JPG|RAF) 候选/);
        }
      }
      console.log("PASS SIM",path.basename(root),slot,scenario,"events",d.count,"prior",
        Array.from(ss,s=>s.priorResult).join("/"),"gp",out.gp.candidates??"suspended");
    }
  }
}

async function tests(){
  let checks=0;
  async function test(name,fn){await fn();console.log("PASS",++checks,name)}
  const load=(...files)=>c.load(files);
  const brief=(d,ok=true)=>c.inspect(d,d.groups[0],ok);
  const start=[[10,1],[10,14]];
  const first=(...events)=>page({body:[...start,...events]});
  await test("0.14.00 capture type and applied strength",async()=>{
    for(let i=0;i<=4;i++){
      const d=await load(first([11,5,4,0x82f00+i],[12,5,8,0x82f00+i],[13,11,7,1+i%3],[14,11,8,50+25*i]));
      const [req,actual,pair,level]=d.groups[0].rows.slice(-4);
      assert.ok(!d.bad&&req.ok&&actual.ok&&pair.ok&&level.ok);
      assert.ok(req.desc.includes("请求")&&actual.desc.includes("实际应用")&&pair.desc.includes("→"));
      assert.ok(level.desc.includes((50+25*i)+"%")&&c.report(d,true).includes(level.desc));
    }
    for(const invalid of [[11,7,0],[11,7,4],[11,8,49],[11,8,105],[11,8,151]]){
      const d=await load(first([11,...invalid]));
      assert.ok(!d.groups[0].rows.at(-1).ok);
    }
  });
  await test("0.13.00 strength and capture filtering",async()=>{
    for(let code=1;code<=18;code++){
      const value=code%5;
      const d=await load(first([11,5,8,0x82f00+value],[12,11,6,code]));
      assert.ok(!d.incomplete&&!d.bad);
      const [level,reason]=d.groups[0].rows.slice(-2);
      assert.ok(level.ok&&level.desc.includes((50+25*value)+"%"));
      assert.ok(reason.ok&&reason.desc.includes("WHY"+String(code).padStart(2,"0")));
      assert.ok(c.report(d,true).includes(reason.desc));
    }
    for(const invalid of [[11,6,0],[11,6,19],[5,8,0x82f05]]){
      const d=await load(first([11,...invalid]));
      assert.ok(!d.groups[0].rows.at(-1).ok);
    }
  });
  const next=(result,old=1,id=2)=>page({id,body:[[5,1],[5,14,old,result],[6,2]]});
  const report=d=>c.report(d,true);
  await test("shipped HTML is local and self-contained",()=>{
    assert.doesNotMatch(html,/https?:\/\/|\bfetch\s*\(|XMLHttpRequest|WebSocket|localStorage|sessionStorage|indexedDB|innerHTML|<script[^>]+src=|@@/i);
    assert.match(html,/connect-src 'none'/);
    const header=fs.readFileSync(path.join(bb,"gfxp_blackbox.h"),"utf8");
    assert.ok(header.includes('"'+c.HEADER+'\\r\\n"'));
    assert.match(header,/GFXP_BB_VIDEO\s*=\s*17\b/);
    assert.equal(c.VERSION,"0.09.00");assert.equal(c.VIEWER,"1.04.02");
    assert.ok(html.includes("<title>黑匣子 · GFX PRO "+c.VIEWER+"</title>"));
    assert.ok(html.includes('class="version">查看器 '+c.VIEWER+"</span>"));
    assert.equal(c.PHOTO.split(",").length,16);
  });
  await test("0.26.02 continues GFXBOX, separates Y01 and SKY BLOCKS",async()=>{
    const first=page({body:[...start,[11,5,8,0x7d90d]],change:t=>t.replaceAll("0.09.00","0.26.01")});
    const second=page({id:2,s:2,body:[[5,1],[5,14,1,1],[6,5,8,0x7d925],[7,7,5,37]],
      change:t=>t.replaceAll("0.09.00","0.26.02")});
    const data=await load(first,second);
    assert.equal(data.groups.length,2);
    assert.match(data.groups.find(g=>g.id===1).rows.at(-1).desc,/Y01/);
    assert.match(data.groups.find(g=>g.id===2).rows.at(-1).desc,/Y25 SKY BLOCKS/);
    assert.match(c.report(data,true),/0.26.02/);
  });
  const boxPage=(version,events,opts={})=>page({body:[...start,...events],...opts,
    change:t=>t.replaceAll(c.VERSION,version)});
  const latest="0.26.03";
  await test("0.26.03 WALL01..15, all 270 preferences and menu/refresh domains",async()=>{
    const seen=new Set();
    for(let slot=1;slot<=15;slot++)for(let motion=0;motion<6;motion++)for(let mode=0;mode<3;mode++){
      const value=slot<=6?1+mode+3*(slot-1)+18*motion:109+mode+3*(slot-7)+27*motion;
      const events=[[11,5,9,value],[12,5,10,value],[13,18,10,value],[14,5,8,0x83000+slot-1]];
      if(mode)events.push([15,18,7,4*(slot-1)+mode]);
      const d=await load(boxPage(latest,events));
      assert.ok(!d.incomplete && !d.bad && d.groups[0].rows.every(r=>r.ok),String(value));
      const text=d.groups[0].rows.slice(2).map(r=>r.desc);
      const wallpaper="WALL"+String(slot).padStart(2,"0")+(slot>=7&&slot<=9?" 玲音":"");
      const desc=wallpaper+" · "+["关","正片","反相"][mode]+" · 运动 "+motion;
      for(const [i,name] of ["壁纸偏好","确认壁纸","恢复壁纸偏好"].entries())
        assert.equal(text[i],name+" · "+desc);
      assert.equal(text[3],"壁纸库 · "+wallpaper);
      if(mode)assert.equal(text[4],"肩屏普通刷新返回零 · "+wallpaper+" · "+["","正片","反相"][mode]+"，实际显示待核");
      seen.add(value);
    }
    assert.equal(seen.size,270);
    for(const version of ["0.26.01","0.26.02",latest]){
      const old=version!==latest,top=old?108:270,size=old?6:15;
      for(const [k,a] of [[5,9],[5,10],[18,10]])for(const value of [0,1,108,109,top,top+1,4294967295]){
        const d=await load(boxPage(version,[[12,k,a,value]]));
        assert.equal(d.groups[0].rows.at(-1).ok,value>=1&&value<=top,[version,k,a,value].join("/"));
      }
      for(let b=0;b<=63;b++){
        const d=await load(boxPage(version,[[12,18,7,b],[13,5,8,0x83000+b]]));
        const [refresh,menu]=d.groups[0].rows.slice(-2);
        assert.equal(refresh.ok,b<4*size&&[1,2].includes(b%4));
        assert.equal(menu.ok,b<size);
      }
      const bad=await load(boxPage(version,[[14,5,8,0x83106],[15,5,8,0x83205],[16,5,8,0x83504],[17,5,4,0x83006]]));
      assert.ok(bad.groups[0].rows.slice(-4).every(r=>!r.ok));
    }
  });
  await test("0.26.03 VIDEO 17/16 is a first-column request only, existing UI and service codes remain separate",async()=>{
    for(const version of [c.VERSION,"0.26.01","0.26.02",latest]){
      for(let b=0;b<=6;b++){
        const data=await load(boxPage(version,[[11,17,16,b]]));
        const r=data.groups[0].rows.at(-1),valid=version===latest&&b<=5;
        assert.equal(r.ok,valid);
        assert.equal(Boolean(c.video(16,b,version)),valid);
        if(!valid)continue;
        const ui=rendered(data),info=summary(data).sessions[0];
        assert.equal(ui.timeline.at(-1),"摄像模式请求");
        assert.equal(info.actionLabel,"摄像模式请求");
        assert.equal(ui.warnings.at(-1),false);
        assert.ok(!c.videoRefusal(r));
        for(const text of [ui.details.at(-1),info.observed,report(data)]){
          assert.ok(text.includes("行号 "+b+"（"+(b<4?"原厂":b===4?"OG10":"OG12")+"）"));
          assert.match(text,/实际选择和起录待核/);
          assert.doesNotMatch(text,/已选中|已起录|放行|拒绝|已生效/);
        }
      }
      for(const b of [-1,6,1.5,null,"1",65536,4294967295])assert.equal(c.video(16,b,version),null);
      for(const b of [0,1,2,3]){
        const d=await load(boxPage(version,[[11,17,8,b],[12,17,9,b]]));
        for(const r of d.groups[0].rows.slice(-2)){
          assert.equal(r.ok,b<=2);
          if(r.ok)assert.equal(c.eventLabel(r),"普通录像请求");
        }
      }
    }
    const before=await load(boxPage(latest,[[11,17,8,1],[12,17,16,4],[13,5,2]]));
    assert.match(brief(before).observed,/OG10.*提交后未见新的起录请求判断/);
    assert.doesNotMatch(brief(before).observed,/混合表|普通录像请求/);
    const after=await load(boxPage(latest,[[11,17,16,5],[12,17,8,1],[13,5,2]]));
    assert.match(brief(after).observed,/OG12.*普通录像请求.*混合表/);
  });
  await test("mixed 0.26.01..03 GFXBOX, same-session rejection and Studio JSON adapter",async()=>{
    const files=[boxPage("0.26.01",[[12,5,8,0x7d90d]]),
      boxPage("0.26.02",[],{id:2,body:[[10,1],[10,14,1,1],[12,5,8,0x7d925]]}),
      boxPage(latest,[],{id:3,body:[[10,1],[10,14,2,1],[12,5,9,270],[13,18,7,58],[14,17,16,4],[15,7,5,37]]})];
    const data=await load(...files);
    assert.ok(!data.incomplete&&!data.mixed&&data.groups.length===3);
    assert.match(report(data),/WALL15/);
    const input=await Promise.all(files.map(async f=>[f.name,Buffer.from(await f.slice(0,f.size).arrayBuffer()).toString("ascii")]));
    const result=require("node:child_process").execFileSync(process.execPath,[path.join(here,"events.cjs")],
      {input:JSON.stringify(input),encoding:"utf8"});
    const rows=JSON.parse(result);
    assert.deepEqual([...new Set(rows.map(r=>r.version))].sort(),["0.26.01","0.26.02",latest]);
    assert.ok(rows.every(r=>!r.partial));
    assert.match(rows.find(r=>r.version===latest&&r.kind==="摄像模式请求").reason,/OG10.*起录待核/);
    assert.ok(rows.some(r=>r.version===latest&&r.reason.includes("WALL15")));
    for(const v of ["0.26.02",latest]){
      const d=await load(boxPage(v,[[11,7,5,13],[12,6,2,37]]));
      assert.ok(!d.groups[0].rows[2].ok);
      assert.match(d.groups[0].rows[3].desc,/Y25 SKY BLOCKS/);
    }
    const same=await load(files[1],boxPage(latest,[],{id:3,s:2,seq:4,body:[[13,17,16,4]]}));
    assert.ok(same.incomplete && !same.groups.length);
    const old=await load(files[2],page());
    assert.ok(old.incomplete && !old.groups.length);
  });
  await test("0.26.01 boot, touch, preferences, format isolation",async()=>{
    const convert=t=>t.replaceAll("0.09.00","0.26.01");
    const candidate=page({body:[...start,[11,5,9,2],[12,12,26,1],[51,12,26,2],
      [52,5,8,0x80d03],[53,19,3,1],[54,8,2,10]],change:convert});
    const d=await load(candidate);
    assert.ok(!d.bad && !d.incomplete && d.groups[0].rows.every(r=>r.ok));
    assert.match(brief(d).observed,/390 毫秒/);
    assert.match(c.report(d,true),/WALL01/);
    assert.match(c.report(d,true),/DIRECT/);
    assert.match(c.report(d,true),/T10/);
    assert.match(rendered(d).details.join(" "),/按下时条件通过/);
    const mixed=await load(candidate,page({id:2,body:[[80,1],[80,14,1,1]]}));
    assert.ok(mixed.incomplete && mixed.groups.length===0);
    const invalid=await load(page({change:t=>t.replace("0.09.00","0.26.01")}));
    assert.equal(invalid.groups.length,0);
    const blocked=await load(page({body:[...start,[12,19,3,14]],change:convert}));
    assert.match(blocked.groups[0].rows.at(-1).desc,/非 AF-S/);
    const choices=await load(page({body:[...start,[12,5,5,0x80d03],[13,5,8,0x83005],[14,5,8,0x83503],[15,5,8,0x7d933]],change:convert}));
    assert.ok(choices.groups[0].rows.every(r=>r.ok));
    assert.match(c.report(choices,true),/WALL06/);
    assert.match(c.report(choices,true),/Y39/);
  });
  await test("empty folder, ignored markers, unrelated and nested files not opened",async()=>{
    const no=name=>({name,get size(){throw Error("unrelated file touched")}});
    const d=await load(no("ENABLE.TXT"),no("BLACKBOX.TXT"),no("DSCF0001.JPG"),no("DCIM.RAF"));
    assert.equal(d.ignored,4);assert.equal(d.imported,0);assert.equal(d.groups.length,0);
    const files=["GFXLOG/BB000001.CSV","GFXLOG/old/BB000001.CSV"].map(webkitRelativePath=>({...page(),webkitRelativePath}));
    assert.equal((await c.load(files,{folder:true})).groups.length,1);
  });
  await test("demo uses production CSV rules; independent GP 0.08.00 sample",async()=>{
    const d=await c.load(c.example());assert.equal(d.count,24);assert.equal(d.groups.length,4);
    assert.equal(d.gp.match,1);assert.ok(!d.incomplete);
    d.demo=true;
    assert.equal(d.groups[0].last.kind,13);assert.equal(d.groups[0].action.kind,11);
    assert.equal(brief(d).state,"仅见活动");assert.match(report(d),/退出阶段仅作说明/);
    assert.match(report(d),/最近可信操作　保存通知 · 保存返回成功 · JPG · 00:00:06.10/);
    assert.match(report(d),/最后可信事件　空闲心跳 · 00:02:06.10/);
    assert.equal(c.inspect(d,d.groups[3],true).state,"已到退出阶段");
    assert.match(report(d),/上次未见正常结束，原因未知/);
    const gp=input("GP000001.CSV",fs.readFileSync(path.join(pro,"capturelog/writer/sample/GP000001.CSV")));
    const legacy=await load(gp);
    assert.equal(legacy.gp.SIM,4);assert.equal(legacy.groups.length,0);
  });
  await test("field gaps: marker names, no BB, early only and photo route B",async()=>{
    const marker={name:"ENABLE.TXT",get size(){throw Error("marker content must not be inspected")}};
    const none=await load(marker);
    assert.equal(none.count,0);assert.equal(none.groups.length,0);
    assert.match(report(none),/ENABLE\.TXT/);assert.match(report(none),/0.08.00 只支持 GP/);
    assert.match(report(none),/启动即黑屏/);assert.doesNotMatch(report(none),/死机|关机请求已确认|启动失败/);
    const early=await load(first([20,2]));
    assert.match(report(early),/未见后续操作证据/);assert.match(report(early),/若本次没有新文件/);
    const gp=c.mock("GP000001.CSV",c.PHOTO+"\r\n0.08.00,SIM,1,0,610,100,41,JPG,B,6,SD,0,0,0,DSCF0041.JPG,0\r\n");
    const only=await load(marker,gp);
    assert.match(report(only),/日志目标均为逻辑卡 A/);assert.match(report(only),/照片路由为卡 B 的记录 1 行/);
    assert.doesNotMatch(report(only),/DSCF|GP00000|互证/);
    const evidence=await load(gp,first([610,15,1]),c.mock("GP000001 (1).CSV",""));
    assert.ok(evidence.gp.bad);assert.doesNotMatch(report(evidence),/JPG 候选/);
  });
  await test("field gaps: UI selection, unobserved processing and video",async()=>{
    const cine=[20,5,5,0x7d906],hdf=[22,5,8,0x80e02],video=[23,5,8,0x81f01];
    let d=await load(first(cine,hdf,video,[24,9,1]));
    assert.match(report(d),/未见取景路由/);assert.match(report(d),/未见 HDF 处理记录/);
    assert.match(report(d),/录像启动结果、实录画幅及帧率选项未记录/);assert.match(report(d),/未见文件提交/);
    d=await load(first(cine,hdf,[24,6,5,0],[25,6,4,2],[26,10,1,2]));
    assert.match(report(d),/取景路由为「原路径」/);assert.match(report(d),/静态路由为「内部模式 2」/);
    assert.match(report(d),/未见后续返回记录/);assert.doesNotMatch(report(d),/应用成功|处理成功/);
    d=await load(first(cine,[22,5,7,2]));
    assert.match(report(d),/取消恢复/);assert.doesNotMatch(report(d),/未见取景路由/);
    d=await load(first(cine,[22,5,7,2,1]));
    assert.equal(brief(d).observed,"");assert.ok(d.incomplete);
  });
  await test("0.15.01 ID4 and ID5 distinguish each of seven table sources in UI and TXT",async()=>{
    const sources=["旧缓存 RA","旧缓存 FC","旧缓存 W+","卡表","新发布路径 RA","新发布路径 FC","新发布路径 W+"];
    for(const [a,id,label] of [[8,"ID4","共享表"],[9,"ID5","监看表"]])for(const [i,src] of sources.entries()){
      const ev=[20,6,a,i+1],desc=id+" 已返回表指针 · "+src;
      for(const events of [[ev],[ev,[6030,13]]]){
        const d=await load(first(...events)),ui=rendered(d),idle=events.length===2;
        assert.ok(!d.incomplete);assert.equal(ui.stage,label+" · "+desc);
        assert.equal(ui.timeline[2],label);assert.ok(ui.last.startsWith("末条可信事件 "+(idle?"空闲心跳":label)));
        const cmd=summary(d).sessions[0];
        assert.equal(cmd.actionText,desc);assert.equal(cmd.actionLabel,label);
        assert.equal(cmd.stageLabel,label);assert.equal(cmd.lastLabel,idle?"空闲心跳":label);
        assert.ok(ui.observed.includes(label+" "+desc));assert.match(ui.observed,/预览和成片效果待核/);
        for(const confirmed of [false,true]){
          const txt=c.report(d,confirmed);
          assert.ok(txt.includes((idle?"最近可信操作":"最后可信阶段")+"　"+ui.stage));
          assert.ok(txt.includes("#3 "+c.time(20)+" "+ui.stage));
          assert.doesNotMatch(txt,/内部模式|读取返回成功|发布 SD 表|已生效|成片成功|成像成功|写入 JPEG/);
        }
      }
    }
  });
  await test("0.15.01 pointer results stay separate from routes and prior selections",async()=>{
    const ra=[11,6,3,32],shared=[20,6,8,5],monitor=[21,6,9,5];
    const only=await load(first(ra,shared,monitor,[22,9,1],[23,9,3]));
    assert.ok(!only.incomplete);
    const text=brief(only).observed;
    assert.match(text,/未见取景路由/);assert.match(text,/共享表 ID4 .*新发布路径 RA/);
    assert.match(text,/监看表 ID5 .*新发布路径 RA/);assert.doesNotMatch(text,/内部模式/);
    const routed=await load(first(ra,[13,6,5,4],[19,6,4,4],shared,monitor,[31,11,5,1]));
    assert.ok(!routed.incomplete);
    assert.match(brief(routed).observed,/取景路由为「内部模式 4」，静态路由为「内部模式 4」/);
    assert.match(brief(routed).observed,/已返回表指针/);
    for(const reset of [[22,6,3,33],[22,6,3,0],[22,5,7,1],[22,5,8,0x7d905]]){
      const d=await load(first(ra,shared,monitor,reset,[53,6,8,6]));
      assert.ok(!d.incomplete);assert.match(brief(d).observed,/新发布路径 FC/);
      assert.doesNotMatch(brief(d).observed,/新发布路径 RA|监看表/);
      assert.match(report(d),/新发布路径 RA/);
    }
  });
  await test("0.15.01 2880 entry and exit are selections, independent of frame-rate and REC",async()=>{
    for(let b=0;b<=65535;b++)assert.equal(Boolean(c.video(7,b)),b===0||b===1);
    for(const b of [-1,0.5,65536,"0",null])assert.equal(c.video(7,b),null);
    const menu=[12,5,8,0x81f01],open=[20,17,7,1],close=[30,17,7,0],beat=[6030,13];
    for(const ev of [open,close])for(const events of [[menu,ev],[menu,ev,beat]]){
      const d=await load(first(...events)),ui=rendered(d),idle=events.at(-1)===beat;
      const phase=(ev===open?"进入":"退出")+" 2880×2160 选择状态";
      const cmd=summary(d).sessions[0];
      assert.equal(cmd.actionText,phase);assert.equal(cmd.actionLabel,"画幅选择");
      assert.equal(cmd.stageLabel,"画幅选择");assert.equal(cmd.lastLabel,idle?"空闲心跳":"画幅选择");
      assert.ok(!d.incomplete);assert.equal(ui.stage,"画幅选择 · "+phase);
      assert.equal(ui.timeline[3],"画幅选择");assert.ok(ui.observed.includes(phase));
      assert.match(ui.last,idle?/^末条可信事件 空闲心跳/:/^末条可信事件 画幅选择/);
      assert.match(ui.observed,/未见新的起录请求记录/);
      for(const confirmed of [false,true]){
        const txt=c.report(d,confirmed);
        assert.ok(txt.includes("#4 "+c.time(ev[0])+" "+ui.stage));
        assert.doesNotMatch(txt,/录像请求|帧率设置|转交机身|拒绝|已起录|已停录|已开始录像|录制成功/);
      }
    }
    const after=await load(first(open,[21,17,5,272],[22,17,6,272],[23,17,2,9375],close,beat));
    assert.deepEqual(rendered(after).timeline.slice(2),["画幅选择","帧率设置","帧率设置","录像请求","画幅选择","空闲心跳"]);
    assert.match(brief(after).observed,/退出 2880.*未见新的起录请求记录/);
    assert.doesNotMatch(brief(after).observed,/最近录像请求|转交机身|帧率差异/);
    const before=await load(first(menu,open,[21,17,1,279],[25,9,1],[26,9,3]));
    assert.match(brief(before).observed,/进入 2880.*最近录像请求.*界面 UI 拒绝/);
    assert.doesNotMatch(brief(before).observed,/未见新的起录请求记录/);
    const legacy=await load(first(menu,[15,5,2],[16,9,1],[17,9,3]));
    assert.match(report(legacy),/画幅菜单操作可见/);assert.doesNotMatch(report(legacy),/2880×2160 选择状态/);
    const mixed=await load(first([11,6,3,32],[12,6,8,5],[13,6,9,5],[14,17,2,9375]),
      page({id:2,s:1,seq:7,body:[close,beat]}));
    assert.ok(!mixed.incomplete);assert.equal(brief(mixed,false).observed,"");
    assert.match(brief(mixed,true).observed,/共享表 ID4.*监看表 ID5.*退出 2880.*未见新的起录请求记录/);
    assert.doesNotMatch(brief(mixed,true).observed,/最近录像请求|转交机身/);
  });
  await test("0.15.01 adjacent invalid codes cannot support a result, exit or PRIOR",async()=>{
    const bad=[[6,7,5],[6,8,0],[6,8,8],[6,9,0],[6,9,8],[6,9,4294967295],[6,10,1],
      [17,6,0],[17,6,1],[17,7,2],[17,7,272],[17,7,9375],[17,7,65535],[17,8,3],[17,9,3]];
    for(const ev of bad){
      const d=await load(first([20,...ev],[25,4,2]),next(3)),s=d.groups[1];
      assert.ok(d.incomplete,ev.join("/"));assert.ok(!s.rows[2].ok);
      assert.equal(s.rows[2].desc,"参数未知");assert.notEqual(s.stage?.kind,4);
      assert.equal(c.inspect(d,s,true).observed,"");
      assert.doesNotMatch(report(d),/已到退出阶段|互证|已返回表指针|2880×2160 选择状态|已起录/);
    }
  });
  await test("0.15.02 CUSTOM shortcuts and historical still/movie film groups",async()=>{
    for(const [i,film] of ["RA","FC","W+"].entries())for(const a of [3,4,5,6]){
      const d=await load(first([20,5,a,0x45120+i],[21,5,a,0x45420+i],[22,5,a,0x7d991+i]));
      assert.ok(!d.incomplete);
      const ui=rendered(d),stage=["打开列表","试选","OK 存储请求","RIGHT 存储请求"][a-3];
      assert.deepEqual(ui.timeline.slice(2),["菜单","菜单","菜单"]);
      for(const [n,group] of ["静态胶片","电影胶片","CUSTOM 快捷项"].entries()){
        const text=ui.details[2+n];
        assert.ok(text.startsWith(group+" · "+stage));
        assert.ok(text.includes(film)&&report(d).includes(text));
        assert.ok(text.includes(["0x451 / 0x2","0x454 / 0x2","0x7D9 / 0x9"][n]+(n<2?i:i+1)));
        assert.equal(text.includes("快捷项"),n===2);
      }
      assert.doesNotMatch(report(d),/读表成功|返回表指针|发布 SD 表|已生效/);
    }
  });
  await test("0.15.02 SD table keys 10 to 12 are distinct from successful pointer returns",async()=>{
    for(const [i,name] of ["RA.CUB","FC.CUB","WPLUS.CUB"].entries()){
      const key=i+10,desc="SD 表 "+key+" · "+["RA","FC","W+"][i]+" · LUTS/"+name;
      const d=await load(first([11,7,1,key],[12,7,2,key],[13,7,5,key],[14,6,2,key],[15,6,8,4],[16,6,9,4]));
      assert.ok(!d.incomplete);
      const ui=rendered(d);
      assert.deepEqual(ui.details.slice(2,6),["请求读表","读取返回成功","发布 SD 表","CUSTOM"].map(t=>t+" · "+desc));
      assert.deepEqual(ui.details.slice(6),["ID4 已返回表指针 · 卡表","ID5 已返回表指针 · 卡表"]);
      assert.ok(ui.observed.includes("发布 SD 表 · "+desc));assert.ok(report(d).includes(desc));
      assert.doesNotMatch(report(d),/成片成功|已生效|写入 JPEG|返回表指针 · (RA|FC|W\+|SD 表)/);
      const fail=await load(first([15,7,1,key],[16,7,3,key],[6050,13]));
      assert.ok(!fail.incomplete);const failed=rendered(fail);
      assert.equal(failed.stage,"LUT 读表 · 读取返回失败 · "+desc);assert.equal(failed.warnings[3],true);
      assert.ok(failed.observed.includes("读取返回失败 · "+desc));
      assert.doesNotMatch(report(fail),/返回表指针|读取返回成功|发布 SD 表/);
    }
  });
  await test("0.15.02 ordinary recording decisions from UI and service are not REC evidence",async()=>{
    for(const [a,who] of [[8,"界面 UI"],[9,"录制服务"]]){
      for(let b=0;b<=65535;b++)assert.equal(Boolean(c.video(a,b)),b<=2);
      for(const b of [-1,0.5,65536,null,"0"])assert.equal(c.video(a,b),null);
      for(const b of [0,1,2])for(const idle of [false,true]){
        const d=await load(first([20,17,a,b],...(idle?[[6100,13]]:[])));
        assert.ok(!d.incomplete);const ui=rendered(d),cmd=summary(d).sessions[0];
        const why=["放行 · 调用原厂录像逻辑，起录结果未知","拒绝 · 混合表","拒绝 · 其他非 4:3 状态不一致"][b];
        assert.equal(ui.stage,"普通录像请求 · "+who+" "+why);
        assert.equal(ui.timeline[2],"普通录像请求");assert.equal(ui.warnings[2],b!==0);
        assert.equal(cmd.actionLabel,"普通录像请求");assert.equal(cmd.actionText,who+" "+why);
        assert.equal(cmd.stageLabel,"普通录像请求");assert.equal(cmd.lastLabel,idle?"空闲心跳":"普通录像请求");
        assert.match(ui.observed,/未记录具体画幅/);
        for(const confirmed of [false,true]){
          const txt=c.report(d,confirmed);
          assert.ok(txt.includes("#3 "+c.time(20)+" "+ui.stage));
          assert.doesNotMatch(txt,/2880|4K|帧率设置|已起录|已开始录像|录制成功|已生成|拒绝 · 帧率/);
        }
      }
    }
  });
  await test("0.15.02 ordinary and 2880 requests respect the latest size change and preserve both decisions",async()=>{
    const d=await load(first([15,17,7,0],[18,17,8,0],[20,17,9,1],[21,9,1],[25,9,3]));
    assert.ok(!d.incomplete);const ui=rendered(d);
    assert.deepEqual(ui.timeline.slice(2,5),["画幅选择","普通录像请求","普通录像请求"]);
    assert.deepEqual(ui.warnings.slice(2,5),[false,false,true]);
    assert.match(ui.observed,/退出 2880.*最近普通录像请求.*录制服务 拒绝 · 混合表/);
    assert.doesNotMatch(ui.observed,/未见新的起录请求|本条为 2880 请求/);
    const after=await load(first([16,17,8,2],[17,17,7,1],[20,9,1]));
    assert.match(brief(after).observed,/进入 2880.*未见新的起录请求/);
    assert.doesNotMatch(brief(after).observed,/普通录像/);
    const gate=await load(first([16,17,9,0],[17,17,7,1],[18,17,2,9375],[20,9,1]));
    assert.match(brief(gate).observed,/最近录像请求.*转交机身.*起录结果未知/);
    assert.doesNotMatch(brief(gate).observed,/普通录像/);
  });
  await test("0.15.02 UI/service returns indicate zero or nonzero only, including standalone and interleaved observations",async()=>{
    for(const [a,who] of [[10,"界面 UI"],[11,"录制服务"]]){
      for(let b=0;b<=65535;b++)assert.equal(Boolean(c.video(a,b)),b<=1);
      for(const b of [-1,0.5,65536,null,"0"])assert.equal(c.video(a,b),null);
      for(const b of [0,1]){
        const desc=who+" 原调用已返回 · 返回值"+(b?"非零":"为零")+"，起录结果未知";
        for(const prefix of [[],[[15,17,a-2,0]],[[15,17,a===10?2:4,9375]]]){
          const d=await load(first(...prefix,[20,17,a,b],[6050,13]));
          assert.ok(!d.incomplete);const ui=rendered(d);
          assert.equal(ui.stage,"原厂调用返回 · "+desc);
          assert.equal(ui.timeline.at(-2),"原厂调用返回");assert.equal(ui.warnings.at(-2),false);
          assert.equal(summary(d).sessions[0].actionText,desc);
          assert.ok(ui.observed.includes(desc));assert.ok(report(d).includes(ui.stage));
          assert.doesNotMatch(report(d),/调用成功|调用失败|录制成功|录制失败|已起录|已停录|卡死|无响应/);
          if(!prefix.length)assert.doesNotMatch(report(d),/普通录像请求|转交机身|2880|4K/);
        }
      }
    }
    const events=[[20,17,8,0],[21,17,9,0],[21,17,11,1],[21,17,10,0],[25,9,3]];
    const d=await load(first(...events)),ui=rendered(d);
    assert.deepEqual(ui.timeline.slice(2,6),["普通录像请求","普通录像请求","原厂调用返回","原厂调用返回"]);
    assert.match(ui.details[4],/录制服务 原调用已返回 · 返回值非零/);
    assert.match(ui.details[5],/界面 UI 原调用已返回 · 返回值为零/);
    assert.doesNotMatch(report(d),/同一请求|已配对|已起录/);
    const blocked=await load(first(...events,[26,17,9,2]));
    assert.doesNotMatch(brief(blocked).observed,/最近原厂调用返回/);
    assert.match(rendered(blocked).stage,/录制服务 拒绝/);
  });
  await test("0.15.02 GP card table references, strength snapshots and unsupported combinations",async()=>{
    const photo=(id,source="SD",film=0)=>c.mock("GP000001.CSV",c.PHOTO+"\r\n0.08.00,SIM,1,0,55,100,41,JPG,A,"+
      id+","+source+","+film+",0,0,DSCF0041.JPG,0\r\n");
    for(const key of [10,11,12]){
      for(const pct of [50,75,100,125,150]){
        const d=await load(first([20,7,5,key],[21,6,2,key],[55,15,1],[55,11,8,pct]),photo(key));
        assert.equal(d.gp.bad,0);assert.equal(d.gp.match,1);
        assert.ok(report(d).includes("LUT 强度 · "+pct+"%"));assert.match(report(d),/仅为设置读数/);
        assert.match(report(d),/JPG 候选/);
      }
      for(const unknown of [photo(key,""),photo(key,"SD","")]){
        const d=await load(first([55,15,1]),unknown);
        assert.equal(d.gp.bad,0);assert.equal(d.gp.match,1);
        assert.doesNotMatch(report(d),/强度/);
      }
      for(const bad of [photo(key,"RAM"),photo(key,"OFF"),photo(key,"SD",32),photo(13)]){
        const d=await load(first([55,15,1]),bad);
        assert.equal(d.gp.match,0);assert.equal(d.gp.bad,1);
      }
    }
    for(const pct of [0,49,51,74,99,126,151]){
      const d=await load(first([55,15,1],[55,11,8,pct]),photo(10));
      assert.ok(d.incomplete);assert.doesNotMatch(report(d),/LUT 强度|JPG 候选/);
    }
  });
  await test("0.15.02 reject neighbouring codes, menu/internal key swaps and invalid RAM publication",async()=>{
    const bad=[[5,4,0x7d990],[5,4,0x7d994],[5,4,0x45191],[5,5,0x45492],[6,2,13],[6,2,35],
      [6,3,10],[6,8,10],[6,9,10],[7,4,10],[7,4,11],[7,4,12],[7,6,10],
      [17,8,3],[17,9,3],[17,8,9375],[17,9,65535],[17,10,2],[17,11,2],[17,12,0]];
    for(const key of [10,11,12]){
      for(const a of [3,4,5,6,8])bad.push([5,a,0x7d900+key]);
      for(const a of [1,2,7,8])bad.push([5,a,0x7d991+key-10]);
    }
    for(const a of [1,2,3,5])bad.push([7,a,13]);
    for(const ev of bad){
      const d=await load(first([11,...ev],[12,4,1]),next(3)),s=d.groups[1];
      assert.ok(d.incomplete,ev.join("/"));assert.ok(!s.rows[2].ok,ev.join("/"));
      assert.equal(s.rows[2].desc,"参数未知");assert.notEqual(s.stage?.kind,4);
      assert.equal(c.inspect(d,s,true).observed,"");
      assert.doesNotMatch(report(d),/已到退出阶段|互证|已返回表指针|调用原厂录像逻辑|快捷项|发布 RAM 表/);
    }
  });
  await test("idle tail separates actions from metadata, loss and late ACTIVE",async()=>{
    for(const events of [[],[[45,2]],[[50,15,1]]]){
      const d=await load(first(...events,[6050,13],[12050,13]));
      assert.equal(d.groups[0].action,null);assert.match(report(d),/最近可信操作　未见可信操作/);
    }
    const d=await load(first([20,10,1,1],[22,10,2,1],[44,2],[6050,13],[12050,13]));
    assert.equal(d.groups[0].last.kind,13);assert.equal(d.groups[0].action.kind,10);
    assert.match(report(d),/最近可信操作　照片处理 · HDF 返回 · 送达并恢复 · 00:00:00.22/);
    const bad=await load(first([20,9,1],[6050,13],[12050,13,0,0,3]));
    assert.ok(brief(bad).uncertain);assert.match(report(bad),/最近可信操作　快门 · 观察到半按屏/);
  });
  await test("only START and PRIOR; footer does not prove exit",async()=>{
    const d=await load(first());assert.equal(d.count,2);assert.equal(d.groups[0].stage.kind,1);
    assert.match(brief(d).prior,/首次可见/);assert.equal(brief(d).state,"仅见活动");
    assert.doesNotMatch(report(d),/已到退出阶段|死机|正常关机|成功断电/);
  });
  await test("PRIOR with and without corroborating old block",async()=>{
    for(const [kind,a,result,word] of [[2,0,1,"上次未见正常结束"],[3,1,2,"收到关机请求"],[4,2,3,"可见应用退出阶段"]]){
      const d=await load(next(result),first([20,kind,a]));
      assert.equal(d.groups.length,2);assert.ok(!d.incomplete);
      assert.ok(brief(d).prior.includes(word));
      assert.ok(!brief(d,false).prior.includes("互证"));
      assert.ok(!brief(await load(next(result))).prior.includes("互证"));
      const x=await load(next(4),first([20,kind,a]));
      assert.match(brief(x).previous,/未知/);assert.ok(x.incomplete);
    }
  });
  await test("PRIOR conflict, missing number, overlapping sessions and wrong origin",async()=>{
    for(const d of [await load(next(3),page()),await load(next(1,1,3),page()),
       await load(next(1),page({origin:"CAMERA"})),
       await load(first(),next(1),page({id:3,s:1,seq:3,body:[[180,2]]}))]){
      assert.ok(d.incomplete);assert.doesNotMatch(report(d),/互证|上次未见正常结束/);
    }
  });
  await test("request and exit checkpoint followed by activity",async()=>{
    for(const event of [[60,5,1],[60,9,2],[6030,13]]){
      for(const prior of [[30,3,1],[30,4,2]]){
        const d=await load(first(prior,event));
        assert.match(brief(d).state,/仍有活动/);assert.ok(d.incomplete);
      }
    }
    const d=await load(first([20,3,1],[30,4,1],[31,4,3]));
    assert.equal(brief(d).state,"已到退出阶段");assert.match(report(d),/返回非零/);
  });
  await test("incomplete footer or row can never confirm exit",async()=>{
    for(const change of [t=>t.slice(0,-1),t=>t.slice(0,t.lastIndexOf("0.09.00")),t=>t+"x",
        t=>t.replace(",16,0,0,",",16,0,1,"),t=>t.replace(",30,16,",",31,16,"),
        t=>t.replace(",16,0,0,0",",16,0,0,1"),t=>t.replace(",1,1,3,",",1,1,7,"),
        t=>t.replace(/\r\n/g,"\n"),t=>"\ufeff"+t,t=>t+"\r\n"]){
      const d=await load(page({body:[...start,[30,4,1]],change}));
      assert.ok(d.incomplete);assert.doesNotMatch(report(d),/已到退出阶段/);
      assert.ok(!d.groups[0]?.stage);
    }
  });
  await test("truncated next page preserves previous verified stage",async()=>{
    const d=await load(first([20,9,1]),page({id:2,s:1,seq:4,body:[[30,4,1]],change:t=>t.slice(0,-4)}));
    assert.equal(d.groups[0].stage.kind,9);assert.ok(brief(d).uncertain);
  });
  await test("name, header, sequence, block, count and START validation",async()=>{
    for(const f of [page({name:"BB000009.CSV"}),page({name:"BB001025.CSV"}),page({name:"GP000001.CSV"}),
       page({body:[[30,2]]}),page({body:[...start,[21,1]]}),page({count:9}),
       page({id:2,s:1,seq:1,body:[[10,1],[10,14]]}),
       page({body:[[10,1],[10,14,1,1]]}),page({seq:2}),
       page({change:t=>t.replace("0.09.00","0.08.00")}),page({change:t=>t.replace("SIM","UNKNOWN")}),
       page({change:t=>t.replace(",10,1,",",4294967296,1,")}),page({change:t=>t.replace(",10,1,",",010,1,")}),
       first([21,2,0,0,0,2]),first([21,2,0,0,0,6]),first([21,99]),first([21,15,0]),first([21,4,99])]){
      const d=await load(f);assert.ok(d.incomplete||d.gp.bad);assert.doesNotMatch(report(d),/已到退出阶段/);
    }
  });
  await test("no pooling duplicates, mixed sessions and sources",async()=>{
    const same=await load(page(),page());
    assert.ok(same.groups[0].ambiguous&&!same.groups[0].last);assert.ok(same.incomplete);
    const mix=await load(page(),page({origin:"CAMERA"}));
    assert.equal(mix.groups.length,2);assert.ok(mix.groups.every(s=>!s.last));
    const joined=await load(page({change:t=>t.replace("SIM","CAMERA")}));
    assert.ok(joined.bad&&!joined.groups.length);
  });
  await test("ticks, gaps, heartbeat, loss snapshots never summed",async()=>{
    const d=await load(first([4294967294,2],[5,9,1],[12,9,3]));
    assert.ok(d.incomplete);assert.equal(d.groups[0].rows[3].delta,null);
    const l=await load(first([20,9,1,0,2],[80,11,2,1,2],[6001,13,0,0,3]));
    assert.equal(l.groups[0].lost,3);assert.equal(l.groups[0].stage.kind,11);
    assert.equal(l.groups[0].last.kind,13);assert.equal(l.groups[0].last.delta,5921);
    const b=await load(first([6001,13],[6050,13]));assert.ok(b.incomplete);
    const n=await load(first([20,9,1,0,2],[21,9,3,0,1]));assert.ok(n.groups[0].ambiguous);
  });
  await test("GP_REF requires origin, exact tick, seq, uniqueness and confirmation",async()=>{
    const gp=(no,origin="SIM",seq=1,tick=90)=>c.mock("GP00000"+no+".CSV",c.PHOTO+"\r\n0.08.00,"+origin+","+seq+",0,"+tick+",100,41,JPG,A,6,SD,0,0,0,DSCF0041.JPG,0\r\n");
    const b=first([90,15,1]);
    let d=await load(b,gp(1));
    assert.match(report(d),/JPG 候选/);assert.doesNotMatch(c.report(d),/JPG 候选/);
    for(const bad of [gp(1,"CAMERA"),gp(1,"SIM",2),gp(1,"SIM",1,91)])assert.equal((await load(b,bad)).gp.match,0);
    d=await load(b,gp(1),gp(2));assert.equal(d.gp.conflict,1);assert.doesNotMatch(report(d),/JPG 候选/);
    d=await load(first([90,15,1],[90,15,1]),gp(1));assert.ok(d.gp.conflict);
    for(const seq of [1,2]){
      d=await load(first([90,15,seq],[100,15,1]),gp(1,"SIM",seq),gp(2,"SIM",1,100));
      assert.ok(d.gp.conflict);assert.equal(d.gp.match,0);assert.doesNotMatch(report(d),/JPG 候选/);
    }
    d=await load(b,gp(1),gp(1));assert.equal(d.gp.match,0);
    assert.equal((await load(gp(1))).count,0);
  });
  await test("signed tick ordering matches the writer; wrap remains readable",async()=>{
    for(const tick of [9,2147483658,4294967290]){
      const d=await load(first([tick,4,2]),next(3));
      assert.ok(d.incomplete);assert.notEqual(d.groups[1].stage.kind,4);
      assert.doesNotMatch(report(d),/已到退出阶段|互证/);
    }
    const d=await load(page({body:[[4294967290,1],[4294967290,14],[4294967294,3,1],[5,4,2]]}),next(3));
    assert.ok(!d.incomplete);assert.equal(d.groups[1].last.delta,7);
    assert.match(report(d),/计时回绕/);assert.match(report(d),/已到退出阶段/);assert.match(report(d),/互证/);
    const b=await load(page({body:[[4294960000,1],[4294960000,14],[4294967290,13]]}),
      page({id:2,s:1,seq:4,body:[[5994,13]]}));
    assert.ok(!b.incomplete);assert.equal(b.groups[0].last.delta,6000);
  });
  await test("every observer subtype is bounded; inconsistent tail is never a credible EXIT",async()=>{
    const invalid=[
      [2,1],[3,0],[4,4],[5,3,0],[5,4,0x7d903],[5,6,0x80e04],[5,8,0x81f02],[5,7,4],
      [6,1,1],[6,2,3],[6,2,37],[6,3,1],[6,4,7],[6,5,7],[6,6,0],[6,7,5],
      [7,1,0],[7,2,3],[7,3,36],[7,4,1],[7,4,9],[7,4,35],[7,5,0],
      [8,1,3],[8,2,0],[8,2,12],[9,1,1],[10,1,4],[10,2,8],[11,1,3],[12,5,4],[12,1,1]];
    const cases=invalid.map(ev=>[[20,...ev]]);
    cases.push([[20,15,1],[21,15,1]],[[20,13],[21,13]]);
    for(const body of cases)for(const claim of [3,4]){
      const d=await load(first(...body,[30,4,2]),next(claim));
      const older=d.groups[1];
      assert.ok(d.incomplete);assert.equal(older.out.state,4);assert.notEqual(older.stage?.kind,4);
      assert.equal(older.rows.at(-1).ok,false);assert.match(brief(d).previous,/未知/);
      assert.doesNotMatch(report(d),/已到退出阶段|互证|最后可信阶段　退出阶段/);
    }
    const valid=[
      [2,0,0],[3,1,0],[4,3,0],[5,4,0x45123],[5,5,0x45425],[5,6,0x7d909],[5,8,0x80f02],
      [6,1,34],[6,2,0],[6,2,9],[6,3,37],[6,4,6],[6,5,0],[6,6,1],[6,7,4],
      [7,1,35],[7,2,35],[7,3,35],[7,5,35],[7,4,4],[7,4,8],[7,1,2],[7,5,9],
      [8,1,0],[8,2,11],[9,4,0],[10,1,3],[10,2,7],[11,5,2],[12,5,4294967295],[12,1,0]];
    for(const ev of valid){
      const d=await load(first([20,...ev],[30,4,2]),next(3));
      assert.ok(!d.incomplete);assert.match(report(d),/互证/);
      if(ev[0]===7&&ev[2]===35)assert.match(report(d),/胶片 USER .CUBE/);
    }
  });
  await test("VIDEO all 4 x 65536 words against independently generated observation prefixes",()=>{
    const reject=new Set([0,1,2,3,4,5,6,7,7+5*16,7+6*16]),forward=new Set();
    for(let fps=1;fps<=4;fps++){
      let prefix=7+16*fps;
      for(const weight of [128,1024,8192]){
        for(let value=0;value<=6;value++)if(value!==fps)reject.add(prefix+value*weight);
        prefix+=fps*weight;
      }
      forward.add(prefix+8);
    }
    assert.equal(reject.size,82);assert.equal(forward.size,4);
    for(let a=1;a<=4;a++){
      const expected=a===2||a===4?forward:reject;
      for(let b=0;b<=65535;b++)assert.equal(Boolean(c.video(a,b)),expected.has(b),"VIDEO "+a+" "+b);
    }
  });
  await test("2880 rate repair is separate from REC",async()=>{
    const legal=new Set();
    for(let rec=1;rec<=4;rec++)for(let play=1;play<=4;play++)if(rec!==play)legal.add((rec<<4)|(play<<7));
    assert.equal(legal.size,12);
    for(const a of [5,6])for(let b=0;b<=65535;b++)assert.equal(Boolean(c.video(a,b)),legal.has(b));
    const mismatch=[20,17,5,272],returned=[30,17,6,272];
    for(const events of [[mismatch],[returned],[mismatch,returned],[mismatch,returned,[6030,13]]]){
      const data=await load(first(...events)),ui=rendered(data),idle=events.at(-1)[1]===13;
      assert.ok(!data.incomplete);
      assert.match(ui.stage,/^帧率设置 · .*23\.98 fps.*24 fps/);
      assert.match(ui.stage,events.at(-1)===mismatch?/录放帧率不一致/:/重提交已返回/);
      assert.match(ui.last,idle?/^末条可信事件 空闲心跳/:/^末条可信事件 帧率设置/);
      assert.deepEqual(ui.timeline.slice(2),events.map(e=>e[1]===13?"空闲心跳":"帧率设置"));
      assert.match(ui.observed,/尚未见新的起录请求记录/);
      for(const confirmed of [false,true]){
        const txt=c.report(data,confirmed);
        assert.ok(txt.includes((idle?"最近可信操作":"最后可信阶段")+"　"+ui.stage));
        assert.ok(txt.includes("最后可信事件　"+(idle?"空闲心跳":"帧率设置")));
        assert.equal((txt.match(/#\d+ \S+ 帧率设置 · /g)||[]).length,events.filter(e=>e[1]===17).length);
        assert.doesNotMatch(txt,/录像请求|转交机身|已起录|已开始录像|录制成功|已同步/);
      }
    }
    for(const [a,b] of [[1,279],[2,9375],[3,279],[4,18735]]){
      const data=await load(first(mismatch,returned,[40,17,a,b])),ui=rendered(data);
      assert.ok(!data.incomplete);
      assert.deepEqual(ui.timeline.slice(2),["帧率设置","帧率设置","录像请求"]);
      assert.match(ui.last,/^末条可信事件 录像请求/);
      assert.match(ui.stage,a%2?/^录像请求 · .*拒绝/:/^录像请求 · .*转交机身.*起录结果未知/);
      assert.ok(report(data).includes("最后可信阶段　"+ui.stage));
      assert.doesNotMatch(report(data),/尚未见新的起录请求记录|已起录|录制成功/);
    }
    const before=await load(first([15,17,2,9375],mismatch),page({id:2,s:1,seq:5,body:[returned]}));
    assert.ok(!before.incomplete);
    assert.equal(rendered(before).observed,"");
    assert.match(brief(before,true).observed,/尚未见新的起录请求记录/);
    assert.match(report(before),/尚未见新的起录请求记录/);
    assert.doesNotMatch(report(before),/最近录像请求/);
    const d=await load(first([20,17,5,272],[30,17,6,272]),next(1));
    assert.ok(!d.incomplete);
    assert.match(report(d),/重提交已返回/);
    assert.doesNotMatch(report(d),/转交机身|录像请求|录制成功/);
  });
  await test("VIDEO timeline, heartbeat, TXT, rejected and contradictory requests",async()=>{
    for(const a of [1,3]){
      for(const [b,why] of [[0,"帧率未读"],[5,"界面未确认为 4:3"],[7,"界面录制帧率未读或未知"],
          [87,"50 fps 超出"],[103,"59.94 fps 超出"],[279,"界面回放 24 fps 与界面录制 23.98 fps 不一致"],
          [2199,"运行录制 24 fps"],[17559,"运行回放 24 fps"]]){
        const d=await load(first([20,5,8,0x81f01],[30,17,a,b],[6030,13]));
        assert.ok(!d.incomplete);assert.equal(d.groups[0].action.kind,17);
        const text=report(d);assert.ok(text.includes(why));assert.match(text,/录像请求/);
        assert.ok(text.includes(a===1?"界面 UI 拒绝":"录制服务 拒绝"));
        assert.doesNotMatch(text,/已起录|已开始录像|录制成功/);
      }
    }
    for(const a of [2,4])for(const [b,fps] of [[9375,"23.98"],[18735,"24"],[28095,"25"],[37455,"29.97"]]){
      const d=await load(first([20,17,a,b]),next(1));
      assert.ok(!d.incomplete);assert.ok(report(d).includes("均为 "+fps+" fps"));
      assert.match(report(d),/转交机身.*起录结果未知/);
      assert.doesNotMatch(report(d),/已起录|已开始录像|录制成功/);
    }
    for(const [a,b] of [[0,1],[5,9375],[1,65536],[1,119],[3,9375],[1,9367],[2,0],[4,15],[3,23+1024],[3,16]]){
      const d=await load(first([20,17,a,b],[22,4,2]),next(3));
      assert.ok(d.incomplete);assert.notEqual(d.groups[1].stage.kind,4);
      assert.doesNotMatch(report(d),/已到退出阶段|互证|转交机身/);
    }
  });
  const movieWord=(base,gate,rec,play,mbps,out,sw=true)=>
    0x8000+0x4000*Number(sw)+4096*out+512*mbps+64*play+8*rec+4*Number(gate)+base;
  const movieSample=movieWord(2,true,1,2,4,1);
  await test("0.15.04 pre-record samples validate reserved rates, bitrates and switch-only state",async()=>{
    for(let a=12;a<=15;a++){
      for(let b=0;b<=65535;b++){
        const valid=b===16384||(b>=32768&&Math.floor(b/8)%8<7&&Math.floor(b/64)%8<7&&Math.floor(b/512)%8<5);
        assert.equal(Boolean(c.video(a,b)),valid,"movie word "+a+" "+b);
      }
      for(const b of [0,-1,65536,NaN,1.5,null,"16384"])assert.equal(c.video(a,b),null);
    }
    for(const a of [0,16,11.5,"12"])assert.equal(c.video(a,movieSample),null);
    for(const [a,b] of [[12,0x4001],[13,0x8038],[14,0x81c0],[15,0x8a00],[16,0xc000]]){
      const d=await load(first([50,17,a,b]));
      assert.ok(d.incomplete&&!d.groups[0].rows.at(-1).ok);
      assert.equal(brief(d).observed,"");
    }
  });
  await test("0.15.04 MOVIE switch, UI, 2880 flag, all rates, output and frame families decode independently",async()=>{
    for(const [i,label] of ["未知","FHD","UHD","DCI"].entries()){
      const b=movieWord(i,i>1,i+1,6-i,i+1,i,i!==0),txt=c.video(12,b);
      assert.ok(txt.includes("原画幅 "+label)&&txt.includes("2880 标记"+(i>1?"有效":"未置位")));
      assert.ok(txt.includes("录制 "+["23.98","24","25","29.97"][i]+" fps"));
      assert.ok(txt.includes("回放 "+["59.94","50","29.97","25"][i]+" fps"));
      assert.ok(txt.includes(["50","100","200","400"][i]+" Mbps"));
      assert.ok(txt.includes("输出 "+["未知","4K 转 FHD（原值 1）","原值 0","原值 3"][i]));
      assert.ok(txt.includes("MOVIE 开关"+(i?"开":"关")));
    }
    assert.match(c.video(13,0x8000),/录制 未知.*回放 未知.*标称码率 未知.*输出 未知/);
    assert.match(c.video(15,0x4000),/仅检测到 MOVIE 开关.*录像设置未知/);
    assert.doesNotMatch(c.video(15,0x4000),/fps|Mbps|2880|UHD/);
  });
  await test("0.15.04 pre-record samples visible in UI, CLI and TXT without manufacturing a REC decision",async()=>{
    const events=[[40,17,12,0x4000],[41,17,13,0x8000],[42,17,14,movieSample],[48,17,15,movieSample]];
    const d=await load(first(...events)),ui=rendered(d),cmd=summary(d,true).sessions[0];
    assert.deepEqual(ui.timeline.slice(2),["录像设置快照","S1 按下","S2 按下","录像屏出现"]);
    assert.ok(!ui.warnings.some(Boolean)&&!d.incomplete);
    assert.equal(cmd.actionLabel,"录像屏出现");assert.match(cmd.actionText,/原画幅 UHD/);
    for(const txt of [ui.observed,cmd.observed,report(d)]){
      assert.match(txt,/S2 按下 #5.*录制 23.98 fps.*回放 24 fps.*400 Mbps.*转 FHD/);
      assert.match(txt,/未见起录请求判断/);
      assert.doesNotMatch(txt,/已起录|录制成功|已生成|放行|拒绝|普通录像请求|原厂调用返回/);
    }
    const old=await load(first([40,17,7,1],[45,8,1,2]));
    assert.doesNotMatch(report(old),/录像设置快照|S1 按下|S2 按下|录像屏出现/);
  });
  await test("0.15.04 samples survive an old empty page without asserting a complete session or matching presses",async()=>{
    const start=first([30,17,12,movieSample],[31,17,13,movieSample],[32,17,14,movieSample],[33,17,9,1]);
    const more=page({id:2,s:1,seq:7,body:[[35,17,12,0x4000],[36,17,13,0x4000],
      [38,5,1],[39,5,2],[40,9,1],[41,9,3],[45,8,1,2],[47,8,1,0]]});
    const d=await load(start,more),partial=await load(start,more,c.mock("BB000003.CSV",""));
    assert.match(brief(d).observed,/录制服务 拒绝 · 混合表/);
    assert.ok(brief(partial).uncertain&&partial.incomplete);
    assert.match(brief(partial).observed,/记录待核对.*S2 按下 #5.*400 Mbps/);
    assert.doesNotMatch(brief(partial).observed,/未见起录请求判断|放行|拒绝|起录成功/);
    assert.match(report(partial),/S2 按下 #5.*400 Mbps/);
  });
  await test("0.15.04 GP skips and accepted type 0 JPEGs are independent of matching an on-disk GP file",async()=>{
    for(const why of [4,8,13,14]){
      const d=await load(first([50,11,7,1],[50,11,6,why]));
      assert.equal(d.gp.match,0);assert.equal(d.gp.unmatched,0);
      assert.match(rendered(d).details[2],/0 → 0/);
      assert.ok(report(d).includes("WHY"+String(why).padStart(2,"0")));
      assert.doesNotMatch(report(d),/照片保存失败|已入队|坏卡/);
    }
    const events=first([47,11,7,1],[50,11,2,1],[50,15,1],[50,11,8,100],[51,12,5,1]);
    const gp=c.mock("GP000001.CSV",c.PHOTO+"\r\n0.08.00,SIM,1,0,50,100,59,JPG,B,10,SD,0,0,0,_DSF0059.JPG,0\r\n");
    const d=await load(events,gp),missing=await load(events);
    assert.equal(d.gp.match,1);assert.equal(d.gp.B,1);assert.match(report(d),/JPG 候选/);
    assert.equal(missing.gp.unmatched,1);assert.doesNotMatch(report(missing),/JPG 候选/);
    const gap=await load(events,gp,c.mock("BB000002.CSV",""));
    assert.ok(brief(gap).uncertain);assert.match(brief(gap).observed,/0 → 0.*GP 入队引用 1 条/);
    assert.doesNotMatch(report(gap),/JPG 候选|唯一候选 1/);
  });
  await test("B ARM writer SIM pages through actual CLI adapter",async()=>{
    const sample=path.join(bb,"writer","sample");
    const d=await readBundle(sample),data=summary(d,true);
    assert.equal(data.partial,false);assert.equal(data.events,13);assert.equal(data.gp.sim,1);
    assert.equal(data.gp.candidates,1);assert.equal(summary(d).gp.candidates,null);
    assert.equal(data.sessions[0].priorBlock,2);assert.equal(data.sessions[0].priorResult,2);
    assert.equal(data.sessions[0].kind,2);assert.ok(data.sessions[0].delta>=6000);
    assert.equal(data.sessions[1].state,"收到关机请求");assert.match(report(d),/模拟器输出/);
    const run=require("node:child_process").execFileSync(process.execPath,[__filename,"--read",sample,"--complete"],{encoding:"utf8"});
    assert.equal(JSON.parse(run).sessions[0].session,3);
    assert.doesNotMatch(run,/DSCF|GP0000|BB0000|[A-Z]:\\/);
  });
  await test("summary bound and explicit current batch",async()=>{
    const files=[page()];
    for(let i=2;i<=1024;i++)files.push(next(1,i-1,i));
    const d=await c.load(files);
    const text=c.report(d,true,1023);
    assert.ok(!d.incomplete);assert.equal(d.groups.length,1024);
    assert.equal(text.match(/ · 1 块 \/ /g).length,32);
    assert.match(text,/其余 992 批/);assert.match(text,/S000001 · 仅见活动/);
    assert.match(text,/S001024 · 仅见活动/);assert.doesNotMatch(text,/S000500/);
  });
  await test("paths and unrecognized text never appear in reports",async()=>{
    const evil="<img onerror=PRIVATE>";
    const d=await load(c.mock("BB000001.CSV",evil),c.mock("PRIVATE.CSV",evil),...c.example());
    assert.doesNotMatch(report(d),/PRIVATE|onerror|DSCF|0041\.JPG|GP000001\.CSV|[A-Z]:\\/);
    d.simulated=true;assert.match(report(d),/模拟器输出/);
  });
  await test("read failure, empty data, size limit and cancellation",async()=>{
    const fail={name:"BB000004.CSV",size:1,slice(){throw Error("PRIVATE")}};
    const d=await load(fail,c.mock("BB000001.CSV",""),c.mock("BB000002.CSV","x".repeat(1025)),page({id:3}));
    assert.equal(d.bad,3);assert.doesNotMatch(report(d),/PRIVATE/);
    await assert.rejects(c.load([page()],{alive:()=>false}),c.Cancelled);
  });
  await test("empty CREATE gap, inclusive lower and upper bounds, continued evidence",async()=>{
    const first=page({body:[[10,1],[10,14]]});
    const hole=c.mock("BB000002.CSV","");
    const next=page({id:3,s:1,seq:3,body:[[25,17,8,0],[35,17,10,1]]});
    const d=await load(next,hole,first), g=d.groups[0];
    assert.equal(d.bad,1);assert.ok(d.partial&&d.incomplete);
    assert.ok(g.flags.some(t=>t.includes("空块前后事件序号连续")));
    assert.equal(g.ambiguous,false);assert.equal(g.last.seq,4);
    assert.equal(g.rows[2].delta,null);assert.equal(g.rows[3].delta,10);
    assert.ok(c.inspect(d,g,true).uncertain);
    for(const extra of [[],[hole,hole],[c.mock("GP000002.CSV","")],[c.mock("BB000002.CSV","x")]]){
      const missing=await load(first,...extra,next);
      assert.equal(missing.groups[0].ambiguous,true);
    }
    const two=await load(first,hole,c.mock("BB000003.CSV",""),page({id:4,s:1,seq:3,body:[[11,5,1]]}));
    assert.equal(two.groups[0].ambiguous,false);
    for(const n of [1,2,10]){
      const gap=await load(first,hole,page({id:3,s:1,seq:n,body:[[11,5,1]]}));
      assert.equal(gap.groups[0].ambiguous,true);
    }
  });
  await test("0.24.03 BB after 1341, interrupted preview, touch diagnostics and wall",async()=>{
    for (const id of [1342,9999]){
      for (let t=12;t<=23;t++){
        const f=page({id,body:[[7,1],[7,14,id-1,1],[7,18,1,2],[9,6,12,2042],[10,8,2,8],[10,8,3,t]]});
        const d=await load(f);
        assert.equal(d.bad,0);
        const rows=d.groups[0].rows;
        assert.equal(rows.length,6);
        assert.ok(rows[2].ok&&rows[2].kind===18);
        assert.ok(rows[3].ok&&rows[3].desc.includes("W+"));
        assert.ok(rows[5].ok&&rows[5].desc.startsWith("触拍 T"+t+" · "));
      }
    }
    for (const event of [[8,3,11],[8,3,24],[6,12,1994],[18,1,7],[18,10,109]]){
      const d=await load(first([20,...event]));
      assert.ok(!d.groups[0].rows.at(-1).ok);
    }
    const tooHigh=await load(page({id:10000}));
    assert.ok(!tooHigh.groups.length);
  });
  await test("1024 BB pages, 4 sessions, reverse file selection",async()=>{
    const files=[];
    for(let i=0;i<1024;i++){
      const s=1+Math.floor(i/256)*256,seq=(i%256)*8+1;
      const body=Array.from({length:8},(_,k)=>[seq+k,5,1]);
      if(seq===1)body.splice(0,2,[1,1],[1,14,s-1,s===1?0:1]);
      files.push(page({id:i+1,s,seq,body}));
    }
    const d=await c.load(files.reverse());
    assert.ok(!d.incomplete);assert.equal(d.groups.length,4);assert.equal(d.count,8192);
    assert.equal(d.groups[0].last.seq,2048);assert.ok(report(d).length<5000);
  });
  console.log("PASS",checks,"groups");
}

if(require.main===module)(async()=>{
  const [flag,dir,...args]=process.argv.slice(2);
  if(!flag)return tests();
  if(flag==="--samples"&&dir)return validateSamples(dir,args);
  if(flag!=="--read"||!dir)throw Error("Expected --read LOCAL_SIM_DIRECTORY [--complete]");
  const data=await readBundle(dir);
  console.log(JSON.stringify(summary(data,args.includes("--complete")),null,2));
  if(!data.groups.length)process.exitCode=2;
})().catch(e=>{console.error(e.stack);process.exitCode=1});
