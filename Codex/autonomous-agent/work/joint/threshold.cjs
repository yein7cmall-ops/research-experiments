'use strict';
function threshold(mode){
  const history=[],limits=Array(8).fill(Infinity);
  function observe(x,bits){
    history.push({x,bits});if(history.length>64)history.shift();
    for(let i=0;i<8;i++){
      let count=0,minPos=Infinity,maxNeg=-Infinity,max=0;
      const j=2*i;
      for(const item of history){
        const a=item.x[j],v=Math.abs(a),pair=(item.bits>>j)&3;
        const correct=(pair===(a<0?3:0));
        if(correct){minPos=Math.min(minPos,v);count++;}else maxNeg=Math.max(maxNeg,v);
        max=Math.max(max,v);
      }
      limits[i]=mode==='half'?max/2:count>=3&&history.length-count>=3&&minPos>maxNeg?(minPos+maxNeg)/2:Infinity;
    }
  }
  return {observe,simple:(j,a)=>Math.abs(a)>limits[j>>1]?Math.sign(a):0};
}
module.exports={threshold};
