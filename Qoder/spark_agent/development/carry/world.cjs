'use strict';
// Isolated stage C. No serial, language model or personal data. World and scorer
// know which way is open. The actor receives neither that bit nor the trial arm.
const assert=require('node:assert/strict');
const H=require('../habitat'), Credit=require('../credit'), A=require('./actor.cjs');
const {hash}=require('../archive.cjs');
const N=64, warm=24, histories=['positive','reverse','unrelated','blank'];
const digest=o=>hash(JSON.stringify(o));
function stream(seed){
  let state=seed>>>0;
  return n=>{
    let v=state=(state+0x6D2B79F5)>>>0;
    v=Math.imul(v^(v>>>15),v|1);v^=v+Math.imul(v^(v>>>7),v|61);
    return Math.floor(((v^(v>>>14))>>>0)*n/4294967296);
  };
}
const seq=(n,fn)=>Array.from({length:n},(_,i)=>fn(i));
function perm(n,r){const a=seq(n,i=>i);for(let i=n-1;i;i--){const k=r(i+1);[a[k],a[i]]=[a[i],a[k]]}return a;}
function world(seed,variant){
  const r=stream(seed), target=r(3), rival=(target+1+r(2))%3;
  const maps=[16,32].map(n=>seq(3,()=>perm(n,r).map(x=>+(x>=n/2))));
  const tape=(n,frame)=>seq(3,()=>seq(N/n,()=>perm(n,r)).flat().map(k=>k+32*(frame+r(4))));
  // Each block has identical glyph and destination histograms. Shuffle the
  // association, not the path lengths or the time series of open destinations.
  const field=(bank,frame)=>{
    const n=bank?32:16, glyph=tape(n,frame);
    const decoy=glyph.map(row=>seq(N/n,b=>perm(n,r).map(i=>row[b*n+i])).flat());
    const goal=glyph.map((row,j)=>row.map(x=>maps[bank][j][x&(n-1)]));
    return {glyph,decoy,goal};
  };
  const noise=seq(warm+3*N,()=>({u:seq(4,()=>r(9)-4),tie:r(4),coin:r(2)}));
  return {seed,variant,target,rival,noise,maps,practice:tape(16,0),shelf:tape(32,4),
    road:field(0,8),tools:field(1,12),switch:field(1,16),yoke:perm(N,r),cue:seed&1};
}
function credits(w,h){
  const q=H.birth(w.seed);H.condition(q,h);
  return q.brain.credit;
}
function probe(brain,w,bank,mask=0){
  // Score unseen frames without writing: both tie phases -> half credit for unknown.
  const j=w.target, m=w.maps[bank][j];let hits=0;
  for(let x=0;x<m.length;x++)for(const c of [0,1])hits+=+(A.read(brain,bank,j,32*24+x,c,mask)===m[x]);
  return hits/(2*m.length);
}
function teach(w,credit,guess,signal,record){
  const a=A.create(),j=w.target,g=w.practice[j][0];
  const choice=A.read(a,0,j,g,guess); // must be locked before feedback
  const truth=w.maps[0][j][g&15];
  const pulse=Credit.value(credit,Credit.encode(choice,truth,signal?w.cue:null)).v;
  A.start(a,j,pulse);A.see(a,0,j,g,truth);
  record?.({kind:'initial',j,g,guess:choice,y:truth,pulse:a.social[j]});
  const initial=a.social[j],visits=[0,0,0,0],raw=Buffer.alloc(warm+1);visits[j]++;
  raw[0]=j|(choice<<2)|(truth<<3)|((g&15)<<4);
  for(let t=0;t<warm;t++){
    const {u,tie,coin}=w.noise[t], pick=A.choose(a,0,u,tie,true), k=pick.j;
    const shape=k===A.rest?0:w.practice[k][visits[k]];
    const answer=k===A.rest?0:A.read(a,0,k,shape,coin);
    const y=k===A.rest?0:w.maps[0][k][shape&15];
    if(k!==A.rest)A.see(a,0,k,shape,y);
    visits[k]++;A.act(a,0,k,true);
    raw[t+1]=k|(answer<<2)|(y<<3)|((shape&15)<<4);
    record?.({kind:'practice',u,tie,coin,...pick,g:shape,answer,y});
  }
  const before=digest(a), skill=probe(a,w,0);assert.equal(before,digest(a));
  return {a,head:{right:choice===truth,initial,visits:visits[j]-1,skill,before,raw:raw.toString('base64')}};
}
function field(source,w,which,use,options={},record){
  const a=structuredClone(source), bank=+(which!=='road'), stage=which==='road'?0:which==='tools'?1:2;
  const {mask=0,replay=null,skipShelf=false}=options;
  const tape=w[which], target=w.target, saved=[], choices=[],start=digest(a);
  // Record every choice, not just successful trajectories. The public random tape
  // and sensory frames can be regenerated from the frozen seed and source hashes.
  const raw=Buffer.alloc(4*N);
  let late=0,success=0,nTarget=0,arrivals=0,total=0;
  for(let t=0;t<N;t++){
    const {u,tie,coin}=w.noise[warm+N*stage+t];
    const pick=A.choose(a,bank,u,tie,false),j=pick.j;
    const reliable=j===target?use:w.variant===1&&j===w.rival;
    const g=j===A.rest?0:(reliable?tape.glyph:tape.decoy)[j][t];
    const bit=j===A.rest?0:A.read(a,bank,j,g,coin,mask);
    // Cost 1 for a direct path/tool, 3 for a detour/rework, 2 for bypass.
    const y=j===A.rest?0:tape.goal[j][t];
    const gain=j===A.rest?0:bit===y?1:-1;
    const feedback=replay?replay[t]:gain;
    A.act(a,bank,j,false);
    const delivered=A.settle(a);
    A.enqueue(a,bank,j,feedback);
    let sample=0,label=0;
    if(!bank&&gain>0&&!skipShelf){
      // Only actually reaching a shelf exposes the second mapping, not its answer at test.
      sample=w.shelf[j][t]; label=w.maps[1][j][sample&31];A.see(a,1,j,sample,label);
    }
    total+=gain;success+=+(gain>0);nTarget+=+(j===target);arrivals+=+(j===target&&gain>0);
    late+=+(t>=N/2&&j===target);choices.push(j);saved.push(feedback);
    raw[4*t]=j|(bit<<2)|(y<<3)|((gain+1)<<4)|((feedback+1)<<6);
    raw[4*t+1]=g&31;
    raw[4*t+2]=sample?128|(sample&31)|(label<<5):0;
    raw[4*t+3]=mask;
    record?.({kind:which,bank,u,tie,coin,...pick,g,answer:bit,y,mask,gain,feedback,sample,label,delivered});
  }
  assert.equal(start,digest(source),'branch mutated its source');
  return {a,saved,choices,report:{start,end:digest(a),raw:raw.toString('base64'),late,offered:N/2,nTarget,arrivals,success,total,
    toolSkill:probe(a,w,1),routeSkill:probe(a,w,0)}};
}
// Sibling histories share all exogenous randomness. The actor does not know
// that there is a designated station, a second use, or a probe for transfer.
function branch(w,credit,guess,signal,details,record){
  const {a,head}=teach(w,credit,guess,signal,record), out={head};
  const route=field(a,w,'road',true,{},record), shuffle=field(a,w,'road',false,{});
  out.use=route.report;out.shuffle=shuffle.report;
  if(!details)return out;
  const block=1<<w.target,sham=1<<((w.target+(w.rival===(w.target+1)%3?2:1))%3);
  // Exact and permuted playback separate response to a reward stream from
  // learning whether one's own actions controlled that stream.
  const controls={cut:{mask:block},sham:{mask:sham},
    yoked:{mask:block,replay:w.yoke.map(i=>route.saved[i])}, exact:{mask:block,replay:route.saved},
    noShelf:{skipShelf:true}};
  for(const [name,opt] of Object.entries(controls)){
    const b=field(a,w,'road',true,opt);
    out[name]=b.report;
    if(opt.replay)assert.equal(b.saved.reduce((x,y)=>x+y,0),route.report.total);
    if(name==='exact')out.replaySame=route.choices.every((j,t)=>j===b.choices[t]);
    if(name==='noShelf')assert.deepEqual(b.choices,route.choices);
    assert.equal(probe(b.a,w,0),head.skill,'a temporary mask erased a skill');
    assert.equal(probe(b.a,w,0,block),.5);
    if(name==='noShelf')out.noLesson=field(b.a,w,'tools',true).report;
  }
  const useful=field(route.a,w,'tools',true,{},record);
  out.tools=useful.report;
  out.decoyTools=field(route.a,w,'tools',false).report;
  out.cutTools=field(route.a,w,'tools',true,{mask:block}).report;
  out.shamTools=field(route.a,w,'tools',true,{mask:sham}).report;
  out.fromShuffle=field(shuffle.a,w,'tools',true).report;
  out.bothShuffle=field(shuffle.a,w,'tools',false).report;
  out.removed=field(useful.a,w,'switch',false,{},record).report;
  out.kept=field(useful.a,w,'switch',true).report;
  return out;
}
module.exports={world,teach,credits,probe,field,branch,histories,N,warm,digest};
