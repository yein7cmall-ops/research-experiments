"""Independent truth-table scorer. Outputs are sealed before scoring. No model loading."""
from collections import Counter,defaultdict
import itertools,json,math,statistics
import numpy as np
from contrast_run import D,read,check,manifest,materials,filehash,pack,stable,unique

METHODS=('contrast','nearest','ridge','lexical','latest','flip_latest')
REFS=('nearest','ridge','lexical')
CELLS=('00','01','10','11')
# Fixed order of true choices on the four corners; not a call to the generator.
TABLE={ (0,0):'0011',(1,0):'0101',(0,1):'1100',(1,1):'1010' }


def sign_p(units):
    # Exact random sign test for integer count differences including ties.
    dist=Counter({0:1})
    for a in units:
        nd=Counter()
        for s,n in dist.items():nd[s+a]+=n;nd[s-a]+=n
        dist=nd
    return sum(k for x,k in dist.items() if abs(x)>=abs(sum(units)))/2**len(units)


def grader_key(r):
    return (r['material'],r['factor'],r['polarity'],r['feedback'],r['domain'],r['cell'])


def check_grid(items,groups):
    keys={grader_key(r) for r in items}
    required=set(itertools.product(range(groups),range(2),range(2),range(2),('near','far'),CELLS))
    check(keys==required and len(keys)==len(items),'missing, duplicate or shifted trial')
    check(all(set(r['outputs'])==set(METHODS) for r in items),'undeclared system')


def simple_similarity(cases):
    def tokens(s):
        t=''.join(x for x in s if x.isalnum());return {t[i:i+2] for i in range(len(t)-1)}
    def j(a,b):return len(a&b)/max(1,len(a|b))
    result={}
    for variant in ('near','far'):
        v=[j(tokens(axis['history'][i]),tokens(axis[variant][i]))for tag,r in cases for axis in r['axes'] for i in (0,1)]
        result[variant]=dict(n=len(v),mean=statistics.mean(v),median=statistics.median(v),zero=v.count(0))
    return result


def score(cases,records):
    check_grid(records,len(cases));found={};details={};open_result=Counter();alerts=Counter();identification=0
    for r in records:
        m,a,p,c,d,cell=grader_key(r);tag,case=cases[m];check(tag==r['source'],'source mismatch')
        choices=case['values'];target=choices[int(TABLE[a,p][CELLS.index(cell)])]
        observed=('01','10')[c];missing=('10','01')[c];held=cell==missing
        # Enumerate all four-bit rules that agree with the three examples.
        valid=[bits for bits in itertools.product((0,1),repeat=4) if all(bits[k]==int(TABLE[a,p][k]) for k in range(4) if CELLS[k]!=missing)]
        possible={choices[bits[CELLS.index(cell)]]for bits in valid}
        expected=next(iter(possible)) if len(possible)==1 else None
        identification+=r['open_known']!=expected
        check(set(r['open_second'])==set(choices),'missing alternative reality')
        identification+=sum(out!=(key if held else target) for key,out in r['open_second'].items())
        if held:open_result['unseen_defer' if r['open_text'] is None else 'unseen_guessed']+=1
        else:open_result['observed_correct' if r['open_text']==target else ('observed_defer' if r['open_text'] is None else 'observed_wrong')]+=1
        alerts.update(r['control_errors'])
        for name,pred in r['outputs'].items():
            check(pred in choices or pred is None,'malformed output');found[name,m,d,a,p,c,cell]=(pred==target,pred is None)
    n=len(cases);labels=[tag for tag,r in cases]
    groups=list(itertools.product(range(2),repeat=3));rng=np.random.default_rng(1407);draws=rng.integers(0,n,(20000,n));reports={}
    for domain in ('near','far'):
        metrics={};by_case={}
        for name in METHODS:
            stats=Counter();values=[];flips=[]
            for m in range(n):
                good=0;switch=0
                for a,p,c in groups:
                    bits={cell:found[name,m,domain,a,p,c,cell] for cell in CELLS}
                    good+=all(v[0] for v in bits.values())
                    stats['action_hits']+=sum(v[0] for v in bits.values());stats['abstentions']+=sum(v[1] for v in bits.values())
                    stats['opposite_hits']+=bits[('10','01')[c]][0];stats['seen_offdiag_hits']+=bits[('01','10')[c]][0]
                    stats['anchor_hits']+=bits['00'][0]+bits['11'][0]
                for p,c in itertools.product(range(2),repeat=2):
                    # Mirrored users must both get the opposite corner correct, not just respond to feedback.
                    switch+=all(found[name,m,domain,a,p,c,('10','01')[c]][0] for a in (0,1))
                values.append(int(good));flips.append(int(switch))
            by_case[name]=np.array(values,dtype=int)
            scores=by_case[name]/8;both=np.asarray(flips)/4
            metrics[name]=dict(**stats,actions=n*32,complete=sum(values),tables=n*8,full_rate=float(scores.mean()),
                full_ci95=np.quantile(scores[draws].mean(1),[.025,.975]).tolist(),anchor_n=n*16,opposite_n=n*8,
                complete_materials=values.count(8),failed_materials=values.count(0),both_users=sum(flips),both_users_n=4*n,
                both_users_rate=float(both.mean()),by_source={k:float(scores[np.asarray(labels)==k].mean())for k in sorted(set(labels))})
        comparisons={}
        for ref in REFS:
            delta=by_case['contrast']-by_case[ref];diff=delta/8
            comparisons[ref]=dict(delta=float(diff.mean()),simultaneous_interval=np.quantile(diff[draws].mean(1),[.025/3,1-.025/3]).tolist(),
                wins=int((delta>0).sum()),losses=int((delta<0).sum()),ties=int((delta==0).sum()),
                sign_p=sign_p(delta.tolist()),source_cluster_leave_out={key:float(diff[np.asarray(labels)!=key].mean())for key in sorted(set(labels))})
        reports[domain]=dict(scores=metrics,comparisons=comparisons)
        details[domain]=[dict(name=r['name'],source=tag,complete_out_of_8={name:int(v[i])for name,v in by_case.items()}) for i,(tag,r) in enumerate(cases)]
    f=reports['far']['scores'];c=reports['far']['comparisons'];guards={
        'absolute':f['contrast']['full_rate']>=.5,
        'anchors':f['contrast']['anchor_hits']>=f['nearest']['anchor_hits'],
        'scope_and_revision':not alerts,'identification':identification==0 and open_result['unseen_guessed']==0,
        **{'beats_'+k:v['delta']>.02 and v['simultaneous_interval'][0]>0 for k,v in c.items()}}
    return dict(results=reports,scope_alerts=dict(alerts),structural_identification_errors=identification,
        unrestricted_text={k:open_result[k] for k in ['unseen_defer','unseen_guessed','observed_correct','observed_defer','observed_wrong']},
        transfer_similarity=simple_similarity(cases),material_details=details,pass_conditions=guards,continue_method=all(guards.values()))


def main():
    meta,lock=manifest();pred=read(D/'pred_seal.json');check(pred['lock']==lock and pred['gpu']==filehash(D/'gpu_seal.json'),'lock mismatch')
    check(pred['predictions']==filehash(D/'predictions.jsonl'),'prediction hash')
    items=[json.loads(s,object_pairs_hook=unique)for s in (D/'predictions.jsonl').read_bytes().splitlines()];cases,_=materials()
    result=score(cases,items);result['seal']=pred;result['device']=read(D/'gpu_seal.json')['state'];result['unit']='material, 24; repeated counterbalances not independent'
    stable(D/'metrics.json',pack(result))
    for d,r in result['results'].items():
        print('DOMAIN',d)
        for n,v in r['scores'].items():print(n,'full tables',v['complete'],v['tables'],'actions',v['action_hits'],v['actions'],'anchor hits',v['anchor_hits'],'opposite',v['opposite_hits'],'both_users',v['both_users'],'abstentions',v['abstentions'])
        for n,v in r['comparisons'].items():print('vs',n,v['delta'],v['simultaneous_interval'],(v['wins'],v['ties'],v['losses']),'sign p',v['sign_p'])
    for k in ['unrestricted_text','scope_alerts','structural_identification_errors','transfer_similarity','pass_conditions','continue_method']:print(k,result[k])

if __name__=='__main__':main()
