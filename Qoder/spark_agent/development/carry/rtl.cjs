'use strict';
// Windows Node + the existing WSL simulator. Never opens a serial device.
const {execFileSync}=require('node:child_process'),fs=require('node:fs'),path=require('node:path');
const assert=require('node:assert/strict');const W=require('./world.cjs'), A=require('../archive.cjs');
const pins=A.json('carry/confirm_plan.json').pins;
for(const [file,d] of Object.entries(pins))assert.equal(A.digest(file),d);
const lines=[];let count=0;
const cases=['real','shuffled','blocked','sham','yoked','exact','noShelf','noTools','blockTools'];
for(let seed=781001;seed<=781016;seed++){
  const w=W.world(seed,seed%2),h=W.histories[(seed>>1)%4],c=W.credits(w,h);
  for(const signal of [true,false])for(const guess of [0,1]){
    const log=[];const {a}=W.teach(w,c,guess,signal,e=>log.push(e)),use=W.field(a,w,'road',true);
    for(const key of cases){
      const episode=log.slice(),record=e=>episode.push(e),opts={};
      if(['blocked','yoked','exact'].includes(key))opts.mask=1<<w.target;
      if(key==='sham')opts.mask=1<<(3-w.rival-w.target);
      if(key==='noShelf')opts.skipShelf=true;
      if(key==='exact')opts.replay=use.saved;
      if(key==='yoked')opts.replay=w.yoke.map(i=>use.saved[i]);
      const road=W.field(a,w,'road',key!=='shuffled',opts,record);
      const tools=W.field(road.a,w,'tools',key!=='noTools',key==='blockTools'?{mask:1<<w.target}:{},record);
      const end=W.field(tools.a,w,'switch',false,{},record);
      assert.equal(episode.length,217);count++;
      const weights=Array(8).fill(0);
      for(const e of episode){
        const first=e.kind==='initial',teach=first||e.kind==='practice';
        const offer=+teach|((e.bank||0)<<1)|(+first<<2)|((first?e.j:e.tie)<<3)|
          (e.u||[0,0,0,0]).reduce((x,v,j)=>x|((v+4)<<(5+4*j)),0);
        const view=(e.g&31)|((first?e.guess:e.coin)<<5)|((e.mask||0)<<6);
        const result=teach?e.y|(((e.pulse||0)&31)<<1):(e.feedback&3)|(e.sample?4|((e.sample&31)<<3)|(e.label<<8):0);
        if(e.delivered){const x=e.delivered,i=x.bank*4+x.j;weights[i]=Math.trunc(weights[i]*.75)+3*x.timeSaved;}
        const packed=weights.reduceRight((v,x)=>v*32+(x&31),0);
        lines.push([offer,view,result,e.j,first?e.guess:e.answer,packed].map(x=>x.toString(16)).join(' '));
      }
      assert.deepEqual(weights.map(v=>v||0),end.a.value.flat().map(v=>v||0));
    }
  }
}
const vectors=lines.join('\n')+'\n';
const folder=fs.mkdtempSync(path.join(__dirname,'tmp-'));
try{
  const input=path.join(folder,'vectors.in');fs.writeFileSync(input,vectors,{flag:'wx'});
  const linux=s=>s.replace(/^([a-z]):/i,(_,d)=>'/mnt/'+d.toLowerCase()).replaceAll('\\','/');
  const args=['bash',linux(path.join(__dirname,'sim.sh')),linux(input)];
  const s=execFileSync(process.platform==='win32'?'wsl.exe':args[0],process.platform==='win32'?['--exec',...args]:args.slice(1),{encoding:'utf8',timeout:120000});
  console.log(s);const pass=`PASS RTL ${count} sessions ${lines.length} decisions`;assert(s.includes(pass+'\n'));
  const files=['carry/rtl.cjs','carry/carry.v','carry/tb.sv','carry/sim.sh','carry/confirm_plan.json','../../Twins/B-Growth/rev2/hh_latency.v'];
  console.log(A.retain('carry/rtl_results.json',{source:'Icarus RTL simulation only; no board I/O. CPU supplies prior pulse, noise, features and world responses.',seed:[781001,781016],cases,pass,vectors:A.hash(vectors),pins:Object.fromEntries(files.map(f=>[f,A.digest(f)]))}));
}finally{fs.rmSync(folder,{recursive:true,force:true});}
