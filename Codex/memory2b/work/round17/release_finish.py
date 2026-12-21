"""Resume early rows exactly and account for requests legitimately stopped before any 2B call."""
from release_run import *
from memory2b.gate import preflight
from memory2b.risk import softmax
from memory2b.check_cancel import review as earlier
def baseline(q,z):
    p,tag,gap=softmax(z['scores'])
    initial='CANCEL' if tag=='F' else ('WRITE' if tag=='T' and gap>=.10 else 'ASK')
    old=earlier(q,initial)
    return dict(action=old['action'],model_action=initial,gap=gap,tokens=z['tokens'],reason=old['reason'])
def finish():
    cp=get(here/'release_lock.json')
    for name,d in cp['files'].items():assert sha_file(here/'product/memory2b'/name)==d
    old_hash=sha_file(here/'release_run_plan.json')
    assert get(here/'release_run_plan.json')['data']==sha_file(here/'release_manifest.json')
    assert sha_file(here/'release_input.json')==get(here/'release_manifest.json')['input']
    plan=lock(here/'finish_plan.json',dict(original=old_hash,code=sha_file(Path(__file__)),note='The first runner stopped before row 21 because it expected at least one inference. Keep the recorded first 20 responses. For preflight ASK run old baseline separately and do not charge its tokens to the product. No prompts or policy changes.'))
    net=MiniCPM();results=[];capture=[];begin=time.monotonic()
    cache=here/'finish_parts';cache.mkdir(exist_ok=True)
    def reader(q):
        p=net(q);capture.append(dict(q=q,response=p));return p
    with tempfile.TemporaryDirectory(prefix='m2b-new-') as tmp,Memory(Path(tmp)/'memory.sqlite3',reader) as db:
        for i,row in enumerate(get(here/'release_input.json')):
            uid,q=row['id'],row['q'];capture.clear()
            orig=here/'release_parts'/(uid+'.json')
            saved=cache/(uid+'.json')
            if orig.exists():
                record=get(orig)
                assert record['plan']==old_hash and record['id']==uid and record['reads'][0]['q']==q
                assert baseline(q,record['reads'][0]['response'])['action']==record['old']['action']
                record['baseline_read']=record['reads'][0]['response']
            elif saved.exists():
                record=get(saved);assert record['id']==uid and record['plan']==plan
            else:
                if (here/'STOP').exists():raise InterruptedError
                db.set_permission(uid,True);db.remember(uid,'static','unaffected')
                out=db.propose(uid,'event','active',q,auto_commit=True,request_id='original')
                got=db.get(uid,'event');v=out['detail'];assert bool(got)==(out['action']=='COMMITTED')
                if not capture:assert preflight(q) and v['tokens']==0 and out['action']=='ASK'
                base=capture[0]['response'] if capture else net(q)
                old=baseline(q,base)
                action='WRITE' if got else out['action']
                assert old['action']==action or action=='ASK'
                if got:assert db.withdraw(uid,'event',got['version']) is None
                assert db.get(uid,'static')['value']=='unaffected'
                assert sum(w['response']['tokens'] for w in capture)==v['tokens']
                record=dict(plan=plan,id=uid,reads=capture.copy(),baseline_read=base,old=old,decision=v,written=bool(got))
                lock(saved,record);time.sleep(.025)
            results.append(record)
            if i%36==35:print(i+1,'single requests',sum(len(x['reads']) for x in results),'product calls',round(time.monotonic()-begin,2),flush=True)
    print('done',len(results),lock(here/'release_predictions.json',dict(plan=plan,records=results)),flush=True)
if __name__=='__main__':finish()
