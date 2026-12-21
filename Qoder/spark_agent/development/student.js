// Actor has no teacher condition, seed, word list, test labels or clock schedule.
const Student=((C)=>{
 'use strict';
 const ms=C.times(true),clip=(n,a,b)=>Math.max(a,Math.min(n,b));
 const copy=s=>JSON.parse(JSON.stringify(s));
 function create(){return {t:0,next:0,signal:[0,0],observations:[0,0],sites:[0,1,2].map(()=>({w:{},v:0,slow:0,n:0,load:0,wait:0,error:0,uncertainty:0.5,revision:0}))};}
 // Two arbitrary visual cues are valued from paired delayed outcomes, not their names.
 function condition(s,cue,arrival){
   if(![0,1].includes(cue)||![1,-1].includes(arrival))throw RangeError('unexpected association');
   s.observations[cue]++;s.signal[cue]+=(arrival-s.signal[cue])/s.observations[cue];
 }
 function reinforce(s,j,ev,cut=false){
   if(!Number.isFinite(ev))throw Error('invalid value');
   if(cut)return 0;
   const r=s.sites[j],hasSlow=Object.hasOwn(r,'slow');
   // Fast value steers the next few choices; a slower synaptic trace carries
   // only the learned signed association, so neutral or cut feedback leaves it unchanged.
   r.v=clip(r.v+ev,-2,2);
   if(hasSlow)r.slow=clip((r.slow||0)+.25*(ev-(r.slow||0)),-2,2);
   return ev;
 }
 function attend(s,j,cue,cut=false){
   if(![0,1,null].includes(cue))throw Error('unrecognized signal');
   const ev=cue===null||cut?0:s.signal[cue];
   return reinforce(s,j,ev,cut);
 }
 function features(word){
   if(!/^[a-z]{2,25}$/.test(word))throw Error('expected an ordinary word');
   return ['b','f'+word[0],'t'+word.at(-1),'1'+word.slice(0,2),'2'+word.slice(-2),'3'+word.slice(0,3),'4'+word.slice(-3)];
 }
 function predict(s,j,word,cut=false){
   const keys=features(word),w=s.sites[j].w;
   const sum=cut?0:keys.reduce((z,key)=>z+(w[key]||0),0);
   const d=clip(Math.round(sum),-12,12),latency=[ms[14-d],ms[14+d]];
   return {p:C.decode(latency),latency,keys};
 }
 function update(s,j,word,y,rate=1,freeze=false){
   if(![0,1].includes(y)||!Number.isFinite(rate)||rate<=0||rate>4)throw Error('invalid update');
   const {p,latency,keys}=predict(s,j,word),r=s.sites[j],delta=y-p;
   if(!freeze){
     // Local bipolar synapses with presynaptic coincidence, modulated by prediction error.
     for(let i=0;i<keys.length;i++){
       const k=keys[i];r.w[k]=clip((r.w[k]||0)+rate*delta*(i===0?.32:i<3?3:1.2),-12,12);
     }
     r.revision+=Number(Math.abs(delta)>.76);
     r.error=.75*r.error+.25*Math.abs(delta);
     r.uncertainty=.75*r.uncertainty+.25*(1-2*Math.abs(p-.5));
   }
   return {p,latency,y};
 }
 // Value, uncertainty, waiting and refractoriness drive three HH first-spike times.
 function motor(s,opts={}){
   const drive=s.sites.map(r=>clip(Math.round(13+Math.min(13,r.wait*.85)-r.load+4*r.uncertainty+5*r.error+(opts.noValue?0:10*r.v+8*(r.slow||0))),3,40));
   const latency=drive.map((x,j)=>opts.block&(1<<j)?241:ms[x]);
   const j=C.argFirst(latency,s.next);return {drive,latency,j};
 }
 function step(s,request,reveal,opts={}){
   const race=motor(s,opts),j=opts.force===undefined?race.j:opts.force;
   if(j===null)return {idle:true};
   if(![0,1,2].includes(j)||race.latency[j]===241)throw Error('impossible motor clamp');
   const word=request(j),locked=predict(s,j,word),y=reveal(j,word,locked.p);
   const row=update(s,j,word,y,opts.rate,opts.freeze);
   if(row.p!==locked.p)throw Error('future information in prediction');
   for(const [k,r] of s.sites.entries()){
     r.wait=k===j?0:Math.min(32,r.wait+1);r.load=.68*r.load+(k===j?6:0);if(Object.hasOwn(r,'slow'))r.slow*=.999;
     r.v*=.96;
   }
   const a=s.sites[j];a.n++;
   // Ability to experience a match/mismatch is not the same as social feedback.
   if(!opts.freeze)a.v=clip(a.v+.12*(.5-Math.abs(y-row.p)),-2,2);
   s.next=(j+1)%3;
   return {at:s.t++,j,word,race,...row};
 }
 return {create,copy,condition,reinforce,attend,predict,update,motor,step,features};
})(typeof module==='undefined'?Circuit:require('../neuro/circuit.js'));
if(typeof module!=='undefined')module.exports=Student;
