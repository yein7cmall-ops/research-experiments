from extract import ROOT,get,sha,stable
from stress2_fit import measure,read,mix
import math,statistics,random
def main():
    for name in ['stress2_lock.json','high_noise_lock.json']:
        for k,h in get(ROOT/name).items():assert sha(ROOT/k)==h
    test=read('test');assert len(test)==700
    program=dict(bm25=['base'],lexical=['lexical'],hybrid=get(ROOT/'hybrid_policy.json')['selected'],adaptive=get(ROOT/'high_noise.json')['selected'])
    details=[]
    for x in test:
        scores={k:measure(x,mix(x['scores'],v))[0] for k,v in program.items()}
        details.append(dict(id=x['id'],size=x['size'],scores=scores,kind=x['kind']))
    result={}
    for depth in (500,1000):
        part=[r['scores'] for r in details if r['size']==depth];assert len(part)==350
        result[str(depth)]={k:dict(k5=sum(x[k]<=5 for x in part),k20=sum(x[k]<=20 for x in part),
                                      win=sum(x[k]<=5<x['hybrid'] for x in part),loss=sum(x['hybrid']<=5<x[k] for x in part)) for k in program}
        print(depth,result[str(depth)])
    stable(ROOT/'high_noise_results.json',dict(scores=result,rows=details))
if __name__=='__main__':main()
