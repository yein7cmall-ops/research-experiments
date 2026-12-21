"""Read only sealed R16 outputs, then score all arms; no new training or inference."""
from collections import Counter
import json,os
import numpy as np
from revise_stream import D,ROOT,STAGES,ARMS,read,rows,validate,ensure,fingerprint,dump,stable
from score import load_gold,unique_object


def changes(y,new,old):
    y,new,old=map(np.asarray,(y,new,old))
    ensure(y.shape==new.shape==old.shape and y.ndim==1 and len(y)>0,'wrong denominator')
    ensure(all(np.isin(x,list('ABC')).all() for x in (y,new,old)),'invalid decision')
    correct=new==y;base=old==y
    f1=[];recall={}
    for k in 'ABC':
        denom=int((y==k).sum());ensure(denom>0,'absent class')
        tp=int(((y==k)&correct).sum());recall[k]=tp/denom;f1.append(2*tp/(denom+int((new==k).sum())))
    return dict(n=len(y),correct=int(correct.sum()),accuracy=float(correct.mean()),reference=int(base.sum()),
        gained=int((correct&~base).sum()),lost=int((base&~correct).sum()),recall=recall,macro_f1=float(np.mean(f1)),
        prediction_freq=dict(Counter(new.tolist())))


def paired(a,b,draws,tests=3):
    ensure(a.shape==b.shape==(2,30,2),'prequential design broken')
    diff=(a.astype(float)-b.astype(float)).mean(axis=2)
    rep=(diff[0][draws[:,0,:]].mean(1)+diff[1][draws[:,1,:]].mean(1))/2
    alpha=.025/tests
    return dict(delta=float(diff.mean()),simultaneous_ci95=np.quantile(rep,[alpha,1-alpha]).tolist(),
                wins=int((diff>0).sum()),losses=int((diff<0).sum()),ties=int((diff==0).sum()))


def seal_check():
    key=validate();seal=read(D/'sealed.json');ensure(key==seal['lock'] and fingerprint(D/'cache.json')==seal['cache'],'wrong seal')
    before=fingerprint(D/'base_diag.json')
    for name,h in seal['outputs'].items():ensure(fingerprint(D/name)==h,'output drift '+name)
    for stage in STAGES:
        pre=read(D/(stage+'_before.json'));post=read(D/(stage+'_after.json'))
        ensure(pre['previous']==before and pre['lock']==key,'broken write order')
        ensure(post['before']==fingerprint(D/(stage+'_before.json')) and post['head']==fingerprint(D/(stage+'_heads.npz')),'wrong model')
        before=fingerprint(D/(stage+'_after.json'))
    return seal


def score_block(tag):
    group=read(D/(tag+'_train.json'));pre=read(D/(tag+'_before.json'))['pred'];post=read(D/(tag+'_after.json'))
    # Confirm that truth comes from a second, separately materialized training export.
    second=read(ROOT/'private/rich_train_key.json')
    ids=[i for r in group for i in r['ids']];truth=[second[k]['labels'] for k in ids];ensure(len(set(ids))==len(ids)==180 and truth==list('ABC')*60,'wrong matched labels')
    for i,r in enumerate(group):
        verify=[second[k]for k in r['ids']]
        ensure(len({x['cluster'] for x in verify})==1 and all(x['split'].endswith(r['form'])for x in verify),'incorrect pairing')
    ensure(all(set(preds)==set(ARMS) and all(set(p)==set(ids) for p in preds.values()) for preds in (pre,post['train'])),'item alignment')
    base=[pre['fixed'][k]for k in ids];res={};shape={}
    for arm in ARMS:
        current=[pre[arm][i]for i in ids];after=[post['train'][arm][i]for i in ids];cells={}
        for r in group:
            k=(r['group'],r['form']);ensure(k not in cells,'duplicate cluster/style')
            cells[k]=all(pre[arm][i]==second[i]['labels'] for i in r['ids'])
        shape[arm]=np.array([[cells[n,form]for form in ('explicit','implicit')]for n in range(30)])
        res[arm]=dict(pre=changes(truth,current,base),post=changes(truth,after,current),
                all3=shape[arm].sum(0).tolist(),by_style={f:changes([second[i]['labels']for i in ids if second[i]['split'].endswith(f)],
                    [pre[arm][i] for i in ids if second[i]['split'].endswith(f)],[pre['fixed'][i]for i in ids if second[i]['split'].endswith(f)]) for f in ('explicit','implicit')})
    ensure(pre['fixed']==post['train']['fixed'],'unchanged policy moved')
    if tag=='home':ensure(all(pre['fixed']==pre[x] for x in ARMS),'baseline test failed')
    check=post['audits']['protected'];p=res['protected']['post']
    ensure(check['monitored_flips']==0 and check['newly_correct']==p['gained'] and check['regressed']==p['lost'],'anchor audit')
    return dict(policies=res,write_audit=post['audits']),shape


def diagnostics():
    old={k:v for k,v in read(ROOT/'train_dev/key.json').items() if v['split'].startswith('dev_')}
    for name in ['transfer_key','unseen_policy_key']:
        data=read(ROOT/('private/'+name+'.json'));ensure(not set(old)&set(data),'duplicate diag key');old.update(data)
    outputs={};ref=read(D/'base_diag.json')['fixed'];ensure(set(ref)==set(old) and len(ref)==414,'diagnostic coverage')
    other={x['id']:x['pred'] for x in rows(ROOT/'runs/R01/end.jsonl')};ensure(len(other)==216,'end216')
    for tag in STAGES:
        states=read(D/(tag+'_after.json'))['diag'];ensure(set(states)==set(ARMS) and states['fixed']==ref,'changed diagnostic base');out={}
        for arm,pred in states.items():
            ensure(set(pred)==set(old),'diagnostic keys');by={}
            for k in sorted(set(v['split']for v in old.values())):
                ids=[i for i,v in old.items()if v['split']==k];y=[old[i]['labels'] for i in ids];guess=[pred[i]for i in ids]
                by[k]=changes(y,guess,[ref[i]for i in ids]);
                if k.startswith('dev_'):by[k]['versus_end216']=changes(y,guess,[other[i]for i in ids])
            out[arm]=by
        outputs[tag]=out
    return outputs


def main():
    os.chdir(ROOT);seal=seal_check();stages={};cases=[]
    for tag in STAGES:
        stages[tag],grid=score_block(tag)
        if tag!='home':cases.append(grid)
    totals={};tensors={}
    for arm in ARMS:
        z=np.stack([v[arm]for v in cases]);tensors[arm]=z
        totals[arm]=dict(triples=int(z.sum()),total=int(z.size),by_style=z.sum((0,1)).tolist(),
              hits=sum(stages[tag]['policies'][arm]['pre']['correct']for tag in STAGES[1:]),n=360,
              hits_by_style={f:sum(stages[tag]['policies'][arm]['by_style'][f]['correct']for tag in STAGES[1:])for f in ('explicit','implicit')})
    draws=np.random.default_rng(1616).integers(0,30,(20000,2,30));contrasts={a:paired(tensors['protected'],tensors[a],draws) for a in ARMS[1:]}
    diagnostics_by_stage=diagnostics();z=diagnostics_by_stage['work']['protected']
    gates={k:v['delta']>.02 and v['simultaneous_ci95'][0]>0 for k,v in contrasts.items()}
    gates.update(both_dev_above_reference=all(z[k]['accuracy']>.557 for k in ('dev_explicit','dev_implicit')),
             no_transfer_drop=all(row['correct']>=row['reference']for k,row in z.items() if not k.startswith('dev_')),
             corrected_each=all(v['write_audit']['protected']['newly_correct']>0 for v in stages.values()),
             anchors_unchanged=all(v['write_audit']['protected']['monitored_flips']==0 for v in stages.values()),
             no_style_regression=all(x>=y for x,y in zip(totals['protected']['by_style'],totals['fixed']['by_style'])) and
               all(totals['protected']['hits_by_style'][k]>=totals['fixed']['hits_by_style'][k] for k in ('explicit','implicit')))
    result=dict(seal=fingerprint(D/'sealed.json'),stages=stages,primary=totals,paired=contrasts,diagnostics=diagnostics_by_stage,
        gate=gates,continue_pilot=all(gates.values()),official_eligible=False,note='Only labeled synthetic corrections to a fixed head. No conflicting reversals or user text extraction. Two source blocks, 60 requests. No claim of SOTA.')
    stable(D/'metrics.json',dump(result))
    for name in STAGES:
        v=stages[name];print(name,'protected',v['write_audit']['protected'],'free old misses',v['write_audit']['free']['monitored_flips']);print('diag',[(k,x['correct'],x['reference'],x['gained'],x['lost'])for k,x in diagnostics_by_stage[name]['protected'].items()])
    print('prequential',totals);print('intervals',contrasts);print('decision',gates,all(gates.values()))

if __name__=='__main__':main()
