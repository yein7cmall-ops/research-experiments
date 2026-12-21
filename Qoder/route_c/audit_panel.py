"""Read-only cross-check of stored phase panel records, including negative results."""
from pathlib import Path
import sys,hashlib,json,collections

def sha(data):return hashlib.sha256(data).hexdigest()

def verify(d):
    if not __debug__:raise RuntimeError('assertions required')
    read=lambda n:(d/n).read_bytes()
    m=json.loads(read('summary.json'));locked=json.loads(read('design.json'))
    assert m['records']==sha(read('records.jsonl')) and m['design']==sha(read('design.json'))
    rows=[json.loads(v) for v in read('records.jsonl').splitlines()]
    plan={q['id']:q for q in locked['trials']};assert len(plan)==len(rows)==32 and set(plan)==set(q['id'] for q in rows)
    assert m['hardware_frames']==locked['hardware_frames']==0
    cells=collections.defaultdict(dict);seen=collections.Counter()
    for q in rows:
        assert all(q[k]==v for k,v in plan[q['id']].items()) and q['ok'],q['id']
        raw=read(q['id']+'.log');assert sha(raw)==q['trace'];text=raw.decode('ascii').splitlines()
        primary=[l.split() for l in text if l.startswith('record ')];other=[l.split() for l in text if l.startswith('reverse ')]
        assert len(primary)==len(other)==4
        phase=q['seed'];visits=[0,0]
        for t in range(18):
            if t<6 and (phase&0x3b0)!=0x30:visits[bool(phase&64)]+=1
            parity=(phase&0xb400).bit_count()%2;phase=(phase*2+parity)%65536
        assert phase==q['phase'] and visits==[3,3]
        seen[q['layout'],(phase//128)%8]+=1
        a=[];b=[]
        for i,(p,r) in enumerate(zip(primary,other)):
            assert int(p[1])==int(r[1])==i and int(p[8])==int(r[5])==phase
            assert int(p[7])==int(r[4])==int((phase&896)==0)
            assert q['scores'][i]==list(map(int,p[3:5]))
            x=int(p[5]) if p[6]=='1' else None;y=int(r[2]) if r[3]=='1' else None
            assert x==(q['directions'][i] if q['valid'][i] else None)
            a.append(x);b.append(y)
        # Check rollups from observed choices, not output success messages.
        assert a[2]==a[3] and b[2]==b[3]
        assert q['raw']==int(a[:2]==[0,1] and phase&896!=0)
        assert not q['strict'] or q['raw'] and q['sources'][:2]==['latency','latency']
        assert not q['reverse'] or b[:2]==[1,0] and phase&896!=0
        cells[q['layout']][q['seed']]=(q['strict'],q['reverse'],a[:2],b[:2],q['scores'][:2],q['sources'][:2])
    assert len(seen)==16 and set(seen.values())=={2}
    for k,v in cells.items():
        assert len(v)==16
        assert sum(p[0] and p[1] for p in v.values())==m['results'][k]['both']
        print(k,'both goals',m['results'][k]['both'],'of',len(v),'score ordering',sum(s[4][0][0]>s[4][0][1] and s[4][1][0]<s[4][1][1] for s in v.values()))
    first=cells['original'];other=cells['permuted'];assert set(first)==set(other)
    print('paired by seed, pass both layouts / only original / only permuted / neither',dict(collections.Counter((bool(a[0] and a[1]),bool(other[s][0] and other[s][1])) for s,a in first.items())))
    for key in ((True,True),(True,False),(False,False)):
        for s,v in sorted(first.items()):
            if (bool(v[0] and v[1]),bool(other[s][0] and other[s][1]))==key:
                print(hex(s),v,other[s]);break
    print('PASS: 32 raw logs, seed coverage, paired outputs, aggregate counts; not FPGA results')
if __name__=='__main__':verify(Path(sys.argv[1]))
