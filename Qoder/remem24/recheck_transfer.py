"""Independent R15 score check from the fixed local artifact tree. Standard library only."""
import json,hashlib,itertools,math,random,statistics
from collections import defaultdict,Counter
from pathlib import Path

D=Path(__file__).resolve().parent/'runs/R15'

def check(x):
    if not x:raise ValueError('integrity or recheck failed')


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def read(name):return json.loads((D/name).read_bytes())

def analyze():
    sig=read('seal.json');report=read('metrics.json')
    check(sig==report['seal'] and sha(D/'predictions.jsonl')==sig['predictions'] and sha(D/'lock.json')==sig['lock'])
    check(sha(D/'cache.json')==sig['cache'] and read('cache.json')['key']==sig['lock'])
    for path,ref in read('cache.json')['files'].items():check(sha(D/path)==ref)
    check(read('lock.json')['files']['protocol']==sha(D/'protocol.json'))
    arms=('relative','old','prototype','lexical_relative','lexical','global','unrelated')
    cells=set();score={k:defaultdict(list) for k in arms};trouble=unknown_actions=0
    for row in map(json.loads,(D/'predictions.jsonl').read_bytes().splitlines()):
        m,axis,polarity,feedback,x,y=row['id'];key=tuple(row['id'])
        check(key not in cells and set(row['arms'])==set(arms));cells.add(key)
        selected=(x,y)[axis];expected='adjust' if selected!=polarity else 'keep'
        for k,a in row['arms'].items():score[k][key[:4]].append((x,y,a==expected,a is None))
        trouble+=len(row['control_errors']);unknown_actions+=row['unrestricted']!='defer'
    check(cells==set(itertools.product(range(40),range(2),range(2),range(2),range(2),range(2))))
    check(trouble==0 and unknown_actions==0);out={}
    for arm,records in score.items():
        counts=Counter();materials=[0]*40
        for (m,axis,polarity,c),answers in records.items():
            check(len(answers)==4);materials[m]+=all(z[2] for z in answers)
            for x,y,correct,miss in answers:
                counts['correct']+=correct;counts['invalid']+=miss
                counts['diagonal' if x==y else 'novel' if x!=c else 'seen']+=correct
        published=report['stats'][arm]
        check((counts['correct'],counts['invalid'],counts['diagonal'],counts['novel'],materials)==(published['action_correct'],published['deferred'],published['anchor_correct'],published['novel_correct'],published['all_by_material']))
        out[arm]=dict(scores=dict(counts),tables=sum(materials),materials=materials)
    # Sensitivity only. Do not replace the pre-registered paired-cluster intervals.
    paired={}
    for ref in ('old','global','lexical_relative','prototype'):
        d=[a-b for a,b in zip(out['relative']['materials'],out[ref]['materials'],strict=True)]
        check(abs(sum(d)/320-report['vs'][ref]['delta'])<1e-10)
        possibilities=Counter({0:1})
        for x in d:
            step=Counter()
            for v,n in possibilities.items():step[v-x]+=n;step[v+x]+=n
            possibilities=step
        paired[ref]=dict(delta=sum(d)/320,wins=sum(x>0 for x in d),losses=sum(x<0 for x in d),
            exact_p_if_symmetric=sum(n for k,n in possibilities.items() if abs(k)>=abs(sum(d)))/2**40)
    return dict(independent_counts=out,sensitivity=paired,unknown_actions=unknown_actions,scope_errors=trouble,verified=sha(D/'metrics.json'))

if __name__=='__main__':
    result=analyze();p=D/'independent.json';body=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    if p.exists():check(body==p.read_bytes())
    else:
        with p.open('xb')as f:f.write(body)
    print('independent counts',[(k,v['tables'])for k,v in result['independent_counts'].items()]);print(result['sensitivity'])
