"""Offline, paired, no model calls. Strict R23 evidence match uses annotations only *after* the prediction seals."""
from collections import Counter,defaultdict
from pathlib import Path
import csv,sys,io,base64,zipfile,json
import numpy as np
from r23_acquire import D as S,h,J,put,read,RAW,ids
from r23_retrieve import candidates
D=Path('runs/R24')

def verify(d):
    seal=read(d/'seal.json');lock=read(d/'lock.json');pr=read(d/'results.json');assert seal['lock']==h(J(lock)) and seal['results']==h(J(pr)) and len(pr)==lock['n']
    assert all(a in ('A','B','C','D')for a in pr.values());return pr,lock

def withdrawal():
    assert h((S/'held/val.csv').read_bytes())==RAW
    label=read(S/'held/key.json');index=read(S/'index.json');pred={k:verify(S/k)[0]for k in ('local2','amd15')};acc=defaultdict(Counter);matched=[]
    with (S/'held/val.csv').open(encoding='utf8',newline='')as f:
        for r in csv.DictReader(f):
            k=ids(r)
            if k not in label or r['pref_type']!='ask_to_forget':continue
            hist=read(S/'hist'/(label[k]['person']+'.json'))['messages'];docs=candidates(hist)[0]
            original,revoked=[m['content'] for m in json.loads(r['related_conversation_snippet']) if m['role']=='user']
            first=hist.index(['user',original]);second=hist.index(['user',revoked]);assert first<second and 'forget'in revoked.lower()
            # Separate a matching source turn from the whole withdrawal text actually present in the prompt.
            squash=lambda s:' '.join(s.split());assert sum(x==second for x,*_ in docs)==1
            matched.append(k)
            for arm in ['union','contrast','revision']:
                rows=[docs[i] for i in index[k][arm]['selected']]
                prior=any(x==first for x,*_ in rows);full=any(x==second and squash(t)==squash(revoked) for x,t,*_ in rows)
                kind=('prior' if prior else 'no_prior')+'+'+('withdrawal' if full else 'no_withdrawal')
                for model,p in pred.items():
                    a=acc[model+'/'+arm];a['n']+=1;a[kind]+=1;a['hit/'+kind]+=int(p[index[k][arm]['id']]==label[k]['label']);a['full']+=int(full)
    assert len(matched)==51 and len(set(matched))==51
    doc=dict(counts=acc,script=h(Path(__file__).read_bytes()),warning='After-outcome annotation join. Prior means any excerpt from the annotated old turn; withdrawal requires the entire normalized annotated user message. MCQ results do not certify deletion or prove the cause of an error.')
    put(D/'retrieval_audit.json',J(doc));print('Exact posthoc',dict(acc['amd15/revision']))

def collect(digest):
    b=base64.b64decode(read(D/'amd_final24.json')['encoded'],validate=True);assert h(b)==digest
    d=D/'amd15';d.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(b))as f:
        names={'results.json','seal.json','lock.json','r24.log','gpu.jsonl'}|{f'group{j:04}.json' for j in range(48)}
        assert set(f.namelist())==names and len(f.namelist())==len(names) and sum(p.file_size for p in f.infolist())<5_000_000
        for name in f.namelist():put(d/name,f.read(name))
    assert h((d/'seal.json').read_bytes())in(d/'r24.log').read_text();put(d/'transfer.json',J(dict(digest=digest)))

def score(name):
    assert name in ('amd15','local2');d=D/name;spec=read(D/'spec.json');index=read(D/'held/index.json');old=read(S/'index.json');responses,lock=verify(d);archive,archivelock=verify(S/name);labels=read(S/'held/key.json')
    seal=read(d/'seal.json');assert lock['spec']==h(J(spec))and lock['config']==archivelock['config'] and spec['controls'][name]==h((S/name/'seal.json').read_bytes())
    assert spec['script']==h(Path('r24_full.py').read_bytes()) and h(J(index))==spec['index'] and len(index)==58 and len(responses)==116
    for f,digest in spec['files'].items():assert h((d.parent/f if f=='queue.json'else Path(f)).read_bytes())==digest
    assert h(J(old))==read(S/'spec.json')['index']and spec['csv_sha']==RAW
    for q in read(D/'queue.json'):assert h((D/'data'/(q['history']+'.json')).read_bytes())==q['history']
    groups=[];seen={}
    for i,e in enumerate(seal['group_hashes']):
        z=read(d/f'group{i:04}.json');assert h(J(z))==e and not set(z['rows'])&seen.keys()and z['lock']==seal['lock'];seen.update(z['rows']);groups.append(z)
    assert len(groups)==48 and responses==seen and set(responses)=={q for g in index.values()for q in g.values()}
    orig={ids(z):z for z in csv.DictReader(io.StringIO((S/'held/val.csv').read_bytes().decode('utf8')))if ids(z)in index}
    questions={r['id']:r for r in read(S/'queries.json')if r['id']in index}
    keys=sorted(index);people=sorted(set(labels[u]['person']for u in keys));assert len(people)==24 and people==read(S/'dataset.json')['sampled'][:24]
    for u in keys:assert questions[u]['choices']['ABCD'.index(labels[u]['label'])]==orig[u]['correct_answer']
    marked=np.array([labels[k]['group']=='ask_to_forget'for k in keys]);assert marked.sum()==13
    pid=np.array([people.index(labels[k]['person'])for k in keys]);idx=np.random.default_rng(2424).integers(0,24,(20000,24));denom=np.bincount(pid)[idx].sum(1)
    def ci(v,div=1):return np.quantile(np.bincount(pid,weights=v)[idx].sum(1)/denom,[.025/div,1-.025/div]).tolist()
    ok={};stats={};vs={}
    for arm in ['none','union','revision','full_user','full_all']:
        preds=[responses[index[u][arm]] if arm.startswith('full')else archive[old[u][arm]['id']]for u in keys];hit=np.array([c==labels[u]['label']for u,c in zip(keys,preds,strict=True)]);ok[arm]=hit
        stats[arm]=dict(n=58,correct=int(hit.sum()),withdrawal=int(hit[marked].sum()),other=int(hit[~marked].sum()),ci=ci(hit),letters=Counter(preds))
    for control in ['union','full_user']:
        v=ok['full_all'].astype(int)-ok[control].astype(int);interval=ci(v,2);vs[control]=dict(gain=float(v.mean()),sim95=interval,corrected=int((v>0).sum()),damaged=int((v<0).sum()),passed=bool(v.mean()>.02 and interval[0]>0))
    doc=dict(primary=name=='amd15',scorer=h(Path(__file__).read_bytes()),people=len(people),questions=len(keys),withdrawals=int(marked.sum()),stats=stats,vs=vs,passed=bool(all(r['passed']for r in vs.values())and stats['full_all']['withdrawal']>=stats['none']['withdrawal']),
        logical_tokens=lock['logical_tokens'],tokens=lock['tokens'],max_len=lock['max_len'],seconds=sum(x['seconds']for x in groups),peak=max(z['peak']for z in groups),warning='Validation pilot, not official benchmark results. All-role/user-only differ in token count. Cache-rounding sensitivity possible. MCQ is not a deletion audit.')
    put(d/'metrics.json',J(doc));print(name,[(k,v['correct'],v['withdrawal'])for k,v in stats.items()],vs,'pass',doc['passed'],'seconds',round(doc['seconds'],2),'peak',doc['peak'])
if __name__=='__main__':
    if sys.argv[1]=='audit':withdrawal()
    else:
        if len(sys.argv)==3:collect(sys.argv[2])
        score(sys.argv[1])
