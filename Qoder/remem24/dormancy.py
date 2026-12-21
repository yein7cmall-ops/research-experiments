"""Inspect delayed dependence in fixed, previously extracted event streams.
This does not draw predictions or use any questions, gold or paired labels.

For an original event i find the smallest set U of *other* events such that
withdrawing U vs U+{i} changes the final active/value output. All interventions
append legal rollback records. Invalid graph mutations are never counted as
influence. All subsets are evaluated once per trace, in a bounded finite domain.
"""
from collections import Counter
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import argparse, json
from stategraph import apply


def digest(data):return sha256(data).hexdigest()


def demand(ok,message):
    if not ok:raise AssertionError(message)


def effect(log):
    if not log:raise ValueError('need target slot')
    state=apply(log,log[0]['scope'],log[0]['key'])
    return state['active'],state['value']


def withdraw(log,indices):
    outcome=list(log);used={e['id'] for e in outcome}
    for k in sorted(indices):
        target=log[k];uid='cf:'+str(k)
        if uid in used:raise ValueError('intervention id collision')
        outcome.append(dict(id=uid,op='rollback',ref=target['id'],scope=target['scope'],key=target['key']))
    return outcome


def probe(log,mode='all'):
    if len({(e['scope'],e['key']) for e in log})!=1:raise ValueError('one projected slot required')
    if len(log)>14:raise ValueError('exponential exact audit capped at 14 events')
    if mode not in ('all','non_set','single'):raise ValueError('invalid intervention domain')
    ids=tuple(i for i,e in enumerate(log) if mode!='non_set' or e['op']!='set')
    limit=1 if mode=='single' else len(ids)
    values={}
    for n in range(limit+1):
        for u in combinations(ids,n):values[frozenset(u)]=effect(withdraw(log,u))
    base=values[frozenset()];witnesses=[];unresolved=0
    for i in ids:
        event=log[i];order=None;context=None
        for context_ids,val in values.items():
            if i in context_ids or len(context_ids)>=limit:continue
            if val!=values[context_ids|{i}]:
                order=len(context_ids);context=sorted(context_ids);break
        if order is None:unresolved+=1
        witnesses.append(dict(event=i,op=event['op'],order=order,context=context))
    # Contrast with the rejected deletion heuristic. This check is *outside* the
    # definition above; dangling references have no decision semantics.
    invalid=0;false_positive=0
    if mode=='all':
        for i in ids:
            reduced=[e for k,e in enumerate(log) if k!=i]
            try:apply(reduced,log[0]['scope'],log[0]['key'])
            except ValueError:
                invalid+=1
                false_positive+=values[frozenset([i])]==base
    return dict(witnesses=witnesses,interventions=len(values),unresolved=unresolved,
                deletion_invalid=invalid,deletion_invalid_but_no_immediate_effect=false_positive)


def summary(logs,mode):
    hist=Counter();ops=Counter();total=with_latent=all_zero=zero_hidden=0;invalid=spurious=0;sample=None
    for log in logs:
        result=probe(log,mode);total+=result['interventions'];ws=result['witnesses']
        invalid+=result['deletion_invalid'];spurious+=result['deletion_invalid_but_no_immediate_effect']
        immediate=any(x['order']==0 for x in ws);latent=any((x['order'] or 0)>0 for x in ws)
        with_latent+=latent;all_zero+=bool(ws) and not immediate;zero_hidden+=(not immediate and latent)
        for w in ws:
            key=str(w['order']) if w['order'] is not None else 'not_detected'
            hist[key]+=1
            if w['order']:
                ops[w['op']]+=1
                if not sample or sample['order']<w['order']:
                    # Only the operation topology and resulting activity leave the process.
                    indices={z['id']:k for k,z in enumerate(log)}
                    u=w['context'];event=w['event']
                    sample=dict(**w,topology=[[z['op'],indices.get(z.get('ref'))] for z in log],
                                active_now_vs_alone=[effect(log)[0],effect(withdraw(log,[event]))[0]],
                                active_if_context_vs_context_and_event=[effect(withdraw(log,u))[0],effect(withdraw(log,u+[event]))[0]])
    return dict(mode=mode,records=len(logs),tested_event_occurrences=sum(hist.values()),evaluated_subsets=total,
                first_effect_order=dict(hist),delayed_by_operation=dict(ops),records_with_delayed_effect=with_latent,
                no_immediate_effect=all_zero,none_now_but_effect_later=zero_hidden,invalid_simple_deletions=invalid,
                invalid_deletion_without_immediate_effect=spurious,example=sample)


def verify_distance_law(logs):
    """Cross-check all original events, including those not eligible as future context.
    Distribution refers to structural occurrence counts only, never independent draws.
    """
    from activation import distances
    from math import inf
    profiles={}
    for regime in ('all','only_blocks','no_context_change'):
        hist=Counter();shapes={};all_subsets=0;found=0
        for log in logs:
            permitted=[i for i,e in enumerate(log) if regime=='all' or (regime=='only_blocks' and e['op']=='block')]
            prices={e['id']:1 if i in permitted else None for i,e in enumerate(log)}
            result=distances(log,prices)
            demand(result.live[result.parent.index(-1)]==effect(log)[0], 'root differs')
            # A future event can remove known blockers, not necessarily edit the past.
            # In the restricted domain add lifts rather than rollback-of-block records.
            def contextual(U, toggle=None):
                if regime=='only_blocks':
                    changed=list(log)
                    for k in U:
                        old=log[k]
                        changed.append(dict(id='unlock:'+str(k),op='lift',scope=old['scope'],key=old['key'],ref=old['id']))
                else:changed=withdraw(log,U)
                return effect(changed if toggle is None else withdraw(changed,[toggle]))
            oracle=[inf]*len(log)
            for width in range(len(permitted)+1):
                for u in combinations(permitted,width):
                    all_subsets+=1
                    original=contextual(u)
                    for i in range(len(log)):
                        if i not in u and oracle[i]==inf and original!=contextual(u,i):oracle[i]=width
            demand(tuple(oracle)==result.depth, 'linear distance disagrees with exact intervention')
            keys=[]
            for i,k in enumerate(result.depth):
                witness=result.witness(i)
                if k==inf:demand(witness is None,'spurious witness')
                else:
                    demand(i not in witness and set(witness)<=set(permitted) and len(witness)==k,
                           'nonminimal or forbidden witness')
                    demand(contextual(witness)!=contextual(witness,i),'inactive witness');found+=1
                keys.append(str(k))
            hist.update(keys)
            # Dedup by tree with operation labels, ignoring object names and sibling order.
            def canonical(i):return (log[i]['op'],tuple(sorted(canonical(c) for c in result.children[i])))
            shape=canonical(result.parent.index(-1))
            demand(shapes.setdefault(shape,sorted(keys))==sorted(keys),'isomorphic trees disagree')
        profiles[regime]=dict(counts=dict(hist),subsets=all_subsets,verified_witnesses=found,
                              distinct_typed_trees=len(shapes),dedup_counts=dict(Counter(k for shape in shapes.values() for k in shape)))
    return profiles


def source(folder):
    directory=Path('runs')/folder;raw=(directory/'trace.jsonl').read_bytes()
    sealed=json.loads((directory/'seal.json').read_bytes())
    if digest(raw)!=sealed['trace.jsonl']:raise ValueError('changed archived source')
    rows=[json.loads(line).get('events') for line in raw.splitlines()]
    logs=[x for x in rows if x]
    return dict(source_sha256=digest(raw),n_rows=len(rows),no_graph=len(rows)-len(logs),
                analyses={mode:summary(logs,mode) for mode in ['all','non_set','single']})


def main():
    p=argparse.ArgumentParser();p.add_argument('--save',type=Path);a=p.parse_args()
    data={'contract':'Existing projected logs only. Future events: one or more new rollbacks of distinct original records. Signal: active/value. Reused diagnostic domain, not accuracy or a causal estimate about humans.',
          'code':{p:digest(Path(p).read_bytes()) for p in ('stategraph.py','dormancy.py','activation.py')},
          'sets':{name:source(name) for name in ['R09','R09shift']}}
    logs=[r['events'] for d in data['sets'] for r in map(json.loads,(Path('runs')/d/'trace.jsonl').read_bytes().splitlines()) if r.get('events')]
    data['independent_crosscheck']=verify_distance_law(logs)
    print('cancellation domains',data['independent_crosscheck'])
    for k,x in data['sets'].items():
        print(k,x['n_rows'],'no graph',x['no_graph'])
        for mode,met in x['analyses'].items():
            print(mode,'events',met['tested_event_occurrences'],'depths',met['first_effect_order'],'delayed traces',met['records_with_delayed_effect'], 'none now, some later',met['none_now_but_effect_later'])
        v=x['analyses']['all'];print('invalid naive deletion',v['invalid_simple_deletions'],'no direct effect among invalid',v['invalid_deletion_without_immediate_effect'],'example',v['example'])
    if a.save:
        raw=(json.dumps(data,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode()
        if a.save.exists():
            if a.save.read_bytes()!=raw:raise ValueError('immutable report differs')
        else:
            with a.save.open('xb') as f:f.write(raw)
if __name__=='__main__':main()
