from extract import ROOT,sha,get,stable,load
from reported import reporter_only,AttributionMemory
from learn_write import score
def regression(root=ROOT):
    sets={}
    for u in load(root/'write_training.json.gz'):
        sets.setdefault(u['split'],[]).append(dict(id=u['id'],q=u['q'],gold=u['gold'],base=u['required'],tokens=sum(x['response']['tokens'] for x in u['reads']),calls=len(u['reads'])))
    r=get(root/'write_results.json')['sets']
    for k,case in r.items():
        index={z['id']:z['q'] for z in get(root/(k+'_input.json'))}
        sets[k]=[dict(a,q=index[a['id']]) for a in case['rows']]
    result={}
    for k,rows in sets.items():
        for v in rows:
            v['special']='ASK' if v['base']=='WRITE' and reporter_only(v['q']) else v['base']
        result[k]=dict(base=score(rows,'base'),special=score(rows,'special'),changed=[v['id'] for v in rows if v['special']!=v['base']])
        print(k,result[k]['base']['bad'],'->',result[k]['special']['bad'],'good',result[k]['base']['good'],result[k]['special']['good'])
    return result
if __name__=='__main__':
    r=regression()
    stable(ROOT/'special_dev.json',r)
    stable(ROOT/'special_lock.json',{k:sha(ROOT/k) for k in ('memory2b/store.py','reported.py','attribution_plan.json','freeze_special.py','special_dev.json','write_freeze.json')})
