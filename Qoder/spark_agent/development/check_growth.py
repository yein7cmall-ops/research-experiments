"""Independent paired statistics and plan checks; replay of the JS worlds is separate."""
import json
from pathlib import Path
from statistics import mean, stdev
from math import isclose, sqrt
import replay

root=Path(__file__).resolve().parent

def check(ok, name):
    if not ok: raise ValueError(name)

def confirm(row, samples):
    avg=mean(samples)
    e=1.96*stdev(samples)/sqrt(len(samples))
    for k,v in [('mean',avg),('lo',avg-e),('hi',avg+e),('up',sum(x>1e-12 for x in samples)),
                ('down',sum(x< -1e-12 for x in samples)),('equal',sum(abs(x)<=1e-12 for x in samples))]:
        check(isclose(row[k],v,abs_tol=1e-12,rel_tol=1e-10),(k,row[k],v))

def main():
    for name,digest in replay.pins('causal_growth').items():check(replay.digest(root/name)==digest,name)
    data=json.loads((root/'causal_growth_results.json').read_bytes())
    check(len(data['rows'])==1280,'raw row count')
    paired={}
    total=0
    for name in ('positive','reverse','unrelated','blank','alternative1','alternative2'):
        t=int(name[-1]) if name.startswith('alternative') else 0
        samples=[r for r in data['rows'] if r['history']==('positive' if t else name) and r['subject']==t]
        check([r['seed'] for r in samples]==list(range(42001,42129) if t else range(41001,41257)),name)
        paired[name]=data['summary'][name]
        for r in samples:
            for side in ('right','wrong'):
                g=r[side];check(g['neutral']['immediate']==g['signal']['immediate'],'immediate knowledge')
                if name=='blank':check(g['neutral']==g['signal'],'untrained control')
                for a in g.values():
                    check(sum(a['trials'])+a['idle']==1536,'ticks');check(a['trials'][r['first']['glyph']]==a['total'],'wrong glyph')
                    check(0<=a['offSpot']<=a['late']<=512 and 0<=a['early']<=96,'windows');total+=1536
        for key in ('early','late','total','oldSpot','offSpot','short','final','accuracy','priorExam')+(('erase','eraseSkill') if name=='positive' else ()):
            x,y=('earlyOnly','earlyControl') if key.startswith('erase') else ('signal','neutral')
            field={'erase':'late','eraseSkill':'final'}.get(key,key)
            diff={side:[r[side][x][field]-r[side][y][field] for r in samples] for side in ('right','wrong')}
            diff['did']=[u-v for u,v in zip(diff['right'],diff['wrong'],strict=True)]
            for side,values in diff.items():confirm(paired[name][key][side],values)
        if name=='positive':
            for k,x,y,f in [('explanation','explain','neutral','eight'),('recovery','inverse','locked','short')]:
                confirm(paired[name][k],[r['right'][x][f]-r['right'][y][f] for r in samples])
            for arm,fields in paired[name]['absolute'].items():
                for field,v in fields.items():check(isclose(v,mean(r['right'][arm][field] for r in samples),abs_tol=1e-12),'absolute')
    p,r,u,b=(paired[k] for k in ('positive','reverse','unrelated','blank'))
    def did(z,k):return z[k]['did']['mean']
    check(data['gates']==dict(early=did(p,'early')>1 and did(r,'early') < -1 and abs(did(u,'early'))<1 and b['early']['did']['equal']==256,
        persistent=did(p,'late')>1 and p['late']['did']['up']>128 and did(r,'late') < -1 and abs(did(u,'late'))<1 and b['late']['did']['equal']==256,
        selfSustaining=did(p,'erase')>1 and p['erase']['did']['up']>128,
        transfer=all(did(paired[k],'late')>1 and paired[k]['late']['did']['up']>64 for k in ('alternative1','alternative2')),
        skill=p['final']['right']['mean']<0 and p['final']['right']['down']>128 and p['final']['right']['hi']<0,
        explanation=p['explanation']['mean']<0 and p['recovery']['mean']<0),'gate disagreement')
    print('Independent statistics: 1280 paired rows,',total,'recorded arm-ticks (controls excluded).',data['gates'])
if __name__=='__main__':main()
