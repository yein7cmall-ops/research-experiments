from extract import ROOT,get,sha,load,stable
from attribution_v2 import confirmed_other
from learn_write import score
def regress():
    sets={}
    for u in load(ROOT/'write_training.json.gz'):
        sets.setdefault(u['split'],[]).append(dict(id=u['id'],q=u['q'],gold=u['gold'],base=u['required'],tokens=sum(x['response']['tokens'] for x in u['reads']),calls=len(u['reads'])))
    r=get(ROOT/'write_results.json')['sets'];r['special']=get(ROOT/'special_results.json')
    for k,case in r.items():
        index={z['id']:z['q'] for z in get(ROOT/(k+'_input.json'))}
        sets[k]=[dict(a,q=index[a['id']]) for a in case['rows']]
    result={}
    for k,rows in sets.items():
        for v in rows:
            v['patched']='ASK' if v['base']=='WRITE' and confirmed_other(v['q']) else v['base']
        result[k]=dict(base=score(rows,'base'),patched=score(rows,'patched'),changed=[v['id'] for v in rows if v['patched']!=v['base']])
        print(k,result[k]['base']['bad'],'->',result[k]['patched']['bad'],'good',result[k]['base']['good'],result[k]['patched']['good'])
    return result
if __name__=='__main__':
    stable(ROOT/'v2_dev.json',regress())
    stable(ROOT/'v2_lock.json',{k:sha(ROOT/k) for k in ('memory2b/store.py','reported.py','attribution_v2.py','v2_plan.json','v2_fit.py','v2_dev.json','write_freeze.json')})
