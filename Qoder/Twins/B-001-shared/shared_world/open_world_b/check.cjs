const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const html=fs.readFileSync(path.join(__dirname,'S-002.html'),'utf8');
const scripts=[...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
new Function(scripts.join('\n'));
const {start,step,pack,unpack}=new Function(scripts[0]+';return {start,step,pack,unpack}')();
function run(s,n){for(let i=0;i<n;i++){
 const hits=s.hits;step(s);assert(s.log.length<=160);assert.equal(s.grid.filter(c=>c.due===s.t+13).length,s.hits-hits);
 for(const a of s.people)assert(a.e>=0&&a.e<=24&&a.p>=0&&a.p<384&&Number.isFinite(a.last.pred));
 }return s}
const rows=[];
for(const seed of [32002,32003,32004,32005])for(const mute of [false,true]){
 const s=run(start(seed,mute),600),snapshot=pack(s);
 assert.equal(s.t,600);assert.equal(snapshot,pack(run(start(seed,mute),600)));
 const mid=pack(run(start(seed,mute),241));assert.equal(snapshot,pack(run(unpack(mid),359)));
 assert.throws(()=>unpack(mid.replace('"t":241','"t":240')));
 if(mute)assert.equal(s.heard+s.shift,0);
 const {grid,people,log,...stats}=s;rows.push({...stats,sum:JSON.parse(snapshot).sum});
}
const result={node:process.version,checks:'600 steps vs fresh replay and JSON restore 241+359: identical full states; corrupt save rejected; log, reserves, position, prediction and allocation checked',rows};
fs.writeFileSync(path.join(__dirname,'checks.json'),JSON.stringify(result,null,2));console.table(rows);
