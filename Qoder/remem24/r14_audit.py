"""Independent offline arithmetic and post-hoc error decomposition of R14.
Reads sealed artifacts only. No training or prediction changes. Uses standard library.
In an unpacked kit this file resides beside protocol.json (no directory layout needed).
"""
from collections import Counter,defaultdict
import json,hashlib,itertools,math,statistics
from pathlib import Path

BASE=Path(__file__).resolve().parent
D=BASE if (BASE/'protocol.json').exists() else BASE/'runs/R14'

def verify(test,what):
    if not test:raise ValueError(what)

def record(name):return json.loads((D/name).read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def bigrams(s):
    words=[c for c in s if c.isalnum()]
    return set(zip(words,words[1:]))

def summarize():
    spec=record('protocol.json');lock=record('lock.json');seal=record('pred_seal.json');official=record('metrics.json')
    verify(sha(D/'protocol.json')==lock['files']['protocol'],'protocol')
    verify(sha(D/'lock.json')==seal['lock'] and sha(D/'gpu_seal.json')==seal['gpu'],'generation lock')
    verify(sha(D/'predictions.jsonl')==seal['predictions'] and seal==official['seal'],'records changed')
    groups=[]
    for k,n in spec['sources'].items():
        path=D/(k+'.jsonl');path=path if path.exists() else D.parent/path.name
        verify(sha(path)==lock['files'][k],k);cases=list(map(json.loads,path.read_bytes().splitlines()));verify(len(cases)==n,k)
        groups.extend(cases)
    verify(len(groups)==24,'n groups')
    methods=('contrast','nearest','lexical','ridge','latest','flip_latest');metrics={}
    cells={};records=list(map(json.loads,(D/'predictions.jsonl').read_bytes().splitlines()))
    for r in records:
        key=tuple(r[k] for k in ['domain','material','factor','polarity','feedback','cell'])
        verify(key not in cells and set(r['outputs'])==set(methods),'duplicate or wrong systems');cells[key]=r
    verify(len(cells)==1536,'n cells')
    for domain in ('near','far'):
        count={k:Counter() for k in methods};strata=defaultdict(Counter);clusters=[];unknown=Counter()
        for i,g in enumerate(groups):
            complete=Counter();archived=set().union(*(bigrams(t) for dim in g['axes'] for t in dim['history']))
            for f,pol,c in itertools.product((0,1),repeat=3):
                hits=Counter()
                for a,b in itertools.product((0,1),repeat=2):
                    r=cells[domain,i,f,pol,c,str(a)+str(b)];v=(a,b)[f];target=g['values'][(pol+v)%2]
                    role='anchor' if a==b else ('example' if a==c else 'novel')
                    relevant=g['axes'][f];query=bigrams(relevant[domain][v]);is_match=bool(query&bigrams(relevant['history'][v]));any_match=bool(query&archived)
                    names=[('corresponding_pair' if is_match else 'no_corresponding_pair'),('any_history' if any_match else 'no_history_overlap')]
                    for key in names:strata[key]['n']+=1
                    for k,answer in r['outputs'].items():
                        correct=(answer==target);hits[k]+=correct;count[k]['action']+=correct;count[k][role]+=correct
                        for key in names:strata[key][k]+=correct
                    if role=='novel':
                        verify(r['open_known'] is None,'guessed with exact clauses')
                        unknown['answered' if r['open_text'] is not None else 'deferred']+=1
                    verify(not r['control_errors'],'control error')
                for k in methods:complete[k]+=int(hits[k]==4)
            clusters.append(dict(complete))
            for k in methods:count[k]['complete']+=complete[k]
        for k in methods:
            old=official['results'][domain]['scores'][k]
            for target,value in [('complete','complete'),('action','action_hits'),('anchor','anchor_hits'),('novel','opposite_hits'),('example','seen_offdiag_hits')]:
                verify(count[k][target]==old[value],'scorer discrepancy: '+k+' '+target)
        per=Counter(row['contrast'] for row in clusters)
        metrics[domain]=dict(recomputed_counts=count,full_tables_per_material=dict(per),unrestricted_unseen=unknown,
                 exploratory_bigram_strata=strata,above_nearest=sum(z['contrast']>z['nearest']for z in clusters),
                 same_nearest=sum(z['contrast']==z['nearest']for z in clusters),below_nearest=sum(z['contrast']<z['nearest']for z in clusters))
    verify(sum(r['unrestricted_unseen']['answered'] for r in metrics.values())==official['unrestricted_text']['unseen_guessed'],'uncertainty count')
    return dict(scope='Post-hoc diagnostic, dependent counterbalances; overlap based on true relevant phrase vs history. No new GPU calls.',
                metrics_sha=sha(D/'metrics.json'),raw_sha=seal['predictions'],results=metrics)

if __name__=='__main__':
    data=summarize()
    for k,v in data['results'].items():print(k,'verified',v['recomputed_counts']['contrast'],'all tables per material',v['full_tables_per_material'],'unknown',v['unrestricted_unseen'],'word strata',dict(v['exploratory_bigram_strata']))
    path=D/'audit.json';raw=(json.dumps(data,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    if path.exists():verify(raw==path.read_bytes(),'audit differs')
    else:
        with path.open('xb') as f:f.write(raw)
    print('Audit passed: 1536 rows, 24 material clusters, 6 fixed policies. No claim about real user learning.')
