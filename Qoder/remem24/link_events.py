"""R09: grounded relational projection of a frozen R06 sentence-op stream.
Extractive binding; no trajectory labels or paired data passed to project().
Holdout test uses the unaltered R06 operation recognizer (same parameter hash).
"""
from __future__ import annotations
from pathlib import Path
from collections import Counter
from dataclasses import dataclass
import argparse,json,re
from worker import load,dump,stable,sha
from binding import clean,anchors
from track_run import parse_q,choose
import stategraph

@dataclass(frozen=True)
class Mention:
    id:str
    op:str
    scoped:bool
    signal:frozenset
    ref:str|None=None


def need_type(text,op):
    if op=='lift':return {'block'}
    # The immediate object of an undo constrains which relation it can invalidate.
    tail=re.split('撤回|撤销|收回|作废|取消了',text,maxsplit=1)
    if len(tail)==1:return None
    s=tail[1]
    if re.search('撤回|撤销|收回|作废',s):return {'retract','rollback'}
    if re.search('解除|解禁|放开|解冻|恢复',s):return {'lift'}
    if re.search('暂停|停用|冻结|禁用|禁止',s):return {'block'}
    if re.search('长期偏好|个人偏好|原偏好|常用选择',s):return {'set'}
    return None


def resolve(prior,op,text,address,signals):
    target_type=need_type(text,op)
    candidates=[e for e in prior if (target_type is None or e.op in target_type) and
                (address is None or address==e.scoped)]
    if not candidates:return None
    count=Counter(g for e in candidates for g in e.signal & signals)
    # A name or a reason acts as a directed pointer. Generic overlaps shared by
    # many records have little value. Do not guess when several targets tie.
    def evidence(e):
        common=e.signal & signals
        return (max((len(g) for g in common if count[g]==1),default=0),
                sum(len(g)**2/count[g] for g in sorted(common)))
    candidates.sort(key=evidence,reverse=True)
    best=candidates[0]
    if len(candidates)>1 and evidence(best)==evidence(candidates[1]):return None
    if not (best.signal&signals) and address is None:return None
    return best


def project(q,texts,ops,by_value=True):
    scope,key,opts,default=parse_q(q);s=clean(scope);field=clean(key)
    events=[];prior=[];trace=[]
    for i,(text,op) in enumerate(zip(texts,ops,strict=True),1):
        if op=='skip':continue
        raw=clean(text);eid='e'+str(i);matches=[v for v in opts.values() if clean(v) in raw]
        owns=s in raw;names=field in raw;value=len(matches)==1
        addressed=owns and (names or (by_value and value))
        cue=text
        for v in opts.values():cue=cue.replace(v,' ')
        signals=frozenset(anchors(cue,scope,key));ref=None
        if op in ('undo','lift'):
            # A bare cause may apply even if neither literal slot string occurs.
            # A fully named source is linked before projecting it onto the queried slot.
            address=True if addressed else (False if names and not owns else None)
            target=resolve(prior,op,text,address,signals)
            if target is None:
                if address is False or (owns and not addressed and not value):
                    keep=False
                else:raise ValueError(f'{eid}: ambiguous edge')
            else:
                keep=target.scoped;ref=target.id
                if op=='undo':op='retract' if target.op=='set' else 'rollback'
        else:keep=addressed
        prior.append(Mention(eid,op,keep,signals,ref))
        trace.append(dict(id=eid,op=op,target=ref,object=owns,field=names,value=value,keep=keep))
        if not keep:continue
        event=dict(id=eid,scope=scope,key=key,op=op)
        if op=='set':
            if not value:raise ValueError(f'{eid}: unresolved choice')
            event['value']=matches[0]
        if ref:event['ref']=ref
        events.append(event)
    if not any(z['op']=='set' for z in events):raise ValueError('missing grounded preference')
    result=stategraph.apply(events,scope,key)
    overwrite=stategraph.apply_overwrite(events,scope,key)
    return dict(pred=choose(result,opts,default),overwrite=choose(overwrite,opts,default),state=result,events=events,links=trace)


def infer(r,t,by_value):
    try:return project(r['question'],r['memories'],t,by_value)
    except ValueError as exc:return dict(pred='?',overwrite='?',error=str(exc))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('op_job');ap.add_argument('job');a=ap.parse_args()
    if not (a.job.isidentifier() and a.op_job.isidentifier()):raise ValueError('job')
    d=Path('runs')/a.job;d.mkdir(exist_ok=True);up=Path('runs')/a.op_job
    seal=json.loads((up/'sealed.json').read_bytes());meta=json.loads((up/'manifest.json').read_bytes())
    for name,h in seal.items():assert sha((up/name).read_bytes())==h
    assert meta['source']==sha(a.data.read_bytes())
    assert seal['op_head.npz']==json.loads(Path('runs/R06/sealed.json').read_bytes())['op_head.npz']
    rows=load(a.data);cached=list(map(json.loads,(up/'trace.jsonl').read_bytes().splitlines()))
    op={t['id']:t['ops'] for t in cached};assert len(cached)==len(rows)==len(op) and set(op)=={r['id'] for r in rows}
    lock=dict(op_head=seal['op_head.npz'],input=meta['source'],operations=sha(dump(op)),
              plan='primary both-correct per pair vs R06; mask value for grounding ablation; overwrite with identical operations for replay effect. New author set is only holdout. All abstentions wrong.',
              scripts={f:sha(Path(f).read_bytes()) for f in ['link_events.py','binding.py','track_run.py','stategraph.py']})
    stable(d/'freeze.json',dump(lock));result=[]
    for row in rows:
        key=row['id'];own=infer(row,op[key],True);masked=infer(row,op[key],False)
        result.append(dict(id=key,**own,fields_only=masked['pred']))
    stable(d/'trace.jsonl',b''.join(map(dump,result)))
    for name in ('pred','overwrite','fields_only'):
        stable(d/(name+'.jsonl'),b''.join(dump(dict(id=x['id'],pred=x[name])) for x in result))
    stable(d/'seal.json',dump({f.name:sha(f.read_bytes()) for f in [d/'freeze.json',*sorted(d.glob('*.jsonl'))]}))
    print(a.job,'all',len(result),'invalid',sum(x['pred']=='?' for x in result))

if __name__=='__main__':main()
