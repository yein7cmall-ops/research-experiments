"""Recount held-out predictions and check each exclusion without retraining. Local only."""
from pathlib import Path
import hashlib,gzip,json,sys,statistics
from audit import HERE,load,sha,get,sets,split,summary,metrics,wrote,test_one
def run():
    meta=get(HERE/'audit_final_lock.json')
    previous=get(HERE/'audit_lock.json')
    old_code=(HERE/'audit.py').read_bytes().replace(b'**hit,pair=',b'**hit,both=').replace(b'audit_final_lock.json',b'audit_lock.json')
    assert hashlib.sha256(old_code).hexdigest()==previous['audit.py']
    assert all(v==meta[f] for f,v in previous.items() if f!='audit.py')
    for f,h in meta.items():assert sha(HERE/f)==h
    results=get(HERE/'result.json')
    assert results['lock']==sha(HERE/'audit_final_lock.json')
    assert results['writing']==wrote()
    for arm,items in results['writing'].items():
        assert len(items['detail'])==30 and items['counts']['total']==get(HERE/'v2_results.json')['totals'][arm]['ok']
    rows=load(HERE/'features.json.gz');allids={x['id'] for x in rows};assert len(allids)==len(rows)==470
    assert sorted(set(x['kind'] for x in rows))==sorted(get(HERE/'repeat0.json')['folds'])
    for seed,ref in enumerate(results['repeat']):
        z=get(HERE/f'repeat{seed}.json');new=[]
        assert z['seed']==seed
        for key,f in sorted(z['folds'].items()):
            a,b,c,m=split(rows,key,seed)
            assert m==f['block'] and m['shared_support']==0
            assert f['train']==[x['id'] for x in a] and f['validation']==[x['id'] for x in b]
            assert not set(f['train']) & set(f['validation'])
            for pool,partner in [(a,b),(a,c),(b,c)]:
                gold={r[k][i] for r in pool for i in r['gold'] for k in ['full','user']}
                allsrc={v for r in partner for k in ['full','user'] for v in r[k]}
                assert not gold&allsrc
                assert not {r[k][i] for r in partner for i in r['gold'] for k in ['full','user']}&{v for r in pool for k in ['full','user'] for v in r[k]}
                assert not {r['qhash'] for r in pool}&{r['qhash'] for r in partner}
            pred=[test_one(x,f['params']) for x in c]
            assert metrics(pred)==f['summary']
            new.extend(pred)
        assert {x['id'] for x in new}==allids and len(new)==len(allids) and new==z['rows']
        assert metrics(new)==ref==z['primary']
        assert metrics([x for x in new if x['old']=='test'])==z['previous350']
        print('Repeat',seed+1,z['primary']['counts'])
    agg={arm:[x['counts'][arm] for x in results['repeat']] for arm in results['repeat'][0]['counts']}
    print('Five holdout runs, same 470 test questions; not 2,350 independent questions.')
    for k,xx in agg.items():print(k,statistics.mean(xx),min(xx),max(xx))
    print('Matched groups',[(k,x['counts']['total'],x['counts']['all']) for k,x in results['writing'].items()])
    print('PASS 30 partitions and all item-level scores.')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('run without -O')
    run()
