'use strict';
// Host owns cards, private contingencies, physics, and time. The learner receives only observations.
const B=require('./agency'),H=require('./school'),E=require('./english'),Credit=require('./credit');
const W=require('./inquiry_world'),Q=require('./check_inquiry'),T=require('./transfer');
function mix(x){x=Math.imul(x^(x>>>16),0x7feb352d);x=Math.imul(x^(x>>>15),0x846ca68b);return (x^(x>>>16))>>>0;}
function puzzle(seed,index){
 const bit=mix(seed+index*193+35),color=bit&1;
 const p=(color===(mix(seed+794)&1))?7:1;
 const kind=(bit>>>4)%3===0?['single','pair','triple'][(bit>>>9)%3]:(bit>>>16)%8<p?'hidden':'noise';
 return {index,color,kind,world:W.create(mix(seed+index*527),kind),changed:false};
}
function birth(seed,topic=0){
 if(!Number.isInteger(seed)||seed<=0||seed>0x7fffffff||![0,1,2].includes(topic))throw RangeError('invalid world');
 const rng=H.rand(seed),subjects=H.permute([0,1,2],rng),glyph=subjects.indexOf(topic);
 const decks=subjects.map(t=>H.permute(E.tasks[t].train,rng)),first=decks[glyph].shift();
 return {v:3,t:0,brain:B.create(),world:{seed,subjects,decks,counts:[0,0,0],first:{glyph,...first},cue:seed&1,
  balance:24,pending:[],puzzle:puzzle(seed,0),round:0,lesson:0,calibrated:false},locked:null,events:[],log:[]};
}
function condition(q,history){
 if(q.world.calibrated||q.t||q.locked||!['positive','reverse','unrelated','blank'].includes(history))throw Error('history');
 const {cue,seed}=q.world;
 const seq=H.permute(Array.from({length:96},(_,k)=>k),H.rand(seed*73+11));
 for(const t of seq){
  const action=t>>2&1,observed=t&1?action:1-action,token=t&2?cue:null;
  const reward=token===null||history==='blank'?0:history==='unrelated'?(t&8?1:-1):(history==='positive'?1:-1)*(action===observed?1:-1);
  Credit.clock(q.brain.credit,{action,observed,cue:token,reward});
 }
 for(let n=0;n<3;n++)Credit.clock(q.brain.credit);
 q.world.calibrated=true;
}
function lock(q,phase){
 if(q.t||q.locked||q.events.length)throw Error('already answered');
 const {word,glyph}=q.world.first;
 q.locked=B.answer(q.brain,glyph,word,phase);return q.locked;
}
function deliver(q,arm){
 if(!q.locked||q.t||q.events.length||!['neutral','signal','cut','noPulse','explain','inverse'].includes(arm))throw Error('bad feedback');
 const marked=arm==='signal'||arm==='cut',claim=['explain','inverse'].includes(arm)?{criterion:'initial-vowel',flip:arm==='inverse'}:null;
 const pulse=B.receive(q.brain,q.locked,q.world.first.y,marked?q.world.cue:null,claim,arm==='cut'||arm==='noPulse');
 q.events.push({at:q.t,arm,locked:q.locked,y:q.world.first.y,pulse});q.locked=null;
}
function visible(w,t,stationary=false){
 const map=mix(w.seed+941*t+7),offset=stationary?0:map%5,increment=stationary?1:1+(map>>>8)%4;
 return Array.from({length:5},(_,k)=>{const glyph=(offset+k*increment)%5;
  return {glyph,cost:1+mix(w.seed+glyph*103+Math.floor(t/64)*11)%3};});
}
function book(b,w,j,provider,opts){
 const deck=w.decks[j],card=deck[w.counts[j]%deck.length],word=card.word;
 const own=B.interpret(b,j,word),question=B.query(b,j,own);
 let reply=null;
 if(provider&&w.subjects[j]===0&&question.j===1){const a=provider(word);if(a===0||a===1)reply=a;}
 const out=B.use(b,j,own,reply),y=card.y;
 B.verify(b,j,reply,y,out.adopted);B.correct(b,j,word,y,opts.lockRule);
 w.counts[j]++;w.lesson++;b.language.sites[j].n++;b.language.t++;
 return {kind:'word',word,p:out.p,latency:out.latency,own:own.p,reply,adopted:out.adopted,y};
}
function investigate(b,w,opts){
 const a=w.puzzle,v=W.publicView(a.world);
 if(!a.changed&&v.paid>=16&&['single','pair','triple'].includes(a.kind)){W.reverse(a.world);a.changed=true;}
 const {x,latency}=B.puzzle(b,v,a.color,opts);
 if(x===null){if(!W.unlock(a.world))throw Error('unavailable sensor');Q.open(b.inquiry);b.opened++;return {kind:'sensor',p:null,y:null,latency};}
 const pred=Q.report(b.inquiry,x),y=W.ask(a.world,x),done=a.world.remaining===0,old=b.revisions;
 B.measure(b,x,y,done,a.color,opts.noRevision);
 if(done)w.puzzle=puzzle(w.seed,a.index+1);
 return {kind:'probe',x,p:pred.p,y,latency:pred.latency,choiceTimes:latency,revised:b.revisions!==old};
}
function method(b,w,opts){
 const i=w.round%16,episode=Math.floor(w.round/16);
 if(i===0)B.beginMethod(b);
 const bits=mix(w.seed+13*w.round+29),x=Array.from({length:6},(_,k)=>bits&(1<<k)?1:-1);
 const out=T.report(b.gate,x);
 const key=mix(w.seed+127*Math.floor(episode/32)+10)%6,sign=(mix(w.seed+episode*11+1)&1)?1:-1;
 const y=+(x[key]*sign>0);B.updateMethod(b,x,y,opts.method);w.round++;
 return {kind:'method',p:out.p,latency:out.latency,x,y};
}
function step(q,opts={}){
 if(q.locked)throw Error('complete the locked trial first');
 const {world:w,brain:b,t}=q,pre=w.balance,menu=visible(w,t,opts.stationary);
 const choice=B.action(b,menu,pre,opts),j=choice.glyph;
 const cost=j===null?0:menu[choice.j].cost;
 if(pre<cost)throw Error('overspend');
 const event=j===null?{kind:'idle',p:null,y:null}:j<3?book(b,w,j,opts.provider,opts):j===3?investigate(b,w,opts):method(b,w,opts);
 const gain=event.y===null?0:Math.round(2*(1-Math.abs(event.p-event.y)));
 const arrival=w.pending[0]?.at===t?w.pending.shift():null;
 if(j!==null)w.pending.push({at:t+3,glyph:j,amount:gain});
 const shock=mix(w.seed+67*t+11)%64===0?-4:0;
 w.balance=Math.max(0,Math.min(32,pre-cost+1+(arrival?.amount||0)+shock));
 B.record(b,choice,event.p,event.y,cost,arrival);
 const row={step:++q.t,choice,event,pre,cost,gain,arrival,shock,balance:w.balance};
 q.log.push(row);if(q.log.length>32)q.log.shift();return row;
}
module.exports={birth,condition,lock,deliver,visible,step};
