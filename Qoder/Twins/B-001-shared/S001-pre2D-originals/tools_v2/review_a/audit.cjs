'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
const input={},hashes={};
for(const k of ['plan.json','workshop.py','check.py','local.json','events.gz']){
 const buf=fs.readFileSync(path.resolve(__dirname,'..',k));hashes[k]=crypto.hash('sha256',buf);input[k]=buf;
}
const L=JSON.parse(input['local.json']),E=JSON.parse(require('node:zlib').gunzipSync(input['events.gz']));
assert.equal(hashes['plan.json'],L.plan);assert.equal(hashes['workshop.py'],L.source);
assert.equal(hashes['check.py'],'55df6f3b8eb852917c3dae6c61367f9011c0a8a4c7821f1fc195d04a857754d4');
assert(JSON.parse(input['plan.json']).version.startsWith('S-001.2'));
const arms=['open','offline','erased','flipped','solo'],objects=[3,6,0,7,2,4,1,5];
const keys='moves hits claims wait limited cost take place write link unlink send delivered relayed useMark markShift good bad useSignal signalShift personal corrected soloReads exploreSend'.split(' ');
const fields='p dest fuel end demand mode neutral y rawL rawR left right post device bit seen connected writer wrote placed hand tool cost bonus signal speaker route packet exp social alt zero inverse witness delta edge changed state diff learned toolQ random aux msgT ownUse cross oldHint newHint'.split(' ');
assert.deepEqual(E.fields,fields);assert.deepEqual(E.arms,arms);assert.deepEqual(E.objects,objects);assert.equal(E.seed,L.example);
const arr=(n,fn)=>Array.from({length:n},(_,i)=>fn(i)),zeros=n=>Array(n).fill(0),blank=()=>Array(6).fill(-1),cap=(v,a,b)=>Math.max(a,Math.min(b,v));
// CPython integer seed, MT19937 init_by_array, getrandbits and sample without replacement.
function init(seed){
 const m=new Uint32Array(624),mul=Math.imul; m[0]=19650218;
 const mix=i=>m[i]^(m[i]>>>30);
 for(let i=1;i<624;i++)m[i]=mul(1812433253,mix(i-1))+i;
 let i=1;
 for(let k=0;k<1247;k++){
  m[i]=(m[i]^mul(k<624?1664525:1566083941,mix(i-1)))+(k<624?seed:-i);
  if(++i===624){m[0]=m[623];i=1}
 }
 m[0]=0x80000000;i=0;
 function pick(n){for(;;){let y=(m[i]&0x80000000)|(m[i+1]&0x7fffffff);y=m[i]=m[i+397]^(y>>>1)^((y&1)?0x9908b0df:0);assert(++i<227);y^=y>>>11;y^=(y<<7)&0x9d2c5680;y^=(y<<15)&0xefc60000;let v=(y^(y>>>18))>>>Math.clz32(n);if(v<n)return v}}
 function sample(n,k){let a=[],pool=arr(8,x=>x);while(a.length<k){if(n===8){let j=pick(pool.length);a.push(pool[j]);let last=pool.pop();if(j<pool.length)pool[j]=last}else{let x=1+pick(n);if(!a.includes(x))a.push(x)}}return a}
 return [1+pick(65535),pick(256),pick(8),1+pick(254),sample(8,4),sample(8,3),sample(65535,3),arr(3,()=>pick(2)),sample(2**30-1,3)]
}
const lat=[241,241,170,106,82,68,59,53,48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23,22,22,21,20,20,20,19,19,18,18,18,17,17,17,16,16,16];
const V=arr(17,k=>{
 const obj=objects[k>>1],h=zeros(16),a=zeros(256);
 if(k<16)[15<<(4*(obj%4)),0x1111<<(obj>>2),k%2?0x8421:0x1842,0x4218].forEach((mask,t)=>{
  let z=arr(16,i=>4*(mask>>i&1)-1);for(let i=0;i<256;i++)a[i]+=z[i>>4]*h[i%16];for(let i=0;i<16;i++)h[i]+=z[i]*[4,2,1,0][t];
 });return [a,arr(256,i=>a[(i%16)*16+(i>>4)])]
});
const dot=(w,v)=>{let s=0;for(let i=0;i<256;i++)s+=w[i]*v[i];return s};
function decide(scores,d,f,r){
 const [l,h]=scores.map(q=>lat[cap(20+(2*d-1)*Math.sign(q)*Math.ceil(Math.abs(q)/8192),4,38)]),exp=(r>>7&7)===0;
 const wait=f<4||(exp?(r>>4&3)===3:lat[36-f]<Math.min(l,h));
 return {mode:wait?2:exp||l===h?r>>6&1:+(h<l),lat:[l,h],tie:l===h&&!wait&&!exp};
}
const effects=[],channels=[],frames={},intervals=[80,120,240];
function run(seed,b){
 let [weather,pol,site,swap,loc,p,r,d,u]=init(seed),f=[24,24,24],cool=zeros(8),board=arr(8,blank),bag=arr(3,blank),W=arr(3,()=>zeros(256)),memory=arr(3,()=>zeros(8)),policy=arr(3,()=>zeros(64)),prior=[],box=arr(3,()=>[-1,-1,-1,-1]),tot=zeros(keys.length),snap=[],history=[],updates=arr(3,()=>[]);
 loc.forEach((s,i)=>board[s]=[i,-1,0,-1,-1,-1]);
 for(let t=1;t<=240;t++){
  if(t===121)pol^=1<<site;
  const wind=[-1,1,0,0][weather&3],order=arr(3,i=>(i+t-1)%3),before=board.slice(),stock=cool.slice(),nextBox=[],rows=[];
  const A=p.map((s,j)=>{
   let [dev,bit,wire,w,wt,put]=board[s],held=bag[j][0]>=0,exists=dev>=0,actor=b!==4||!j;
   let seen=b===2||!f[j]||bit<0?-1:bit^(b===3?swap>>s&1:0),[sig,src,route,msg]=box[j];if(!f[j])sig=-1;
   let v=V[f[j]?2*s+ +(!cool[s]):16],raw=v.map(a=>dot(W[j],a)),mem=memory[j];
   const score=(x,y)=>raw.map((a,i)=>a+(x<0?0:mem[2*x+i])+(y<0?0:mem[4+2*y+i]));
   let options=[[seen,sig],[-1,sig],[seen<0?-1:1-seen,sig],[seen,-1],[-1,-1]].map(pair=>{let q=score(...pair);return {q,...decide(q,d[j],f[j],r[j])}});
   let [mode,zero,inverse,alt,neutral]=options.map(o=>o.mode),move=actor&&mode<2,exp=f[j]>=4&&(r[j]>>7&7)===0,social=u[j]%100<25,ctx=8*(4*held+2*exists+d[j]),send=!b&&t<=80;
   let tool=0,best=-Infinity;
   if(move&&f[j]>=5)[true,exists&&!held,!exists&&held,exists,exists,exists,send,send].forEach((ok,i)=>{
    let tie=(Math.imul(u[j]^(i*48271),1103515245)+12345)&0x7fffffff,rank=(social?0:policy[j][ctx+i])*2147483648+tie;
    if(ok&&rank>best){tool=i;best=rank}
   });
   let y=move?mode^(pol>>s&1):-1,hit=y===d[j],dest=move?cap(s+2*mode-1+wind,0,7):s;
   return {s,dev,bit,wire,w,wt,put,actor,seen,sig,src,route,msg,v,raw,options,mode,zero,inverse,alt,neutral,move,exp,social,ctx,tool,y,hit,dest}
  });
  let edits=new Set(),wins=new Set();
  for(let j of order){let a=A[j];if(a.tool>0&&a.tool<=5){if(edits.has(a.s))a.tool=0;else edits.add(a.s)}a.win=a.hit&&!stock[a.s]&&!wins.has(a.s);if(a.win)wins.add(a.s)}
  cool=cool.map((c,i)=>wins.has(i)?12:Math.max(0,c-1));
  for(let j=0;j<3;j++){
   let {s,dev,bit,wire,w,wt,put,actor,seen,sig,src,route,msg,v,raw,options,mode,zero,inverse,alt,neutral,move,exp,social,ctx,tool,y,hit,dest,win}=A[j];
   let cost=+(tool!==0),end=!actor?f[j]:move?f[j]-4-cost+4*win:Math.min(24,Math.max(0,f[j]-1)+6),q=options[0].q,ch=Math.min(mode,1),sign=2*y-1,change=move&&raw[ch]*sign<32768;
   let delta=0,edge=W[j][0],diff=0;
   if(change)for(let k=0;k<256;k++){let old=W[j][k],next=cap(old+sign*v[ch][k],-32767,32767);W[j][k]=next;if(Math.abs(next-old)>Math.abs(diff)){delta=k;edge=old;diff=next-old}}
   let post=move?dot(W[j],v[ch]):0,personal=change&&raw[ch]*sign<=0&&post*sign>0,mem=memory[j],hint=()=>seen<0?0:mem[2*seen+ch],old=hint();
   if(move&&q[ch]*sign<32768)for(let x of [seen,sig<0?-1:2+sig])if(x>=0){let k=2*x+ch;mem[k]=cap(mem[k]+sign*16384,-65536,65536)}
   let val=policy[j][ctx+tool];if(t>1&&actor){let [k,c]=prior[j],gap=64*hit-16*c-policy[j][k];policy[j][k]+=Math.floor(Math.sign(gap)*(Math.abs(gap)+3)/4)}prior[j]=[ctx+tool,cost];
   if(tool===1){bag[j]=before[s];board[s]=blank()}
   if(tool===2){board[s]=[...bag[j].slice(0,5),t];bag[j]=blank()}
   if(tool===3||tool===4)board[s]=[dev,tool-3,wire,j,t,put];
   if(tool===5)board[s]=[dev,bit,1-wire,w,wt,put];
   let candidates=order.filter(i=>i!==j&&A[i].tool>=6&&t<80&&actor),direct=candidates.find(i=>p[i]===s),speaker=direct??candidates.find(i=>p[i]+1===s&&A[i].wire===1),got=speaker!==undefined,relay=got&&direct===undefined;
   nextBox[j]=got?[A[speaker].tool-6,speaker,+relay,t]:[-1,-1,-1,-1];
   let witness=seen>=0&&w>=0&&w!==j&&p[w]!==s&&wt>80&&wt>put&&!exp&&move&&zero<2,effect=witness&&mode!==zero,sm=sig>=0&&move&&!exp&&mode!==alt;
   if(sm)channels.push([seed,msg,src,t,j,alt,mode,y]);
   if(actor)[move,hit,win,!move&&f[j]>=4,f[j]<4,cost,tool===1,tool===2,tool===3||tool===4,tool===5&&wire===0,tool===5&&wire===1,tool>=6,got,relay,seen>=0,effect,effect&&hit,effect&&!hit,sig>=0,sm,personal,personal&&q[ch]*sign<0,witness,tool>=6&&social].forEach((v,i)=>tot[i]+=+v);
   let row=[s,dest,f[j],end,d[j],mode,neutral,y,...raw,...q,post,dev,bit,seen,wire,w,wt,put,bag[j][0],tool,cost,win,sig,src,route,tool>=6?tool-6:-1,exp,social,alt,zero,inverse,witness,delta,edge,edge+diff,change,diff,personal,val,r[j],u[j],msg,sm,effect,old,hint()].map(Number);
   rows.push(row);A[j].end=end;
   if(effect){
    let sender=history[wt-1].rows[w];assert.equal(sender[0],s);assert.equal(sender[21],3+bit);assert.equal(sender[13],dev);
    for(let i=wt-1;i<t-1;i++)assert.deepEqual(history[i].board[s].slice(0,5).filter((_,i)=>i!==2),[dev,bit,w,wt]);
    let ex={seed,arm:arms[b],author:w,reader:j,device:dev,pos:s,written:wt,read:t,bit,demand:d[j],without:zero,mode,opposite:inverse,y,removedY:zero^(pol>>s&1),benefit:hit,readerCost:cost,senderCost:sender[22],authorAtRead:p[w],raw,score:q};
    assert.notEqual(y,ex.removedY);
    effects.push({ex,seen,oldBit:sender[14],writeRandom:sender[29],readRandom:+social,options:options.slice(0,3),learning:updates[j].filter(a=>a[1]===seen),departure:history.findIndex((a,i)=>i>=wt-1&&a.rows[w][1]!==s)+1||t,stock:stock[s],wind});
   }
   if(old!==hint())updates[j].push([t,seen,ch,old,hint()]);
  }
  assert.deepEqual([...board,...bag].map(a=>a[0]).filter(i=>i>=0).sort(),[0,1,2,3]);
  let data=[wind,site,...cool,...board.flat()];
  if(seed===E.seed){assert.deepEqual(rows,E.log[t-1][b],`log ${b}/${t}`);assert.deepEqual(data,E.board[t-1][b],`board ${b}/${t}`)}
  history.push({rows,board:board.slice(),wind,stock});if(intervals.includes(t))snap.push(tot.slice());
  box=nextBox;p=A.map(a=>a.dest);f=A.map(a=>a.end);d=d.map((v,i)=>v^A[i].hit);r=r.map(x=>((x<<1)&65535)|((x>>15^x>>13^x>>12^x>>10)&1));u=u.map(x=>(Math.imul(x,1664525)+1013904223)>>>0);weather=weather>>1^((weather&1)*0xb400);
 }
 if(b===1&&tot[15])frames[seed]=history;
 return {snap,tot,state:[W,p,d,r,u,f,memory,policy,board,bag,cool,tot]};
}
function batch(start,n){return arr(n,i=>arr(5,b=>run(start+i,b)))}
function checksum(worlds){const h=crypto.createHash('sha256');for(let k=0;k<12;k++)for(let a of worlds)for(let x of a){let v=x.state[k].flat(),buf=Buffer.alloc(v.length*4);v.forEach((z,i)=>buf.writeInt32LE(z|0,4*i));h.update(buf)}return h.digest('hex')}
function verify(worlds,S){
 assert.deepEqual([S.batch,S.n,S.steps,S.cut,S.flip,S.price,S.topology,S.epsilon],[worlds.length,3,240,80,121,1,2,25]);
 for(let b=0;b<5;b++){
  for(let k=0;k<3;k++){let sums=keys.map((_,i)=>worlds.reduce((a,x)=>a+x[b].snap[k][i],0));assert.deepEqual(sums,S.intervals[k][b]);if(k===2)assert.deepEqual(Object.fromEntries(keys.map((key,i)=>[key,sums[i]])),S.arms[arms[b]])}
  assert.equal(worlds.filter(a=>a[b].tot[15]).length,S.worldsWithEffect[b]);
 }
 for(let [i,j] of [[0,1],[1,2],[1,3]])for(let k of [0,1,2,3,5]){
  let a=worlds.map(w=>Math.fround((w[i].tot[k]-w[j].tot[k])/720)),n=a.length,m=a.reduce((s,v)=>s+v,0)/n,se=n>1?Math.sqrt(a.reduce((s,v)=>s+(v-m)**2,0)/(n*(n-1))):null;
  let [x,y]=S.diff[`${arms[i]}-${arms[j]}-${keys[k]}`];assert(Math.abs(m-x)<1e-12&&(se===null?y===null:Math.abs(se-y)<1e-12));
 }
 assert.equal(checksum(worlds),S.sha);
}
assert.equal(E.log.length,240);assert.equal(E.board.length,240);for(let a of [...E.log,...E.board])assert.equal(a.length,5);
assert.equal(L.local.first,31001);assert.equal(E.summary.first,E.seed);assert.equal(L.validated,57600);
const worlds=batch(31001,48);verify(worlds,L.local);verify([worlds[E.seed-31001]],E.summary);
const strict=effects.filter(x=>x.ex.arm==='offline');assert.deepEqual(strict.map(x=>x.ex),L.strict);assert.equal(strict[0].ex.seed,E.seed);assert.deepEqual(effects.filter(x=>x.ex.seed===E.seed).map(x=>x.ex),E.examples);assert.deepEqual(channels,L.channels);assert.deepEqual(channels.filter(x=>x[0]===E.seed),E.channels);
console.table(strict.map(x=>[x.ex.seed,x.ex.read,x.oldBit,x.ex.bit,x.writeRandom,x.readRandom,x.options.map(o=>+o.tie).join(''),x.options.map(o=>o.lat.join('/')).join(' '),x.departure,x.stock]));console.log(strict[0],L.local.sha);
module.exports={strict,frames,hashes,summary:L.local,fields,seed:E.seed,channels};
