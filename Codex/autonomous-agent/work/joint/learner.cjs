'use strict';
// 对 16 项符号积进行二元域求解。最后一位有冲突时，尝试只删一行约束。
const {solve,output,encode,expr}=require('../transfer/growth.cjs');
const valid=m=>(m&(m>>1)&0x5555)===0&&m!==0;
const pop=m=>{let n=0;while(m){n++;m&=m-1;}return n;};
const predicted=(r,m)=>output(r[0],m);
const errors=(rows,m)=>rows.reduce((s,r)=>s+ +(predicted(r,m)!==r[1]),0);
function propose(rows,library,correct){
  if(rows.length>=3){
    const stored=library.find(m=>errors(rows,m)===0);
    if(stored!==undefined)return {mask:stored,kind:'recall'};
  }
  if(rows.length<16)return;
  const primary=solve(rows,65535);
  if(primary.mask!==undefined&&valid(primary.mask))return {mask:primary.mask,kind:'fit'};
  if(!correct||!primary.contradiction||rows.length<18)return;
  // 单错修复只在需要时进行。并列时优先保留运算项较少的式子。
  let best;
  for(let i=0;i<rows.length;i++){
    const s=solve(rows.filter((_,j)=>j!==i),65535);
    if(s.mask!==undefined&&valid(s.mask)&&(!best||pop(s.mask)<pop(best.mask)))best={mask:s.mask,kind:'repair'};
  }
  return best;
}
function confidence(){
  // 在已付费的全读记录上，预测本轨工具的符号。
  const samples=Array.from({length:16},()=>[[],[]]);
  let bounds=null,fitCount=0;
  function observe(x,bits){
    for(let j=0;j<16;j++)samples[j][(bits>>j)&1].push(x[j&~1]);
    fitCount++;bounds=null;
  }
  function simple(j,a){
    if(fitCount<16)return 0;
    if(!bounds)bounds=samples.map(([plus,minus])=>{
      if(Math.min(plus.length,minus.length)<4)return null;
      const p=plus.reduce((x,y)=>x+y,0)/plus.length,m=minus.reduce((x,y)=>x+y,0)/minus.length;
      const which=p>=m?1:-1,hi=which===1?plus:minus,lo=which===1?minus:plus;
      const left=Math.min(...hi),right=Math.max(...lo);
      const safeHi=hi.filter(x=>x>right),safeLo=lo.filter(x=>x<left);
      if(Math.min(safeHi.length,safeLo.length)<2)return null;
      return {which,upper:(right+Math.min(...safeHi))/2,lower:(left+Math.max(...safeLo))/2};
    });
    const z=bounds[j];
    if(!z)return 0;
    if(a>z.upper&&a>=z.lower)return z.which;
    if(a<z.lower&&a<=z.upper)return -z.which;
    return 0;
  }
  return {observe,simple};
}
function sparse(read,mask,mode,model){
  if(mode==='full')return output(encode(Array.from({length:16},(_,i)=>read(i))),mask);
  let y=1;
  for(let j=0;j<16;j+=2){
    const needed=(mask>>j)&3;if(!needed)continue;
    const a=read(j);
    if(mode==='learned'||mode==='calibrated'||mode==='half'){
      const v=model.simple(j+ +(needed===2),a);
      if(v){y*=v;continue;}
    }
    // 输入 u+v 的绝对值大于 1 时 u=v，此时单读即可给出二者符号。
    if(mode==='short'&&Math.abs(a)>1){y*=Math.sign(a);continue;}
    const b=read(j+1);
    y*=Math.sign(needed===1?a+b:a-b);
  }
  return y;
}
function create(opts={}){
  const {mode='short',memory=true,freeze=false,correct=true,instant=false}=opts;
  const library=[],events=[],model=mode==='calibrated'||mode==='half'?require('./threshold.cjs').threshold(mode):confidence();
  let active=null,pending=null,rows=[],watch=0,t=0,okCount=0,badCount=0;
  function learn(){
    pending=propose(rows,library,correct)||null;
    okCount=badCount=0;
    if(!pending&&rows.length>=32)rows=rows.slice(-20);
  }
  return {step({read,attempt}){
    t++;
    let action,state;
    if(active!==null){
      state='active';action=sparse(read,active,mode,model);
      const ok=attempt(action);
      watch=Math.max(0,watch+(ok?-1:3));
      if(!freeze&&!ok&&(instant||watch>=7)){
        events.push({t,kind:'drop',mask:active});active=null;watch=0;rows=[];pending=null;
      }
    } else if(pending){
      state='checking';action=sparse(read,pending.mask,mode,model);
      const ok=attempt(action);if(ok)okCount++;else badCount++;
      if(badCount>=2){
        events.push({t,kind:'failed',mask:pending.mask});pending=null;
        // 本轮只有局部读数，不能拿它凑出一条全观测约束。
        if(rows.length>=24)rows=rows.slice(-18);
      }else if(okCount>=7){
        active=pending.mask;
        if(memory&&!library.includes(active))library.push(active);
        events.push({t,kind:pending.kind,mask:active,expr:expr(active)});
        pending=null;rows=[];watch=0;
      }
    }else{
      state='learning';
      const values=Array.from({length:16},(_,i)=>read(i)),bits=encode(values);
      if(mode==='learned'||mode==='calibrated'||mode==='half')model.observe(values,bits);
      action=1;
      const ok=attempt(action);
      rows.push([bits,ok?action:-action]);learn();
    }
    return {action,state,active};
  },events};
}
module.exports={create,sparse,propose,confidence};
