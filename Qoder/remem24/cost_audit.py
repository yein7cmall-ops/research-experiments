"""Offline accounting from run artifacts. Does not call the old runner or access formal gold."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = ROOT/'runs'
OUT = RUNS/'decision_cost'


def require(condition, msg):
    if not condition:
        raise ValueError(msg)


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def rows(path):
    return list(map(json.loads, path.read_bytes().splitlines()))


def write_locked(path, obj):
    body=(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True)+'\n').encode()
    if path.exists():
        require(path.read_bytes()==body, 'immutable record differs: '+str(path))
    else:
        tmp=path.with_name(path.name+'.partial')
        with tmp.open('xb') as h:h.write(body)
        tmp.replace(path)


def blocks(name, field):
    d=RUNS/name; meta=d/'manifest.json'; lock=sha(meta); data=[]; seen=set()
    for p in sorted(d.glob('block*.json')):
        v=json.loads(p.read_bytes());require(v[field]==lock, 'broken block ID')
        require(p.stem[5:].isdigit() and int(p.stem[5:])==len(data),'missing or unordered block')
        for x in v['items']:
            k=tuple(x[0]) if field=='key' else tuple(x[:2]);require(k not in seen,'duplicate item');seen.add(k)
        data.append(v)
    require(data and seen,'no data')
    return data,lock


def historic(name):
    d=RUNS/name; batch,lock=blocks(name,'key')
    stored=json.loads((d/'manifest.json').read_bytes());require(stored['mode']=='class','unexpected run')
    items=[(k,z) for block in batch for k,z in block['items']]
    normal={(k[0],k[1]):'ABC'[max(range(3),key=z.__getitem__)] for k,z in items if k[2]=='direct'}
    require(set(normal)=={(k[0],0) for k,_ in items},'must have one direct record per question')
    if name=='FormalBase':actual={r['id']:r['pred'] for r in rows(d/'direct.jsonl')}
    else:actual={r['id']:r['direct'] for r in rows(d/'out.jsonl')}
    require(actual=={k[0]:v for k,v in normal.items()},'raw export not reconstructed')
    classes=Counter(k[2] for k,z in items); bins={}
    for label,arms in [('only_unneeded',{False}),('mixed',{False,True}),('only_direct',{True})]:
        parts=[v for v in batch if {k[2]=='direct' for k,z in v['items']}==arms]
        bins[label]=dict(blocks=len(parts),requests=sum(len(x['items']) for x in parts),
                         seconds=round(sum(x['seconds'] for x in parts),3),input_tokens=sum(x['inp'] for x in parts))
    return dict(manifest=lock,arms=dict(classes),total=len(items),needed_for_direct=len(normal),
                extra_over_one_direct=len(items)-len(normal),direct_recovered=True,time_bins=bins)


def recover_export(name, destination=None):
    d=RUNS/name; batch,lock=blocks(name,'lock');m=json.loads((d/'manifest.json').read_bytes())
    records={(i,k):v for block in batch for i,k,v in block['items']}
    expected={}
    for fn,h in m['source'].items():
        require(fn in ('dev_explicit.jsonl','dev_implicit.jsonl'),'unexpected input')
        p=ROOT/'train_dev'/fn;require(sha(p)==h,'input drift')
        for x in rows(p):
            require(x['id'] not in expected and len(x['memories'])==1,'unexpected input shape');expected[x['id']]=None
    require(set(records)=={(i,0) for i in expected},'cache not complete')
    require(all(v in ('A','B','C') for v in records.values()),'invalid cache')
    data=b''.join((json.dumps(dict(id=i,pred=records[i,0]),sort_keys=True)+'\n').encode() for i in sorted(expected))
    if destination:
        if destination.exists():require(destination.read_bytes()==data,'unexpected previous export')
        else:
            with destination.open('xb') as f:f.write(data)
    return data,len(expected)


def main():
    OUT.mkdir(exist_ok=True);sources={k:historic(k) for k in ('localDev','FormalBase')}
    recovered,n=recover_export('R11dev',OUT/'R11_repaired.jsonl');repeat,m=recover_export('R11dev2')
    require(recovered==repeat==(RUNS/'R11dev2/pred.jsonl').read_bytes(),'rerun not byte-identical')
    wrong=len({z['id'] for z in rows(RUNS/'R11dev/pred.jsonl')})
    # Timing and decision order cross-checked against this conversation's foreground output.
    # Report the sums of measured work, not GPU-seconds, billing or end-to-end saved time.
    correction_rework=sources['FormalBase']['extra_over_one_direct']+n
    pre=sources['localDev']['extra_over_one_direct']
    measured=sources['FormalBase']['time_bins']['only_unneeded']['seconds']+10.75
    g=json.loads((ROOT/'train_dev/key.json').read_bytes())
    dev={}
    for method,fn in [('end216','R01/end.jsonl'),('R02','R02/dev.jsonl'),('R04','R04/dev.jsonl'),('R11','R11dev2/pred.jsonl'),('R11gen','R11gen/pred.jsonl'),('R12b','R12b/pred.jsonl')]:
        answers=rows(RUNS/fn);require(len(answers)==len({v['id'] for v in answers})==216,'dev coverage')
        dev[method]=dict(Counter(g[v['id']]['split'] for v in answers if v['pred']==g[v['id']]['labels']))
    stale=json.loads((RUNS/'final_snapshot.json').read_bytes())['model_candidates']
    totals=dict(after_explicit_correction=correction_rework,prior_development_extra_vs_direct=pre,
                total_if_single_direct_from_start=correction_rework+pre,
                measured_after_correction_seconds_excluding_mixed=round(measured,3),
                measured_total_seconds_excluding_mixed=round(measured+sources['localDev']['time_bins']['only_unneeded']['seconds'],3))
    result=dict(audit_script=sha(Path(__file__)),historical_arms=sources,
                R11=dict(export_unique_ids=wrong,unique_cached=n,recovered_sha256=sha(OUT/'R11_repaired.jsonl'),
                         equal_to_rerun=True,rerun_samples=m,rerun_loop_seconds=10.75,timing_source='recorded R11dev2 completion output'),
                totals=totals,dev_crosscheck=dev,
                snapshot_correction=dict(note='Use these corrected associations, not the historical final_snapshot model labels.',
                    previous_names=list(stale),end216='R01 dev 58/58; no verified official score for this head',
                    end516='R03 dev 50/53; official 73/86',R04='adapter dev 48/47; official 72/53'),
                exclusions=['No cloud time or monetary estimates. No charge inferred from inactive gaps.',
                    'No mixed-batch time attributed to one arm. Seconds are recorded loop/batch durations, not a counterfactual saving.',
                    'R02/R04 early formal evaluations (600 records), failed runs, R11gen/R12b and other mechanism experiments not added to duplicate totals.',
                    'No count of measurements, raw agent tokens or overlapping task durations as extra model examples.'])
    write_locked(OUT/'audit.json',result);print(json.dumps(totals));print('reconstructed',n,'byte_equal',True,'dev',dev)

if __name__=='__main__':main()
