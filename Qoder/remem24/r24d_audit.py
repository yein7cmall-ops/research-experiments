"""Pair R24d single-stream observations with its own short inputs; do not mix readings from earlier backends."""
import io,zipfile,csv,base64,json,sys
from pathlib import Path
from collections import Counter
import numpy as np
from r24_stable import H,J,put,read,uid,texts
from r23_acquire import ids,usercode,RAW
R=Path('runs');D=R/'R24d';S=R/'R23';O=D/'out'

def receive(label,hash_value,kind):
    b=base64.b64decode(read(D/(label+'.json'))['encoded'],validate=True);assert H(b)==hash_value
    dest=D/kind;dest.mkdir(exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(b))as f:
        files=f.namelist();assert len(files)==len(set(files))and sum(p.file_size for p in f.infolist())<5000000
        for k in files:
            assert k==Path(k).name and k.isascii() and k[0].isalpha()and k.endswith(('.json','.jsonl','.py','.log'))
            put(dest/k,f.read(k))
    put(dest/'transfer.json',J({'hash':hash_value,'source':label}));print('received',kind,len(files),len(b))

def verified(d,partial=False):
    spec=read(D/'spec.json');lock=read(d/'lock.json');proof=read(d/'check.json')
    assert H(J(spec))==lock['spec']and lock['n']==spec['n']==994 and lock['max_length']==33610 and [v[0]for v in proof]==[254,33610]
    assert all(v[2]==0 and len(v[1])==64 for v in proof)
    for path,v in spec['files'].items():assert H(Path(path).read_bytes())==v
    for path,v in spec['sources'].items():assert H((R/path).read_bytes())==v
    groups=texts(R);assert H(J([[tag,list(map(uid,g))]for tag,g in groups]))==spec['expected']
    if partial:
        pr=read(d/'short.json');assert H(J(pr))in (d/'r24d.log').read_text() and len(pr)==878
        assert set(pr)=={uid(s)for tag,g in groups if tag=='short'for s in g}
    else:
        seal=read(d/'seal.json');pr=read(d/'results.json')
        assert seal['lock']==H(J(lock))and seal['answers']==H(J(pr))and seal['check']==H(J(proof))and len(seal['parts'])==len(groups)
        assert H(J(seal)) in (d/'r24d.log').read_text()
        recovered={};total_tokens=0
        for i,((mode,g),partsha)in enumerate(zip(groups,seal['parts'],strict=True)):
            row=read(d/f'part{i:04}.json');assert H(J(row))==partsha and row['lock']==seal['lock'] and row['mode']==mode and row['seconds']>0
            assert set(row['answers'])==set(map(uid,g))and not (set(row['answers'])&set(recovered));recovered.update(row['answers']);total_tokens+=row['tokens']
        assert total_tokens==lock['tokens']and recovered==pr
        short=read(d/'short.json');assert len(short)==878 and short=={uid(s):pr[uid(s)] for tag,g in groups if tag=='short'for s in g}
        if (D/'partial/short.json').exists():assert short==read(D/'partial/short.json')
    assert all(v in ('A','B','C','D')for v in pr.values());return pr

def load_labels():
    frozen=read(S/'spec.json');dataset=read(S/'dataset.json');idx=read(S/'index.json');long=read(R/'R24/held/index.json');gold=read(S/'held/key.json')
    assert H(J(idx))==frozen['index']and H(J(long))==read(R/'R24/spec.json')['index'] and H((S/'held/val.csv').read_bytes())==RAW
    queries=read(S/'queries.json');assert H(J(queries))==dataset['query_hash']
    source={ids(row):row for row in csv.DictReader((S/'held/val.csv').open(encoding='utf8',newline=''))if ids(row)in idx}
    assert len(gold)==len(queries)==len(source)==264 and len(long)==58
    for r in queries:
        k=r['id'];row=source[k];label=gold[k];assert row['correct_answer']==r['choices']['ABCD'.index(label['label'])]and row['pref_type']==label['group'] and usercode(row['persona_id'])==label['person']
        if k in long:idx[k].update(long[k])
    return idx,long,gold

def evaluate(pr,long_mode):
    idx,long,gold=load_labels();keys=sorted(long if long_mode else gold);people=sorted({gold[u]['person']for u in keys});assert len(people)==(24 if long_mode else 96)
    target='full_all' if long_mode else 'revision';contrasts=['union','full_user'] if long_mode else ['none','union','contrast'];arms=['none','union','revision','full_user','full_all'] if long_mode else ['none','union','contrast','revision']
    hits={};metrics={};test={};pid=np.array([people.index(gold[u]['person'])for u in keys]);forget=np.array([gold[k]['group']=='ask_to_forget'for k in keys]);y=np.array([gold[k]['label']for k in keys]);n=len(people)
    draw=np.random.default_rng(2424 if long_mode else 2323).integers(0,n,(20000,n));den=np.bincount(pid)[draw].sum(1)
    def ci(z,m=1):return np.quantile(np.bincount(pid,weights=z)[draw].sum(1)/den,[.025/m,1-.025/m]).tolist()
    old_pr=read(S/'amd15/results.json');assert H(J(old_pr))==read(S/'amd15/seal.json')['results']
    for arm in arms:
        inp=[idx[k][arm] if arm.startswith('full')else idx[k][arm]['id']for k in keys];chosen=np.array([pr[u]for u in inp]);ok=(chosen==y);hits[arm]=ok
        metrics[arm]=dict(n=len(keys),correct=int(ok.sum()),ci=ci(ok),forget=int(ok[forget].sum()),other=int(ok[~forget].sum()),changed_from_original_backend=None if arm.startswith('full')else int((chosen!=np.array([old_pr[u]for u in inp])).sum()))
    for tag in contrasts:
        delta=hits[target].astype(int)-hits[tag].astype(int);interval=ci(delta,len(contrasts))
        test[tag]=dict(gain=float(delta.mean()),sim95=interval,new_correct=int((delta>0).sum()),new_wrong=int((delta<0).sum()),passed=bool(delta.mean()>(0 if tag=='contrast' else .02) and interval[0]>0))
    return dict(persons=n,questions=len(keys),withdrawals=int(forget.sum()),stats=metrics,vs=test,passed=all(q['passed']for q in test.values())and metrics[target]['forget']>=metrics['none']['forget'])

def main():
    which=sys.argv[1];assert which in ('partial','out','diagnostics')
    if len(sys.argv)==4:receive(sys.argv[2],sys.argv[3],which)
    if which=='diagnostics':return
    d=D/which;pr=verified(d,which=='partial');doc={'source':H(J(pr)),'method':H(Path(__file__).read_bytes()),'short':evaluate(pr,False),'official_sota':False}
    if which=='out':doc['long']=evaluate(pr,True)
    put(d/'metrics.json',J(doc))
    for tag in ['short','long']:
        if tag in doc:print(tag,[(k,v['correct'],v['forget'],v['changed_from_original_backend'])for k,v in doc[tag]['stats'].items()],doc[tag]['vs'],'pass',doc[tag]['passed'])
if __name__=='__main__':main()
