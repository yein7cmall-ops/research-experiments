'use strict';
// No environment object, test set, seed, teacher, focus index or correct answer is an input to action().
// Visible glyphs are object identities, not locations. Synaptic changes address the active glyph.
const HH=require('../neuro/circuit'), S=require('./student'), Credit=require('./credit');
const Q=require('./check_inquiry'), R=require('./retention'), P=require('./plastic'), T=require('./transfer');
const ms=HH.times(true),clip=(v,lo,hi)=>Math.min(hi,Math.max(lo,v));
const cell=()=>({use:0,wait:0,load:0,error:.5,uncertain:.5,value:0,cost:1.5,social:0});
function create(){
 return {motor:Array.from({length:5},cell),next:0,language:S.create(),credit:Credit.create(),
   advice:Array.from({length:3},()=>({w:0,seen:0,agree:0,adopt:0})),rules:[null,null,null],
   inquiry:Q.create(),sensor:R.create(),sensorChoice:null,errors:[],method:P.init(),practice:P.fresh(),gate:T.fresh(),
   history:[],revisions:0,confirmed:0,opened:0};
}
// General first-spike race: labels are observable symbols. A quiet motor has no host fallback.
function race(currents,offset=0,block=0){
 const d=currents.map(x=>clip(Math.round(x),3,40));
 const latency=d.map((i,k)=>block&(1<<k)?HH.quiet:ms[i]);
 let j=null,time=HH.quiet;
 for(let i=0;i<d.length;i++){const k=(i+offset)%d.length;if(latency[k]<time){time=latency[k];j=k;}}
 return {j,d,latency};
}
function action(b,visible,balance,ops={}){
 if(visible.length!==b.motor.length||!Number.isFinite(balance))throw Error('invalid observation');
 const drive=visible.map(({glyph,cost})=>{
  const r=b.motor[glyph];
  if(cost>balance)return 3;
  const salience=ops.cutSocial?0:r.social;
  return 14+Math.min(12,r.wait*.9)-r.load+4*r.uncertain+4*r.error+(ops.cutReturn?0:5*r.value)
          +24*salience+Math.max(0,12-balance)*.65*(1.5-cost);
 });
 let mask=ops.block||0;for(let k=0;k<visible.length;k++)if(visible[k].cost>balance)mask|=1<<k;
 const motor=race(drive,b.next,mask);
 return {...motor,glyph:motor.j===null?null:visible[motor.j].glyph};
}
function record(b,choice,p,y,cost,arrival){
 for(let i=0;i<b.motor.length;i++){
  const r=b.motor[i],chosen=i===choice.glyph;
  r.wait=chosen?0:Math.min(32,r.wait+1);r.load=.72*r.load+(chosen?5:0);r.social*=.999;
  if(chosen){r.use++;r.cost+=.5*(cost-r.cost);
   if(y!==null){r.error+=.25*(Math.abs(p-y)-r.error);r.uncertain+=.25*(1-2*Math.abs(p-.5)-r.uncertain);}}
  if(arrival&&arrival.glyph===i)r.value+=.15*(arrival.amount-1-r.value);
 }
 if(choice.j!==null)b.next=(choice.j+1)%b.motor.length;
}
function readout(current){const d=clip(Math.round(current),-12,12),latency=[ms[14-d],ms[14+d]];return {p:HH.decode(latency),latency};}
// An explanation is a testable, external spelling hypothesis, never a label or a motor command.
// All network inputs are visible letters. A contradictory explanation can acquire a negative weight.
function claimFeature(rule,word){return rule===null?0:(rule.flip?-1:1)*('aeiou'.includes(word[0])?1:-1);}
function interpret(b,j,word){
 const s=b.language.sites[j],keys=S.features(word),rule=b.rules[j],feature=claimFeature(rule,word);
 const z=keys.reduce((a,k)=>a+(s.w[k]||0),0)+feature*(rule?.w||0);
 return {...readout(z),keys,z,feature};
}
function answer(b,glyph,word,tie){
 const {p,latency}=interpret(b,glyph,word);
 if(![0,1].includes(tie))throw RangeError('tie');
 return Object.freeze({glyph,word,p,latency:Object.freeze(latency),choice:latency[0]===latency[1]?tie:+(latency[1]<latency[0])});
}
function correct(b,j,word,y,lockRule=false){
 if(![0,1].includes(y))throw Error('invalid outcome');
 const {p,keys,feature}=interpret(b,j,word),rule=b.rules[j],s=b.language.sites[j];
 if(rule===null)S.update(b.language,j,word,y);
 else {
  const delta=y-p;
  for(let i=0;i<keys.length;i++){const k=keys[i];s.w[k]=clip((s.w[k]||0)+delta*(i===0?.32:i<3?3:1.2),-12,12);}
  if(!lockRule){rule.w=clip(rule.w+2*delta*feature,-12,12);rule.checks++;rule.contradictions+=+(feature*(2*y-1)<0);}
  s.revision+=+(Math.abs(delta)>.76);s.error+=.25*(Math.abs(delta)-s.error);s.uncertainty+=.25*(1-2*Math.abs(p-.5)-s.uncertainty);
 }
 return p;
}
function receive(b,locked,y,token,claim=null,cut=false){
 const {glyph,word,choice}=locked,pre=answer(b,glyph,word,choice);
 if(pre.choice!==choice||pre.p!==locked.p||pre.latency.join()!==locked.latency.join())throw Error('stale answer');
 if(claim!==null&&(typeof claim.flip!=='boolean'||claim.criterion!=='initial-vowel'))throw Error('unknown claim');
 const pulse=Credit.value(b.credit,Credit.encode(choice,y,token));
 correct(b,glyph,word,y);
 if(!cut){const r=b.motor[glyph];r.social=clip(r.social+.25*(pulse.v-r.social),-1,1);}
 if(claim!==null)b.rules[glyph]={flip:claim.flip,w:3,checks:0,contradictions:0};
 return pulse;
}
// Ask and adopt are different races. Results from the source are evaluated against real observations only.
function query(b,j,own){
 const a=b.advice[j];return race([14,9+9*(1-2*Math.abs(own.p-.5))+5/Math.sqrt(1+a.seen)+4*a.w]);
}
function use(b,j,own,reply){
 const a=b.advice[j];if(reply===null)return {...own,adopted:false};
 if(![0,1].includes(reply))throw Error('numeric advice only');
 const adopted=race([14+6*Math.abs(own.p-.5),12+7*a.w]).j===1;
 return {...(adopted?readout(own.z+4*(2*reply-1)):own),adopted};
}
function verify(b,j,reply,y,adopted){
 if(reply===null)return;
 const a=b.advice[j];a.seen++;a.adopt+=+adopted;a.agree+=+(reply===y);
 a.w+=.28*((reply===y?1:-1)-a.w);
}
function puzzle(b,view,color,ops={}){
 if(b.sensorChoice===null&&view.paid>=4&&view.visible===3&&view.remaining>=4){
  const pick=R.decide(b.sensor,color,true);b.sensorChoice=ops.sensor??pick.j;
  if(b.sensorChoice===1)return {x:null,latency:pick.lat,sensor:pick};
 }
 return Q.choose(b.inquiry,view,true);
}
function measure(b,x,y,finished,color,locked=false){
 const s=b.inquiry,old=s.resets,was=!!s.suspect,p=Q.report(s,x).p;
 Q.learn(s,x,y,{locked});b.revisions+=s.resets-old;b.confirmed+=+(was&&s.resets>old);
 b.errors.push((y-p)**2);if(b.errors.length>12)b.errors.shift();
 if(finished){
  R.teach(b.sensor,color,b.sensorChoice,b.errors);
  b.history.push({open:b.sensorChoice,color,errors:b.errors.slice(),resets:s.resets});if(b.history.length>16)b.history.shift();
  b.errors=[];b.inquiry=Q.create();b.sensorChoice=null;
 }
}
function updateMethod(b,x,y,mode='nested'){
 T.update(b.method,b.gate,x,y,mode==='static'?'none':'cautious');P.update(b.method,b.practice,x,y,mode);
}
function beginMethod(b){b.practice=P.fresh();b.gate=T.fresh();}
module.exports={create,action,race,record,interpret,answer,correct,receive,query,use,verify,puzzle,measure,updateMethod,beginMethod};
