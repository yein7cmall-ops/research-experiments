"""Run live single calls with the product; no reference labels read here."""
from sample import *
import time,tempfile
sys.path.insert(0,str(here/'product'))
from memory2b import Memory,MiniCPM,decide,normalize
def main():
    cp=get(here/'release_lock.json')
    for name,d in cp['files'].items():assert sha_file(here/'product/memory2b'/name)==d
    assert sha_file(here/'release_input.json')==get(here/'release_manifest.json')['input']
    plan=lock(here/'release_run_plan.json',dict(data=sha_file(here/'release_manifest.json'),code=sha_file(Path(__file__)),checkpoint=cp['files']['contrast_1214.npz']))
    start=time.monotonic();net=MiniCPM();snap=[];directory=here/'release_parts';directory.mkdir(exist_ok=True)
    history=[]
    for_print=0
    def read(q):
        value=net(q);history.append(dict(q=q,response=value));return value
    with tempfile.TemporaryDirectory(prefix='m2b-new-') as d:
      db=Path(d)/'audit.sqlite3'
      with Memory(db,read) as mem:
        for i,row in enumerate(get(here/'release_input.json')):
            if (here/'STOP').exists():raise InterruptedError
            uid=row['id'];q=row['q'];history.clear();piece=directory/(uid+'.json')
            if not piece.exists():
                mem.set_permission(uid,True)
                mem.remember(uid,'static','unaffected')
                out=mem.propose(uid,'event','active',q,auto_commit=True,request_id='original')
                prior=decide(q,history[0]['response'],policy='prior')
                got=mem.get(uid,'event')
                action='WRITE' if out['action']=='COMMITTED' else out['action']
                assert bool(got)==(action=='WRITE')
                assert action==prior['action'] or action=='ASK' and prior['action']=='WRITE'
                assert mem.get(uid,'static')['value']=='unaffected'
                if got:
                    assert mem.withdraw(uid,'event',got['version']) is None
                assert len(history)==out['detail']['calls']
                assert sum(x['response']['tokens'] for x in history)==out['detail']['tokens']
                lock(piece,dict(plan=plan,id=uid,reads=history,old=prior,decision=out['detail'],written=bool(got)))
                time.sleep(.02)
            part=get(piece);assert part['plan']==plan and part['id']==uid;snap.append(part)
            if i%24==23:print(i+1,'single requests',sum(len(x['reads']) for x in snap),'calls',round(time.monotonic()-start,2),flush=True)
    print('complete',len(snap),lock(here/'release_predictions.json',dict(plan=plan,records=snap)),flush=True)
if __name__=='__main__':main()
