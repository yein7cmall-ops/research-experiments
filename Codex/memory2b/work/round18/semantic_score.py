from extract import ROOT,get,sha,stable
import random
def main():
    lock=get(ROOT/'semantic_lock.json')
    for k,h in lock.items():
        if (ROOT/k).exists():assert sha(ROOT/k)==h
    decisions=[]
    for first in range(1,101,20):decisions.extend(get(ROOT/f'audit_{first}.json'))
    assert len(decisions)==100 and all(z in ('00','01','10','11') for z in decisions)
    stable(ROOT/'semantic_commit.json',dict(labels=decisions,protocol=sha(ROOT/'semantic_lock.json')))
    d=get(ROOT/'semantic_key.json')
    q={u['id']:u for u in get(ROOT/'qa2_results.json')['rows']}
    out=[]
    for i,v in enumerate(decisions,1):
        uid=d[str(i)]['id'];flip=d[str(i)]['flip']
        a,b=v[::-1] if flip else v
        item=q[uid]['scores'];out.append(dict(id=uid,base=int(a),focused=int(b),before=item['base']['exact'],after=item['focused']['exact']))
    assert len({x['id'] for x in out})==100
    stats={k:sum(x[k] for x in out) for k in ('base','focused','before','after')}
    delta=[x['focused']-x['base'] for x in out];r=random.Random(1819)
    v=sorted(sum(r.choices(delta,k=100)) for i in range(10000))
    stats.update(win=delta.count(1),loss=delta.count(-1),ci=[v[249],v[9749]])
    stable(ROOT/'semantic_results.json',dict(summary=stats,rows=out));print(stats)
if __name__=='__main__':main()
