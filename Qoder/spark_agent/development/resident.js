// One enduring JSON individual. The world supplies only the result of the selected action.
// No teacher, task selector, UI, or study score has write access to the policy.
const Resident=((C,S,T,I,W,P,Transfer)=>{
 'use strict';
 const times=C.times(true),clip=(x,a,b)=>Math.max(a,Math.min(b,x));
 const kinds=['single','pair','triple','hidden','noise'];
 function mix(x){x=Math.imul(x^(x>>>16),0x7feb352d);x=Math.imul(x^(x>>>15),0x846ca68b);return (x^(x>>>16))>>>0;}
 function newPuzzle(seed,index){return W.create(mix(seed+index*89),kinds[mix(seed+index*131)%kinds.length]);}
 function birth(seed,history=0){
   const q=T.create(seed,history,!!(seed%2));
   const {s,...world}=q;
   return {v:1,t:0,brain:{language:s,reason:I.create(),method:P.init(),practice:P.fresh(),check:Transfer.fresh(),
       cognition:[0,1,2].map(()=>({n:0,age:0,load:0,value:0,cost:2,error:.5})),next:0,trust:{seen:0,verified:0,adopted:0,asked:0},
       experiments:0,opened:0,changed:0,reconsidered:0},
     world:{...world,energy:24,pending:[],puzzle:newPuzzle(seed,0),puzzleIndex:0,round:0,study:0},
     log:[],applied:[]};
 }
 function decide(brain,energy,cut=false,interest=null){
   // The domain activity cell receives the same signed, learned value trace
   // that the language motor uses. It is not a cue-name or treatment lookup.
   const slow=cut||interest===null?0:Number(brain.language?.sites?.[interest]?.slow||0);
   const currents=brain.cognition.map((r,k)=>clip(Math.round(13+Math.min(16,r.age*1.6)-r.load+5*r.error+(cut?0:r.value*6)+(k===0?24*slow:0)+Math.max(0,16-energy)*(2-r.cost)*.7),4,40));
   const latency=currents.map(x=>times[x]);return {currents,latency,j:C.argFirst(latency,brain.next)};
 }
 function chooseLesson(b){return S.motor(b.language);}
 function feedbackEvent(q,signal){
   const {world:w,brain:b}=q;
   if(!['none','cue','other','contrast'].includes(signal))throw Error('signal');
   const j=w.target;
   if(signal==='contrast')S.update(b.language,j,w.contrast.word,w.contrast.y);
   else S.attend(b.language,j,signal==='cue'?w.cue:signal==='other'?1-w.cue:null);
   q.applied.push({at:q.t,signal});
 }
 function lesson(b,w,provider){
   const m=chooseLesson(b),j=m.j,site=b.language.sites[j],card=w.decks[j][site.n%w.decks[j].length];
   const own=S.predict(b.language,j,card.word),trust=b.trust;
   let reply=null,used=false;
   if(w.sites[j]===0&&provider&&Math.abs(own.p-.5)<=.15&&(trust.seen<4||trust.verified/trust.seen>=.45)){
    // Only the word is disclosed. Teacher output is never used as a training label.
    const a=provider(card.word);if([0,1].includes(a)){reply=a;trust.asked++;used=trust.seen>=4&&trust.verified/trust.seen>.6;}
   }
   const answer=used?reply:own.p;
   const row=S.step(b.language,k=>{if(k!==j)throw Error('lesson selection drift');return card.word;},()=>card.y);
   if(reply!==null){trust.seen++;trust.verified+=Number(reply===row.y);trust.adopted+=Number(used);}
   return {event:'word',topic:w.sites[j],word:card.word,p:own.p,y:row.y,reply,used,answer,latency:own.latency,lessonRace:m.latency};
 }
 function question(b,w){
   if(!w.puzzle.remaining){w.puzzleIndex++;w.puzzle=newPuzzle(w.seed,w.puzzleIndex);b.reason=I.create();}
   const s=b.reason,v=W.publicView(w.puzzle),r=I.choose(s,v);
   if(r.x===null){if(!W.unlock(w.puzzle))throw Error('unavailable sensor');I.open(s);b.opened++;return {event:'unlock',p:null,y:null,latency:r.latency};}
   const f=I.report(s,r.x),y=W.ask(w.puzzle,r.x),previous=s.resets;
   I.learn(s,r.x,y);b.changed+=s.resets-previous;b.experiments++;
   return {event:'experiment',x:r.x,p:f.p,y,latency:f.latency,probeRace:r.latency,suspect:!!s.suspect,reset:previous!==s.resets};
 }
 function method(b,w){
   // Episodes have a change-of-context cue but no cue for the informative channel.
   const round=w.round,episode=Math.floor(round/16),index=round%16;
   if(!index){b.practice=P.fresh();b.check=Transfer.fresh();}
   const x=Array.from({length:6},(_,k)=>((mix(w.seed+round*13)>>>k)&1)?1:-1);
   const out=Transfer.report(b.check,x),active=b.check.active;
   const key=mix(w.seed+Math.floor(episode/32)*127)%6,sign=(mix(w.seed+episode*11+1)&1)?1:-1;
   const y=Number(x[key]*sign>0);
   Transfer.update(b.method,b.check,x,y);if(active&&!b.check.active)b.reconsidered++;
   // A new task can change the update rule only after its current prediction is locked.
   P.update(b.method,b.practice,x,y,'nested');w.round++;
   return {event:'method',x,p:out.p,y,latency:out.latency,transfer:b.check.active};
 }
 function step(q,options={}){
   const {brain:b,world:w,t}=q,energy=w.energy;
   const race=decide(b,energy,options.cutValue,w.target),j=race.j;
   const item=j===0?lesson(b,w,options.provider):j===1?question(b,w):method(b,w);
   const cost=item.event==='unlock'?3:1+mix(w.seed+Math.floor(t/256)*27+j*3)%3;
   const error=item.p===null?.5:Math.abs(item.p-item.y);
   const gain=item.p===null?0:Math.round(2*(1-Math.abs((item.answer??item.p)-item.y)));
   const earned=w.pending[0]?.at===t?w.pending.shift():null;
   w.pending.push({at:t+3,j,amount:gain});
   const shock=mix(w.seed+t*67+11)%64===0?-4:0;
   w.energy=clip(energy+1-cost+(earned?.amount||0)+shock,0,32);
   for(let k=0;k<3;k++){
     const r=b.cognition[k];r.age=k===j?0:Math.min(32,r.age+1);r.load=.72*r.load+(k===j?5:0);
     if(k===j){r.n++;r.cost+=.5*(cost-r.cost);r.error+=.3*(error-r.error);}
     if(earned&&earned.j===k)r.value+=.15*(earned.amount-1-r.value);
   }
   b.next=(j+1)%3;q.t++;
   const row={step:q.t,race,item,energy,cost,arrived:earned,scheduled:gain,shock,balance:w.energy};
   q.log.push(row);if(q.log.length>32)q.log.shift();return row;
 }
 function stats(q){const {brain:b,world:w}=q;return {step:q.t,visits:b.cognition.map(r=>r.n),energy:w.energy,pending:w.pending.length,
   topics:b.language.sites.map(r=>r.n),target:w.target,queries:b.experiments,opened:b.opened,resets:b.changed,reconsidered:b.reconsidered,
   trust:{...b.trust},gains:b.method.gain.slice(),meta:b.method.meta,changes:b.method.round};}
 return {birth,feedbackEvent,decide,step,stats};
})(...(typeof module==='undefined'?[Circuit,Student,School,CheckInquiry,InquiryWorld,Plastic,Transfer]:[require('../neuro/circuit'),require('./student'),require('./school'),require('./check_inquiry'),require('./inquiry_world'),require('./plastic'),require('./transfer')]));
if(typeof module!=='undefined')module.exports=Resident;
