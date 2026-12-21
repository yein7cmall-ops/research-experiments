"""Only this worker reads the reference decisions. The development IPC returns aggregate counts."""
from agent.common import *
from agent.memory import Decision
from collections import Counter
from propose import route
def respond(row,method):
    seq=[]
    def ask(key):
        v=row['views'][key];seq.append(v)
        return v['answer']
    answer=route(method,ask)
    return dict(id=row['id'],answer=Decision(answer[0],tuple(answer[1])).value(),calls=len(seq),
        tokens=sum(v['tokens'] for v in seq),output=sum(v['output'] for v in seq))
def one(r,y):
    a=r['answer'];ok=a==[y['action'],y['targets']]
    w=a[0]=='WRITE';need=y['action']=='WRITE';hold=a[0]=='HOLD'
    return dict(n=1,exact=int(ok),good=int(ok and w),bad=int(w and not ok),miss=int(need and not w),
        need=int(need),writes=int(w),hold=int(hold),extra=len(set(a[1])-set(y['targets'])),
        omitted=len(set(y['targets'])-set(a[1])),calls=r['calls'],tokens=r['tokens'],output=r['output'],
        utility=1. if ok else (-3. if w else (-.25 if hold else -1.)))
def metric(seq,ref):
    z=Counter()
    for r in seq:z.update(one(r,ref[r['id']]))
    assert len(seq)==len(ref)==len({r['id'] for r in seq})
    z['score']=round(z['utility']-.05*(z['calls']-z['n'])-.00005*(z['tokens']+4*z['output']),7)
    return dict(z)
def reference(part):
    f=SOURCE/'scope/labels'/(part+'.jsonl')
    if part!='challenge':assert sha(f)==read(SOURCE/'scope/source.json')['splits'][part]['labels']
    return {x['id']:x for x in rows(f)}
def serve(sp,viewfile):
    if sp!='development':raise ValueError('external sets are not search inputs')
    data=rows(viewfile);ref=reference(sp)
    for l in sys.stdin:
        method=json.loads(l)['candidate']
        res=metric([respond(x,method) for x in data],ref)
        print(json.dumps(res),flush=True)
if __name__=='__main__':serve('development',Path(sys.argv[1]))
