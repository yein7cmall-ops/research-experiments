// An offline experimental network. No environment, clock schedule, truth table or previous agent is imported.
const Circuit=(()=>{
  'use strict';
  const ok=(b,msg)=>{if(!b)throw new Error(msg);};
  const clip=(x,a,b)=>Math.max(a,Math.min(b,x));
  const tri=[0,1,2],edges=[[0,1],[0,2],[1,2]];
  const defaults={homeo:true,dendrite:true,hh:true};
  const quiet=241;
  // Each race starts at rest. Slow variables across trials are synapses, salience and activity traces.
  // Reduced conductance-based HH: m=m_inf(V); n and h retain dynamics within a race.
  // This is NOT the published s-LIF2HH, memristor hardware or a biophysical measurement.
  const rate=x=>x===0?1:x/Math.expm1(x);
  function integrate(I,hh){
    const dt=.025, voltage=[];let v=hh?-65:0,h=.59612,n=.31768;
    voltage.push(v);
    for(let t=1;t<=240;t++){
      if(hh){
        const am=rate(-.1*(v+40)),m=am/(am+4*Math.exp(-(v+65)/18));
        const an=.1*rate(-.1*(v+55)),bn=.125*Math.exp(-(v+65)/80);
        const ah=.07*Math.exp(-(v+65)/20),bh=1/(1+Math.exp(-(v+35)/10));
        v+=dt*(I+120*m**3*h*(50-v)+36*n**4*(-77-v)+.3*(-54.387-v));
        h+=dt*(ah*(1-h)-bh*h); n+=dt*(an*(1-n)-bn*n);
      }else v+=dt*(I-.1*v);
      ok(Number.isFinite(v),'invalid voltage');voltage.push(v);
      if(v>=(hh?0:10))return {t,voltage};
    }
    return {t:quiet,voltage};
  }
  // Store exact first-passage tables for 41 possible drive levels; use those same traces for the display.
  const library=[false,true].map(hh=>Array.from({length:41},(_,i)=>integrate(i,hh)));
  function times(hh){return library[Number(hh)].map(o=>o.t);}
  function curve(hh,I){return library[Number(hh)][I].voltage.slice();}
  function fire(hh,drive){return library[Number(hh)][drive].t;}
  function config(opts={}){
    ok(opts&&typeof opts==='object'&&!Array.isArray(opts),'switches');
    for(const key of Object.keys(opts))ok(Object.hasOwn(defaults,key)&&typeof opts[key]==='boolean','only three switches');
    return {...defaults,...opts};
  }
  function init(opts={}){
    return {flags:config(opts),step:0,next:0,sites:tri.map(()=>({weights:Array(18).fill(0),fatigue:0,wait:0,curiosity:0,visits:0,outputBias:0}))};
  }
  function copy(s){return JSON.parse(JSON.stringify(s));}
  function pins(x){
    ok(x&&Object.keys(x).sort().join(',')==='a,b,c'&&[x.a,x.b,x.c].every(v=>v===0||v===1),'unexpected observation');
    return [x.a,x.b,x.c];
  }
  // Direct inputs: 6 phasic LIF lines named A0 A1 B0 B1 C0 C1. Raw event times 0,2,4.
  // Twelve active dendritic compartments (three pairs, four combinations each). Two EPSPs of +9
  // arriving together cross 16; separated by 2 ticks the first decays to 4. No output labels in wiring.
  const labels=['A0','A1','B0','B1','C0','C1'];
  for(const [a,b]of edges)for(const u of [0,1])for(const v of [0,1])labels.push(labels[a*2+u]+'·'+labels[b*2+v]);
  function encode(x,dendrite,delay=[4,2,0]){
    const values=pins(x);
    ok(Array.isArray(delay)&&delay.length===3&&delay.every(d=>Number.isInteger(d)&&d>=0&&d<=8),'delay');
    const pre=Array(18).fill(-1);
    // The original integer LIF recurrence, all other connections open. No implicit constant drive.
    const v=Array(6).fill(0);
    for(let t=0;t<=4;t++)for(let j=0;j<6;j++){
      const f=j>>1;v[j]=Math.floor(3*v[j]/4)+16*Number(t===2*f&&values[f]===(j&1));
      if(v[j]>=16){v[j]=0;pre[j]=t;}
    }
    if(dendrite)for(const [i,[a,b]] of edges.entries()){
      const A=pre[2*a+values[a]]+delay[a],B=pre[2*b+values[b]]+delay[b];
      let q=9;
      for(let d=0;d<Math.abs(A-B);d++)q=Math.floor(3*q/4);
      if(q+9>=16)pre[6+i*4+2*values[a]+values[b]]=Math.max(A,B);
    }
    return pre;
  }
  function decode(t){
    const [dark,light]=t;
    return 1/(1+Math.exp(6*(light-dark)/(light+dark)));
  }
  function argFirst(t,next){
    let j=null,first=quiet;
    for(let k=0;k<3;k++){const a=(k+next)%3;if(t[a]<first){first=t[a];j=a;}}
    return j;
  }
  function race(s,block=0){
    ok(Number.isInteger(block)&&block>=0&&block<8,'motor mask');
    const drive=s.sites.map(r=>clip(Math.round(10+Math.min(18,2*r.wait)+r.curiosity/16-(s.flags.homeo?r.fatigue/16:0)),4,40));
    const latencies=drive.map((d,j)=>block&(1<<j)?quiet:fire(s.flags.hh,d));
    return {drive,latencies,j:argFirst(latencies,s.next),inhibition:s.sites.map(site=>site.fatigue)};
  }
  // The two opposed synapses +w and -w share one stored signed weight. Timing is the ONLY readout.
  function response(s,j,x,opts={}){
    ok(tri.includes(j),'site');
    const r=s.sites[j], pre=encode(x,s.flags.dendrite,opts.delay);
    if(opts.cutInput)pre.fill(-1);
    let total=0;
    for(const [i,t]of pre.entries())if(t>=0&&!opts.cutRead)total+=r.weights[i];
    // Slow, shared adjustment to excitability. Cannot encode the sign of a prediction in the bias.
    const delta=Math.round(total/256),base=14-(s.flags.homeo?r.outputBias:0);
    const drive=[clip(base-delta,2,26),clip(base+delta,2,26)];
    const latencies=drive.map((d,i)=>(opts.blockReadout||0)&(1<<i)?quiet:fire(s.flags.hh,d));
    return {pre,drive,latencies,p:decode(latencies)};
  }
  function observe(s,sense,outcome,opts={}){
    ok(opts&&Object.keys(opts).every(k=>['blockMotor','blockReadout','cutRead','cutInput','cutTeach','delay','freeze','cutReturn'].includes(k)),'unknown intervention');
    const motor=race(s,opts.blockMotor),j=motor.j;
    if(j===null)return {at:s.step,j,motor,idle:true}; // hard stop: no fallback from the host
    const sensed=sense(j), x=pins(sensed);
    const res=response(s,j,sensed,opts);
    const p=res.p;
    const y=outcome(j,p); // only now may the world supply a target
    ok(y===0||y===1,'binary feedback required');
    const r=s.sites[j],weights=r.weights.slice();
    const error=y-p;
    // Three factors: local presynaptic spike trace, postsynaptic response and signed surprise.
    // No change without a pre/post event. Learning is error-modulated, not biological STDP.
    if(!opts.freeze&&!opts.cutTeach&&res.latencies.some(t=>t<quiet)){
      for(let i=0;i<18;i++)if(res.pre[i]>=0){
        const eligibility=1/(1+(12-res.pre[i])/12);
        const gain= i<6?3.25:4.5;
        r.weights[i]=clip(weights[i]+Math.round(256*gain*eligibility*error),-2048,2048);
      }
    }
    for(const i of tri){
      const c=s.sites[i];
      c.wait=i===j?0:Math.min(12,c.wait+1);
      c.curiosity=Math.floor(3*c.curiosity/4);
      if(s.flags.homeo)c.fatigue=Math.round(7*c.fatigue/8)+48*Number(i===j);
    }
    // Action feedback is driven by the same decoded probability used for the loss, never a separate learner.
    if(!opts.cutReturn)r.curiosity=clip(r.curiosity+Math.round(176*Math.max(0,Math.abs(error)-.48)),0,192);
    if(s.flags.homeo&&!opts.freeze&&!opts.cutTeach&&res.latencies.some(t=>t<quiet)){
      const first=Math.min(...res.latencies),goal=fire(s.flags.hh,16);
      r.outputBias=clip(r.outputBias+Math.sign(goal-first),-3,3);
    }
    r.visits++;s.next=(j+1)%3;
    return {at:s.step++,idle:false,j,motor,x:x.join(''),y,p,read:res,weights,updated:r.weights.slice(),
      visits:s.sites.map(c=>c.visits),trace:r.curiosity,bias:r.outputBias};
  }
  return {init,copy,encode,race,response,observe,decode,argFirst,curve,times,labels,quiet};
})();
if(typeof module!=='undefined')module.exports=Circuit;
