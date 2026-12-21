'use strict';
// Independent synthetic benchmark. Run with Node 18+ and no third-party packages.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const seeds = [0x16c5dd3f, 0xe74b519d, 0x529bf7a1, 0x303bc08a];
function xoshiro128ss([a,b,c,d]) {
  const rotl = (x,k) => (x<<k) | (x>>>(32-k));
  return () => {
    const r = Math.imul(rotl(Math.imul(b,5),7),9) >>> 0;
    const t = b << 9;
    c ^= a; d ^= b; b ^= c; a ^= d; c ^= t; d = rotl(d,11);
    return (r + 0.5) / 4294967296;
  };
}
const N = 2_000_000, price = 0.07;
const U = 0.55, J = 0.04, W = 2*U, R = 2*J, separation = 0.5;
const A = separation - J, C = W - separation - R;
const mid = 0.75, edge = 1 - U - J;
const risk2 = ((W - separation)**2 + 2*J**2/3) / (2*W**2);
const risk1 = (W-separation)/(2*W);
const cutoff = (2*price*W)/(A-price*W + Math.sqrt((A-price*W)**2 + 2*R*price*W));
assert(cutoff>0 && cutoff<1);
const lower = edge + R*cutoff, upper = 2*mid-lower;
function metrics(error, probes) { return {error, probes, loss:error+price*probes}; }
function gateExact(t){
  const pSecond = (C + R*(1.5-t-t*t/2))/W;
  const addedError = R * (A*t*t/2 + R*t**3/6) / W**2;
  return metrics(risk2 + addedError, 1+pSecond);
}
const exact = {
  single:metrics(risk1,1), diff:metrics(risk2,2), bayes:metrics(risk2,2),
  support:gateExact(0), band030:gateExact(0.5), optimal:gateExact(cutoff)
};
const rng = xoshiro128ss(seeds);
const noise = () => (2*rng()-1)*U + (2*rng()-1)*J;
// The factor W cancels in the likelihood ratio.
const likelihood = e => Math.min(1,Math.max(0,(U+J-Math.abs(e))/R));
const result = Object.fromEntries(Object.keys(exact).map(k => [k,{misses:0,reads:0}]));
function record(row,predicted,actual,n){
  row.misses += +(predicted!==actual);
  row.reads += n;
}
const classify = x => x >= mid ? 1:2;
function pair(x,neg) { return x - neg >= 2*mid ? 1:2; }
function gate(row,x,readNegative,actual,lo,hi){
  if (x<lo || x>hi) record(row,classify(x),actual,1);
  else record(row,pair(x,readNegative()),actual,2);
}
let ties=0, differentOnTies=0, differentElsewhere=0, sampledMass1=0;
for (let i=0; i<N; ++i) {
  const mass = rng()<0.5 ? 1:2;
  sampledMass1 += +(mass===1);
  const x = 1/mass + noise(), neg = -1/mass + noise();
  const readNegative = () => neg;
  const diff = pair(x,neg);
  const p1 = likelihood(x-1)*likelihood(neg+1);
  const p2 = likelihood(x-0.5)*likelihood(neg+0.5);
  const bayes = p1>=p2 ? 1:2;
  if (p1===p2) { ++ties; differentOnTies+=+(diff!==bayes); }
  else differentElsewhere+=+(diff!==bayes);
  record(result.single,classify(x),mass,1);
  record(result.diff,diff,mass,2);
  record(result.bayes,bayes,mass,2);
  gate(result.support,x,readNegative,mass,edge,2*mid-edge);
  gate(result.band030,x,readNegative,mass,mid-0.3,mid+0.3);
  gate(result.optimal,x,readNegative,mass,lower,upper);
}
assert.equal(differentElsewhere,0);
for (const [k,r] of Object.entries(result)) {
  Object.assign(r, metrics(r.misses/N,r.reads/N));
  r.errorMinusExact = r.error - exact[k].error;
  r.lossMinusExact = r.loss - exact[k].loss;
  // Uniform six-standard-error upper bound using the bounded range.
  assert(Math.abs(r.errorMinusExact)<3/Math.sqrt(N));
  assert(Math.abs(r.probes-exact[k].probes)<3/Math.sqrt(N));
  assert(Math.abs(r.lossMinusExact)<3*(1+price)/Math.sqrt(N));
}
const report = {
  design:'Known independent noise, equal priors, fixed positive endpoint first, optional negative endpoint second, no training or change detection.',
  N, generator:'xoshiro128**',seeds, sampledMass1, price, U,J,
  cutoff, lower, upper, ties, differentOnTies, differentElsewhere,
  exact, simulated:result
};
fs.writeFileSync(path.join(__dirname,'bound.json'),JSON.stringify(report,null,2)+'\n');
console.table(result);
console.table(exact);
console.log({lower,upper,ties,differentOnTies,differentElsewhere});
