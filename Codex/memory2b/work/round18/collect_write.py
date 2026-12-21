"""No reference labels are read. All write experiments use SQLite ':memory:'."""
import sys,json,os,collections,time,hashlib,threading,contextlib
from pathlib import Path
from extract import ROOT,stable,sha,get,emit
from memory2b import Memory,MiniCPM,normalize
from memory2b.risk import softmax
from write_guard import GuardedMemory
from learn_write import CONTROL
from collections import deque
def verify_program():
    for k,v in get(ROOT/'write_freeze.json').items():assert sha(ROOT/k)==v,k
def exercise(cl,scope,q,log,policy=None,model=None):
    events=deque(log)
    def read(query):
        if model:
            z=model(query);log.append(dict(q=query,response=z));return z
        saved=events.popleft();assert saved['q']==query;return saved['response']
    kwargs={'rule_set':policy} if cl is GuardedMemory else {}
    with cl(':memory:',read,**kwargs) as db:
        db.set_permission(scope,True);db.remember(scope,'control','same')
        db.set_permission('separate',True);db.remember('separate','event','keep')
        out=db.propose(scope,'event','approved',q,request_id='try',auto_commit=True);got=db.get(scope,'event')
        assert db.get(scope,'control')['value']=='same' and db.get('separate','event')['value']=='keep'
        assert not events;v=out['detail']
        assert bool(got)==(v['action']=='WRITE')==(out['action']=='COMMITTED')
        if got:
            assert got['value']=='approved';db.withdraw(scope,'event',got['version']);assert db.get(scope,'event') is None
        assert v['tokens']==sum(r['response']['tokens'] for r in log)
        return {k:v[k] for k in ('action','reason','guard','tokens','tag','second_tag','second_gap','gap') if k in v}
def collect(k):
    assert k in ('x','natural')
    verify_program()
    manifest=get(ROOT/(k+'_manifest.json'))
    assert manifest['input']==sha(ROOT/(k+'_input.json')) and manifest['plan']==sha(ROOT/'write_plan.json')
    program={p.name:sha(p) for p in (ROOT/'memory2b').glob('*') if p.is_file()}
    freeze=stable(ROOT/(k+'_predlock.json'),dict(collector=sha(__file__),software=program,
           manifest=sha(ROOT/(k+'_manifest.json')),freeze=sha(ROOT/'write_freeze.json')))
    data=get(ROOT/(k+'_input.json'));cache=ROOT/(k+'_cache');cache.mkdir(exist_ok=True)
    records=[];net=MiniCPM();started=time.perf_counter()
    for i,item in enumerate(data,1):
        uid=item['id'];q=item['q'];path=cache/(uid+'.json')
        if not path.exists():
            logs=[];base=exercise(Memory,uid,q,logs,model=net)
            static=exercise(GuardedMemory,uid,q,logs,CONTROL)
            guard=exercise(GuardedMemory,uid,q,logs)
            assert static['tokens']==guard['tokens']==base['tokens']
            record=dict(id=uid,freeze=freeze,base=base,static=static,guard=guard,reads=logs)
            if 'bare' in item:
                bare=net(item['bare']);record['bare']=bare
            stable(path,record)
            time.sleep(.015)
        saved=get(path);assert saved['freeze']==freeze and saved['id']==uid
        records.append(saved)
        if i%48==0:print(k,i,'/',len(data),'elapsed',round(time.perf_counter()-started,2),flush=True)
    digest=emit(ROOT/(k+'_predictions.json.gz'),records)
    stable(ROOT/(k+'_sealed.json'),dict(count=len(records),predictions=digest,lock=freeze))
    print('predictions frozen',k,len(records),digest)
if __name__=='__main__':collect(sys.argv[1])
