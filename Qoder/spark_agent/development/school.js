// The teacher and the test harness are outside Student. No seed, treatment or test answers enter its inputs.
const School=((S,E)=>{
 'use strict';
 function rand(seed){let x=seed>>>0;return ()=>{x=(Math.imul(x,1664525)+1013904223)>>>0;return x/4294967296;};}
 function permute(a,r){const q=a.slice();for(let i=q.length-1;i>0;i--){let k=Math.floor((i+1)*r());[q[k],q[i]]=[q[i],q[k]];}return q;}
 function create(seed,history=1,swap=false){
  if(!Number.isInteger(seed)||seed<1||seed>0x7fffffff||![-1,0,1].includes(history))throw Error('world');
  const rng=rand(seed),s=S.create(),cue=Number(swap),sites=permute([0,1,2],rng),target=sites.indexOf(0);
  // Same reward count, sequence, cue frequency and duration. Only their correlation changes.
  const early=permute(Array.from({length:32},(_,i)=>i%4),rng),pending=[];
  for(let t=0;t<35;t++){
    if(t<32){const kind=early[t],outcome=(kind&1)?1:-1,aligned=history===0?kind<2:history===outcome;
      pending.push({due:t+3,mark:aligned?cue:1-cue,outcome});}
    if(pending[0]?.due===t){const {mark,outcome}=pending.shift();S.condition(s,mark,outcome);}
  }
  const decks=sites.map(j=>permute(E.tasks[j].train,rng));
  const event=decks[target].shift(),guess=Number(rng()<.5),p=S.predict(s,target,event.word).p;
  if(p!==.5)throw Error('unfair guess');
  S.update(s,target,event.word,event.y);
  // One contrasted example is a minimal demonstration, NOT a natural-language explanation.
  const contrast=decks[target].find(v=>v.y!==event.y),inert=decks[target].find(v=>v.y===event.y);
  // Exposure to either extra word must not make it more likely to appear in the later stream.
  decks[target]=decks[target].filter(v=>v!==contrast&&v!==inert);
  return {seed,history,swap,cue,sites,target,decks,s,first:{event,guess,p,correct:guess===event.y},contrast,inert};
 }
 function score(s,site,topic){
  let hits=0,loss=0,exceptions=0,exceptionLoss=0;
  for(const {word,y} of E.tasks[topic].test){const p=S.predict(s,site,word).p;hits+=p===.5?.5:Number((p>.5)===!!y);loss+=(p-y)**2;
   if(topic===0&&Number(/^[aeiou]/.test(word))!==y){exceptions++;exceptionLoss+=(p-y)**2;}}
  const n=E.tasks[topic].test.length;return {hits:hits/n,loss:loss/n,exceptionLoss:exceptions?exceptionLoss/exceptions:null};
 }
 function intervene(q,arm){
  const s=S.copy(q.s),j=q.target;
  if(!['neutral','mark','contrast','extra','cut','negative'].includes(arm))throw Error('unknown branch');
  const key=arm==='mark'||arm==='cut'?q.cue:arm==='negative'?1-q.cue:null;
  const value=S.attend(s,j,key,arm==='cut');
  if(arm==='contrast'||arm==='extra'){const item=arm==='contrast'?q.contrast:q.inert;S.update(s,j,item.word,item.y);}
  return {s,value};
 }
 function practice(q,s,opts={}){
  const j0=q.target;let y;
  const row=S.step(s,j=>{const card=q.decks[j][s.sites[j].n%q.decks[j].length];y=card.y;return card.word;},()=>y,opts);
  return {...row,focus:row.j===j0};
 }
 function run(q,arm,opts={}){
  const {s,value}=intervene(q,arm),rows=[],j=q.target;
  const immediate=score(s,j,0),count=[0,0,0];let short,medium,late;
  for(let i=0;i<192;i++){
   const r=practice(q,s,opts.yoked?{force:opts.yoked[i]}:{});
   if(opts.trace)rows.push(r);
   count[i<24?0:i<96?1:2]+=Number(r.focus);
   if(i===23)short=score(s,j,0);if(i===95)medium=score(s,j,0);
  }
  late=score(s,j,0);
  const skill=q.sites.map((subject,k)=>score(s,k,subject).loss);
  const metrics={first:count[0],middle:count[1],late:count[2],total:count.reduce((a,b)=>a+b),immediate:immediate.loss,short:short.loss,medium:medium.loss,final:late.loss,accuracy:late.hits,exception:late.exceptionLoss,all:skill.reduce((a,b)=>a+b)/3};
  return {s,rows,value,metrics};
 }
 return {create,score,intervene,practice,run,rand,permute};
})(typeof module==='undefined'?Student:require('./student'),typeof module==='undefined'?English:require('./english'));
if(typeof module!=='undefined')module.exports=School;
