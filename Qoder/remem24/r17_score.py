"""Offline score only after the entire run is sealed. Unit of replication: authored material."""
from pathlib import Path
import sys,itertools,math,json
from collections import Counter,defaultdict
import numpy as np
from r17_engine import H,read,put,J

D=Path('runs/R17');ARMS=('before','records','witness','projected');SRC=('arts','making','service','study')

def lines(p):return list(map(json.loads,p.read_bytes().splitlines()))

def unpack(d):
    spec=read(D/'protocol.json');seal=read(d/'seal.json');lock=read(d/'lock.json')
    assert seal['lock']==H((d/'lock.json').read_bytes()) and spec['n']==lock['n']==seal['n']
    assert spec['builder']==H(Path('r17_prepare.py').read_bytes()) and spec['engine']==H(Path('r17_engine.py').read_bytes())
    for filename,digest in lock['files'].items():assert H((D/filename if filename.endswith('.json') else Path(filename)).read_bytes())==digest
    for k,sha in spec['inputs'].items():assert H((D/(k+'.jsonl')).read_bytes())==sha
    assert H((D/'queue.json').read_bytes())==spec['blind_sha'] and H((D/'index_local.jsonl').read_bytes())==spec['local_index_sha']
    queue={H(J(x))[:24]:x[0] for x in read(D/'queue.json')};answers={};sec=tokens=oom=peak=0;zero=Counter()
    assert len(seal['parts'])==len(list(d.glob('part*.json')))
    for i,h in enumerate(seal['parts']):
        p=d/f'part{i:05}.json';assert H(p.read_bytes())==h;chunk=read(p)
        assert chunk['start']==len(answers) and chunk['lock']==seal['lock']
        for idx,c,m in chunk['p']:
            assert idx not in answers and c in queue[idx] and len(c)==1 and math.isfinite(m) and m>=0
            answers[idx]=c
            if not m:zero[queue[idx]]+=1
        sec+=chunk['seconds'];tokens+=chunk['tokens'];oom=max(oom,chunk['oom']);peak=max(peak,chunk['peak'])
    assert len(answers)==spec['n'] and set(answers)==set(queue) and tokens==lock['tokens']
    traces=lines(d/'device.jsonl');gpu=[g['util_pct'] for a in traces if a['kind']=='sample' and a['state']['phase']=='forward' and a['state']['done']>0 for g in a['gpus'] if isinstance(g['util_pct'],(float,int))]
    perf=dict(device=lock['device'],model=lock['model'],inputs=len(answers),tokens=tokens,seconds=round(sec,3),items_per_s=round(len(answers)/sec,3),real_tokens_s=round(tokens/sec,2),max_GiB=peak,samples=gpu,mean_sample_pct=float(np.mean(gpu)) if gpu else None,oom=oom,tied=zero,chunks=len(seal['parts']))
    return answers,perf

def dev(index,answers):
    gold=read(Path('train_dev/key.json'));original={s['id']:s['direct']for s in lines(Path('runs/dev15/out.jsonl'))};result={}
    for f in ['explicit','implicit']:
        sub={u['source']:answers[u['id']]for u in index if u['arm']=='dev' and u['form']==f};assert len(sub)==108
        assert set(sub)=={k for k,v in gold.items() if v['split']=='dev_'+f};pan=Counter();rec=Counter();freq=Counter()
        for k,output in sub.items():
            g=gold[k];hit=output==g['labels'];pan[g['cluster']]+=int(hit);rec[g['labels']]+=int(hit);freq[output]+=1
        assert len(pan)==12
        result[f]=dict(correct=sum(pan.values()),n=108,per_class_of_36=rec,outputs=freq,panels_8_or_9=sum(c>=8 for c in pan.values()),perfect=sum(c==9 for c in pan.values()),pairs_same_as_archived15=sum(original[k]==v for k,v in sub.items()))
    return result

def evaluate(index,answers):
    states={};hits={};namemap={}
    for v in index:
        if v['arm']=='dev':continue
        key=(v['arm'],v['material'],v['feedback'],v['axis'],v['polarity'],v['where'],v['cell']);assert key not in states
        assert v['answer']=='XY'[int(v['cell'][v['axis']])^v['polarity']];assert SRC[v['material']//12]==v['source']
        states[key]=answers[v['id']];hits[key]=(states[key]==v['answer']);namemap[key]=v['id']
    assert len(hits)==9216
    rng=np.random.default_rng(1717);draws=np.hstack([rng.integers(i,i+12,(20000,12)) for i in range(0,48,12)])
    def ci(values,b=1):
        q=.025/b;return np.quantile(values[draws].mean(axis=1),[q,1-q]).tolist()
    stats={};bym={};metrics={}
    for arm in ARMS:
        per=np.zeros(48);c=Counter();ids=set()
        for i,f,a,p in itertools.product(range(48),['01','10'],[0,1],[0,1]):
            b=(arm,i,f,a,p);row=[hits[b+('new',k)] for k in ['00','01','10','11']];per[i]+=int(all(row))/8
            c['full']+=all(row);c['new_hits']+=sum(row);c['old_hits']+=sum(hits[b+('old',k)]for k in ['00','11']);c['opposite']+=hits[b+('new',f[::-1])]
            c['feedback_cell']+=hits[b+('new',f)];c['offdiagonal_pair']+=all(row[1:3]);c['all_one_action']+=len({states[b+('new',k)] for k in ['00','01','10','11']})==1
            for k in ('00','11'):
                old=hits[('before',i,f,a,p,'old',k)];new=hits[b+('old',k)];c['lost_old']+=old and not new;c['gained_old']+=new and not old
            if not a:
                for k in ('01','10'):
                    c['both_rules_correct']+=hits[b+('new',k)] and hits[(arm,i,f,1,p,'new',k)]
            for k in ('00','01','10','11'):ids.add(namemap[b+('new',k)])
        bym[arm]=per
        assert sum(per)*8==c['full'] and c['old_hits']==c['gained_old']-c['lost_old']+sum(w for key,w in hits.items() if key[0]=='before' and key[-2]=='old')
        stats[arm]=dict(c,full_rate=float(per.mean()),full_ci=ci(per),all_materials=int((per==1).sum()),failed_materials=int((per==0).sum()),material_rates=per.tolist(),by_source={s:float(per[12*j:12*j+12].mean())for j,s in enumerate(SRC)},unique_eval_prompts=len(ids))
    assert stats['before']['both_rules_correct']==0
    for base in ARMS[:-1]:
        v=bym['projected']-bym[base];w=int((v>0).sum());l=int((v<0).sum());s=min(w,l);interval=ci(v,3)
        metrics[base]=dict(gain=float(v.mean()),simultaneous_95=interval,wins=w,losses=l,ties=48-w-l,sign_p=min(1.,2.*sum(math.comb(w+l,j) for j in range(s+1))/2**(w+l)),leave_source_out=[float(np.delete(v,np.s_[i:i+12]).mean())for i in range(0,48,12)],beats=bool(v.mean()>.02 and interval[0]>0))
    gates={k:s['beats']for k,s in metrics.items()};gates.update(absolute=stats['projected']['full_rate']>=.70,replay=stats['projected']['old_hits']>=max(.95*768,stats['records']['old_hits']))
    return dict(arms=stats,vs=metrics,denominators=dict(materials=48,full=384,opposite=384,feedback_cell=384,offdiagonal_pair=384,new_hits=1536,old_hits=768,both_rules_correct=384),criteria=gates,pass_pilot=all(gates.values()),SOTA=False)

def run(name):
    assert name in ('local2','amd15');d=D/name;ans,perf=unpack(d);index=lines(D/'index_local.jsonl');assert {x['id']for x in index}==set(ans)
    evidence=evaluate(index,ans);evidence.update(primary=(name=='amd15'),dev=dev(index,ans),hardware=perf,seal=H((d/'seal.json').read_bytes()),scorer=H(Path(__file__).read_bytes()))
    put(d/'metrics.json',J(evidence));print(name,'perf',perf,'dev',evidence['dev']);
    for arm,s in evidence['arms'].items():print(arm,{k:s[k]for k in ['full','new_hits','offdiagonal_pair','opposite','old_hits','lost_old','gained_old','both_rules_correct','all_one_action','by_source']})
    print('vs',evidence['vs'],'pass',evidence['criteria'])
if __name__=='__main__':
    for name in sys.argv[1:]:run(name)
