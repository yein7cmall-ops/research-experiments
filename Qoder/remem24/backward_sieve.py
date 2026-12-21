"""Backward Causal Sieve (BCS).

Do not classify a sentence and immediately bind it. Enumerate globally coherent
reference graphs, replay each graph, then score the terminal proof backwards:
terminal state -> direct reasons/source -> referenced causes -> earlier records.
This is deliberately a single relational mechanism, not a vote or prompt ensemble.
"""
from __future__ import annotations
from dataclasses import dataclass
from collections import Counter
from copy import deepcopy
import argparse,json,math,re
from pathlib import Path
from worker import load,stable,dump,sha
from binding import clean,anchors
from track_run import parse_q,choose
import stategraph


@dataclass
class Hypothesis:
    events: list[dict]
    choices: list[dict]
    score: float


def text_evidence(text, scope, key, values):
    raw=clean(text); sc=clean(scope); ky=clean(key)
    hits=(3 if sc and sc in raw else 0)+(2 if ky and ky in raw else 0)
    value_hits=sum(2 for value in values if clean(value) in raw)
    cue=anchors(text,scope,key)
    return hits+value_hits, cue


def selected_for_slot(text,scope,key,values):
    raw=clean(text);sc=clean(scope);ky=clean(key)
    exact_scope=bool(sc and sc in raw);exact_key=bool(ky and ky in raw)
    value=sum(clean(v) in raw for v in values)
    # A value alone is insufficient when another object has the same option.
    return exact_scope and (exact_key or value == 1), exact_scope, exact_key, value


def target_kind(text, op):
    if op=='lift':return {'block'}
    if op!='undo':return set()
    if re.search(r'解除|解禁|放开|解冻|恢复',text):return {'lift'}
    if re.search(r'暂停|停用|冻结|禁用|禁止',text):return {'block'}
    if re.search(r'长期偏好|个人偏好|原偏好|常用选择',text):return {'set'}
    # A generic withdrawal can target a retract/rollback as well.
    return {'set','block','lift','retract','rollback'}


def relation_score(text, target_text, scope, key):
    a=anchors(text,scope,key);b=anchors(target_text,scope,key)
    common=a&b
    if not common:return 0.0
    unique=sum(len(x)**2 for x in common)
    return min(8.0, 0.5*unique+0.25*len(common))


def event_slots(h):
    return {e['id']:e for e in h.events}


def add_event(h, text, op, scope, key, values, pos):
    eid=f'e{pos}'
    evidence,signals=text_evidence(text,scope,key,values)
    addressed,owns,names,value=selected_for_slot(text,scope,key,values)
    options=[]
    # Always permit an irrelevant sentence to be left outside the query graph.
    options.append((None, -0.15 if evidence>=3 else 0.0, dict(action='skip',pos=pos,evidence=evidence)))
    if op in ('set','block'):
        if addressed:
            e={'id':eid,'op':op,'scope':scope,'key':key}
            if op=='set':
                vals=[v for v in values if clean(v) in clean(text)]
                if len(vals)==1:e['value']=vals[0]
                else:return options
            options.append((e,2.0+evidence,dict(action=op,pos=pos,evidence=evidence,signals=sorted(signals))))
        elif owns and (names or value):
            # Scope is named but the field/value is ambiguous: do not silently bind.
            options.append((None,-2.0,dict(action='ambiguous-skip',pos=pos,evidence=evidence)))
        return options
    if op not in ('lift','undo'):
        return options
    kinds=target_kind(text,op)
    for old in h.events:
        if old['op'] not in kinds:continue
        rel=relation_score(text,h.choices[int(old['id'][1:])-1]['text'],scope,key)
        if rel<=0 and owns:continue
        newop='lift' if op=='lift' else ('retract' if old['op']=='set' else 'rollback')
        e={'id':eid,'op':newop,'scope':scope,'key':key,'ref':old['id']}
        score=1.0+evidence+rel
        options.append((e,score,dict(action=newop,pos=pos,ref=old['id'],evidence=evidence,relation=rel)))
    return options


def proof_closure(events, state):
    by={e['id']:e for e in events};need=set()
    if state.get('source'):need.add(state['source'])
    for reason in state.get('reasons',[]):
        if ':' in reason:need.add(reason.split(':',1)[1])
    closed=set()
    while need:
        eid=need.pop()
        if eid in closed or eid not in by:continue
        closed.add(eid);e=by[eid]
        if e.get('ref'):need.add(e['ref'])
    return closed


def terminal_score(h, texts, scope, key, opts, default):
    try:
        state=stategraph.apply(h.events,scope,key)
    except (ValueError,TypeError):return None
    try:pred=choose(state,opts,default)
    except ValueError:return None
    closed=proof_closure(h.events,state)
    selected=len(h.events);query_lines=sum(1 for t in texts if clean(scope) in clean(t) or clean(key) in clean(t))
    # Backward proof: reward a short, causally closed explanation and punish
    # selected records that never reach the terminal source/reason chain.
    closure_ratio=len(closed)/max(1,selected)
    unproved=selected-len(closed)
    counter=0
    for eid in closed:
        reduced=[e for e in h.events if e['id']!=eid]
        try:
            s2=stategraph.apply(reduced,scope,key);p2=choose(s2,opts,default)
            counter += (p2!=pred)
        except (ValueError,TypeError):counter += 1
    score=h.score+3.0*closure_ratio+0.7*counter-0.45*unproved
    if not h.events:score-=2
    return score,pred,state,closed


def solve(question,texts,ops,beam_size=256):
    scope,key,opts,default=parse_q(question);values=list(opts.values())
    beam=[Hypothesis([],[],0.0)]
    for pos,(text,op) in enumerate(zip(texts,ops,strict=True),1):
        next_beam=[]
        for h in beam:
            # choices are expanded using the already selected prefix; each
            # candidate graph therefore has globally valid backward references.
            for event,delta,choice in add_event(h,text,op,scope,key,values,pos):
                nh=Hypothesis(list(h.events),list(h.choices)+[dict(text=text,op=op,**choice)],h.score+delta)
                if event is not None:nh.events.append(event)
                next_beam.append(nh)
        next_beam.sort(key=lambda x:x.score,reverse=True);beam=next_beam[:beam_size]
    finals=[]
    for h in beam:
        result=terminal_score(h,texts,scope,key,opts,default)
        if result is not None:finals.append((result,h))
    if not finals:raise ValueError('no coherent terminal proof')
    finals.sort(key=lambda x:x[0][0],reverse=True);best,chosen=finals[0]
    return dict(pred=best[1],score=best[0],state=best[2],closed=sorted(best[3]),events=chosen.events,choices=chosen.choices,
                margin=(best[0]-finals[1][0][0] if len(finals)>1 else math.inf),graphs=len(finals))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('data',type=Path);ap.add_argument('ops',type=Path);ap.add_argument('out',type=Path);a=ap.parse_args()
    rows=load(a.data);pack={x['id']:x for x in map(json.loads,a.ops.read_bytes().splitlines())};assert set(pack)=={r['id'] for r in rows}
    result=[]
    for r in rows:
        x=solve(r['question'],r['memories'],pack[r['id']]['ops']);result.append(dict(id=r['id'],pred=x['pred'],score=x['score'],margin=x['margin'],graphs=x['graphs']))
    stable(a.out,b''.join(dump(x) for x in result));print('solved',len(result),'invalid',sum(x['pred']=='?' for x in result))
if __name__=='__main__':main()
