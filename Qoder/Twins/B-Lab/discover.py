"""Generate open-variable probes from experience without reading degree labels.
No language generation. Offline mode lists candidate scopes only, never answers a question.
"""
from itertools import combinations
from pathlib import Path
from link import snapshot,seal,need,query,ROOT
import argparse,json,time,os


def probes(rows,cutoff):
    # Collect all shared field intersections from cross-object event pairs.
    # A missing field is not a positive or negative observation.
    facts=snapshot(rows,cutoff);out={}
    for a,b in combinations(facts,2):
        u,v=a['record'],b['record']
        if u[:2]!=v[:2] or u[6]!=v[6] or u[2]==v[2]:continue
        shared=[x if x==y else 0 for x,y in zip(u[3:6],v[3:6])]
        if not any(shared):continue
        q=tuple(u[:2]+[0]+shared+[u[6],cutoff]);out.setdefault(q,set()).update([a['id'],b['id']])
    byid={r['id']:r['record'] for r in facts}
    for q,ids in sorted(out.items()):
        groups={byid[k][8] for k in ids}
        outside=[e['id'] for e in facts if e['record'][:2]==list(q[:2]) and e['record'][6]==q[6] and any(q[j] and e['record'][j] and e['record'][j]!=q[j] for j in range(3,6))]
        yield {'fields':list(q),'pair_members':sorted(ids),'independent_groups':len(groups),'possible_contrasts':sorted(outside),'ready':len(groups)>=2 and bool(outside)}


def plan(rows,cutoff):
    p=list(probes(rows,cutoff));return {'mode':'scope inventory only, no decisions','history_sha':seal(rows),'cutoff':cutoff,'sets':p}


def main():
    cmd=argparse.ArgumentParser();cmd.add_argument('--as-of',type=int,default=255);cmd.add_argument('--confirmed-lab',choices=['COM13']);a=cmd.parse_args()
    need(0<a.as_of<=255,'cutoff');rows=json.loads((ROOT/'episodes.json').read_bytes())['episodes'];spec=plan(rows,a.as_of)
    print(json.dumps(spec,ensure_ascii=False,indent=2))
    if not a.confirmed_lab:return
    tasks=[x['fields'] for x in spec['sets'] if x['ready']];need(tasks,'证据不足，未请求板端推断')
    # Freeze all probes before the first answer. No cherry-picking, no answers written back.
    folder=ROOT/('discovery_'+str(time.time_ns()));folder.mkdir()
    with (folder/'plan.json').open('x') as f:json.dump(spec,f);f.flush();os.fsync(f.fileno())
    ids=[]
    for i,q in enumerate(tasks):
        proof=query(rows,q,a.confirmed_lab);key=seal(proof);ids.append(key)
        with (folder/('decision_%04d.json'%i)).open('x') as f:json.dump({'sha256':key,'proof':proof},f);f.flush();os.fsync(f.fileno())
    with (folder/'complete.json').open('x') as f:json.dump({'plan_sha':seal(spec),'receipts':ids},f,indent=2)
    print(folder,len(ids))

if __name__=='__main__':main()
