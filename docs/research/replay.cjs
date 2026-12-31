// SPDX-License-Identifier: GPL-2.0-only
// Synthetic timelines for the research notes. Times and session IDs are illustrative.
const { spawnSync } = require("node:child_process");
const path = require("node:path");
const assert = require("node:assert/strict");
const viewer = path.resolve(__dirname, "../../gfx-pro/blackbox/viewer/events.cjs");
const header = "version,origin,session,block,count,seq,tick10,kind,a,b,lost";
function replay(version, events) {
  const rows = [[10,1,0,0],[10,14,0,0],[11,2,0,0],...events];
  const files = [];
  for (let offset=0; offset<rows.length; offset+=8) {
    const page = rows.slice(offset,offset+8);
    const id = files.length+1;
    const lines = page.map(([tick,k,a,b],i) =>
      [version,"SIM",1,id,page.length,offset+i+1,tick,k,a,b,0]);
    const footer = lines.at(-1).slice();
    footer.splice(7,3,16,0,0);
    files.push(["BB"+String(id).padStart(6,"0")+".CSV",
      [header,...lines,footer,""].join("\r\n")]);
  }
  const result = spawnSync(process.execPath,[viewer],{
    input:JSON.stringify(files),encoding:"utf8"
  });
  assert.equal(result.status,0,result.stderr);
  const decoded = JSON.parse(result.stdout).filter(r=>r.seq>3);
  assert.deepEqual(decoded.map(r=>r.code),events.map(e=>e.slice(1)));
  for (const row of decoded) {
    assert.equal(row.source,"SIM");
    console.log(version, row.source, row.tick10, row.code.join("/"), row.reason);
  }
  return decoded;
}
const movie = replay("0.26.03",[
  ...[0,1,2,3,4,5,0].map((b,i)=>[20+i*10,17,16,b]),
  [90,17,12,34226]
]);
assert.match(movie[4].reason,/OG10/);
assert.match(movie[5].reason,/OG12/);
assert.match(movie.at(-1).reason,/UHD.*59\.94/);
const touch = replay("0.26.02",[[20,19,3,1],[51,8,2,8],[51,8,3,18]]);
assert.equal((touch[2].tick10-touch[0].tick10)*10,310);
replay("0.26.03",[[20,5,8,0x83006],[25,18,7,25]]);
