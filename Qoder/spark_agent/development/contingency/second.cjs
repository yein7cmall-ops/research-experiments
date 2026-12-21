'use strict';
// Written after controller_lock.json. A different appliance using the same two
// motor strokes. Each stroke selects a displacement of a 4 x 4 wrapping stage.
// A pair of displacements determines the final x/y optical sensors; no actuator
// drives only one of the axes. Keep the old port names, including all memory.
const {shuffle,array}=require('./bench.cjs');
function crossed(r){
  const a=shuffle(r,4),b=shuffle(r,4),pins=shuffle(r,8),flip=r(256);
  const outcomes=array(16,m=>{
    const u=a[m>>2],v=b[m&3],x=(u+v)&3,y=(u+2*v)&3;
    return array(2,f=>[x<2,x===1,x===2,y<2,y===1,y===2,(u&1)!==(v&1),f]
      .reduce((z,k,i)=>z^(+k<<pins[i]),flip));
  });
  return {outcomes,pins};
}
module.exports=crossed;
