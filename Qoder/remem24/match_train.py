"""Prepare physical TRAIN ONLY tuples. Check text overlaps against blind questions, never answers."""
import json,re,unicodedata
from collections import Counter,defaultdict
from pathlib import Path
from worker import load,dump,stable,sha

MECHANISMS=('scope','conflict','inert','option','detail','tradeoff','veto','identity','objective')


def normalize(s):return re.sub(r'[^\w]','',unicodedata.normalize('NFKC',s).casefold())


def records():
    keys=json.loads(Path('train_dev/key.json').read_bytes());groups=defaultdict(dict)
    for form in ('explicit','implicit'):
        rows=load(Path('train_dev/train_'+form+'.jsonl'))
        for r in rows:
            meta=keys[r['id']];assert meta['split']=='train_'+form
            rec=groups['a:'+r['question']].setdefault(meta['labels'],dict(q=r['question'],cause=-100))
            assert form not in rec;rec[form]=r['memories'][0]
    keys=json.loads(Path('private/teach_key.json').read_bytes())
    for r in load(Path('teach.jsonl')):
        meta=keys[r['id']];form=meta['split'].removeprefix('teach_');assert form in ('explicit','implicit')
        rec=groups['b:'+meta['cluster']].setdefault(meta['labels'],dict(q=r['question'],cause=-100))
        assert rec['q']==r['question'] and form not in rec;rec[form]=r['memories'][0]
    assert len(groups)==86
    for portion in ('home','art','work'):
        data=[json.loads(r) for r in Path('train_dev/interventions_'+portion+'.jsonl').read_bytes().splitlines()];assert len(data)==30
        for row in data:
            assert set(row)==set('qABC') and row['q'] and 'c:'+row['q'] not in groups
            for i,c in enumerate('ABC'):
                explicit,u1,a1,u2,a2,kind=row[c];cause=MECHANISMS.index(kind)
                assert cause//3==i and all(isinstance(z,str) and z.strip() for z in row[c])
                turns=[dict(role=role,content=text) for role,text in zip(['user','assistant']*2,[u1,a1,u2,a2],strict=True)]
                groups['c:'+row['q']][c]=dict(q=row['q'],cause=cause,explicit=explicit,implicit=json.dumps(turns,ensure_ascii=False))
    assert len(groups)==176
    data=[]
    for name,triple in sorted(groups.items()):
        assert sorted(triple)==list('ABC')
        z=[triple[k] for k in 'ABC']
        assert all(set(t)=={'q','cause','implicit','explicit'} for t in z)
        assert len({t['q'] for t in z})==(3 if name.startswith('b:') else 1)
        for form in ['explicit','implicit']:
            assert len({t[form] for t in z})==(1 if name.startswith('b:') else 3)
        data.append(z)
    return data


def ensure_disjoint(data,paths):
    qs={normalize(t['q']) for g in data for t in g};ms={normalize(t[f]) for g in data for t in g for f in ('implicit','explicit')}
    def grams(q):return {q[k:k+2] for k in range(len(q)-1)}
    left=[grams(q) for q in qs];stats={}
    for p in paths:
        rows=load(p);questions={normalize(r['question']) for r in rows};mem={normalize(m) for r in rows for m in r['memories']}
        assert not qs&questions and not ms&mem, 'exact train overlap: '+p.name
        right=[grams(q) for q in questions];sim=max(len(a&b)/max(1,len(a|b)) for a in left for b in right)
        assert sim<.65, 'review possible question collision before training: '+p.name
        stats[p.name]=dict(blind=sha(p.read_bytes()),max_char_bigram_jaccard=round(sim,4),questions=len(questions))
    return stats


def main():
    data=records();paths=list(Path('blind').glob('*.jsonl'))+list(Path('train_dev').glob('dev_*.jsonl'))+[Path('transfer_eval.jsonl')]
    assert len(paths)==7
    if Path('unseen_policy.jsonl').exists():paths.append(Path('unseen_policy.jsonl'))
    audit=ensure_disjoint(data,paths);d=Path('runs/R07data');d.mkdir(exist_ok=True)
    body=b''.join(map(dump,data));stable(d/'train.jsonl',body)
    hist=Counter(t['cause'] for group in data for t in group)
    stable(d/'isolation.json',dump(dict(method=sha(Path(__file__).read_bytes()),train=sha(body),groups=len(data),samples=6*len(data),aux_labels=hist,checks=audit)))
    print('train',len(data)*6,'groups',len(data),'reasons',hist,'max similarities',{k:v['max_char_bigram_jaccard'] for k,v in audit.items()})
if __name__=='__main__':main()
