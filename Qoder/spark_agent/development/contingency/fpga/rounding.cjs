'use strict';
// Diagnose the failed first physical trial in an isolated module, without changing the reference.
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const dir=path.join(__dirname,'pilot_failed_7477898594');
const x=fs.readFileSync(path.join(dir,'811001.bin')),file=require.resolve('../agent.cjs');
const src=fs.readFileSync(file,'utf8'),host=fs.readFileSync(path.join(__dirname,'host.cjs'),'utf8');
const local=require('node:module').createRequire(file),H=require('./host.cjs');
const p=H.schedule(811001);assert.equal(x.length,p.steps*6);
const methods=[];
for(let mode=0;mode<8;mode++){
 let i=0;
 const code=src.replace(/Math.trunc/g,()=>mode&(1<<i++)?'Math.floor':'Math.trunc');assert.equal(i,3);
 const b={};vm.compileFunction(code,['module','require'])(b,local);
 const h={};vm.compileFunction(host,['module','require'])(h,k=>k==='../agent.cjs'?b.exports:require(k));
 const r=h.exports.reference(p);let equal=0;
 for(let k=0;k<p.steps;k++)if(x.subarray(k*6,k*6+6).equals(r.subarray(k*6,k*6+6)))equal++;
 methods.push({floorMask:mode,firstDifferentByte:r.findIndex((v,j)=>v!==x[j]),equal,steps:p.steps});
}
assert.equal(methods.filter(x=>x.firstDifferentByte<0).length,1);assert.equal(methods[7].equal,12032);
console.table(methods);
require('../../archive.cjs').retain('contingency/fpga/pilot_failed_7477898594/rounding.json',{scope:'posthoc offline diagnostic: mask bits 0,1,2 replace the three truncations by floor in the CPU copy only. Never used for acceptance.',methods});
