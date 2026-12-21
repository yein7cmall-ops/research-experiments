'use strict';
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),crypto=require('node:crypto');
const commands=['legacy/replay','audit/audit','bound/bound','diagnostic/controls','experiment/run','experiment/robust','experiment/timing','transfer/run','transfer/blind','transfer/growth','transfer/patience','checknew/check','accept','joint/run','joint/scale','joint/horizon','joint/budget','joint/check','build-page'];
function hash(f){return crypto.createHash('sha256').update(fs.readFileSync(path.join(__dirname,f))).digest('hex');}
const list=JSON.parse(fs.readFileSync(path.join(__dirname,'hashes.json'),'utf8'));
const verify=(filter)=>{for(const [name,want] of Object.entries(list))if(filter(name)&&hash(name)!==want)throw Error('校验不匹配 '+name);};
verify(n=>!n.endsWith('.json')||n==='legacy/reference.json');
for(const cmd of commands){
  const job=cp.spawnSync(process.execPath,[cmd+'.cjs'],{encoding:'utf8',cwd:__dirname,windowsHide:true});
  if(job.status!==0){console.error(job.stderr,job.error||'');process.exit(1);}
  console.log('通过  '+cmd);
}
verify(()=>true);
console.log('全部复现通过，'+Object.keys(list).length+' 个源码、实验约定和数据文件与原始校验值一致。');
