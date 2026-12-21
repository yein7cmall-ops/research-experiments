"""Independent check only; not callable from the hardware inference path."""
from pathlib import Path
import hashlib,itertools,json,sys
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent))
from link import frame,unpack,explain,snapshot,seal,need,validate


def derive(events,q):
    eligible={i:e for i,e in enumerate(events) if e[:2]==q[:2] and e[6]==q[6] and e[7]<=q[7] and e[9]==1}
    direct={i for i,e in eligible.items() if all(q[2:6]) and e[2:6]==q[2:6]}
    # Enumerate sets of attribute positions rather than reuse RTL bit tests.
    found={}
    for n in range(1,5):
        for ks in itertools.combinations(range(2,6),n):
            if not all(q[j] for j in ks):continue
            same={i for i,e in eligible.items() if all(e[j]==q[j] for j in ks)}
            other={i for i,e in eligible.items() if any(e[j] and e[j]!=q[j] for j in ks)}
            if any(len({eligible[i][j] for i in same})<2 for j in (2,8)):continue
            signs={eligible[i][-1] for i in eligible.keys()-other}
            if len(signs)!=1 or not any(eligible[i][-1] not in signs for i in other):continue
            k=sum(2**(j-2) for j in ks)
            found[k]=(same,other,next(iter(signs)))
    labels={eligible[i][-1] for i in direct} if direct else {v[2] for v in found.values()}
    status='unknown' if not labels else 'conflict' if len(labels)>1 else 'reported' if direct else 'hypothesis'
    return status,labels,found,direct


def verify(events,q,d):
    status,labels,rules,direct=derive(events,q)
    need(d['status']==status,'unjustified status')
    need(d['degree']==(next(iter(labels)) if len(labels)==1 else None),'unjustified strength')
    need(d['surviving_masks']==sum(1<<k for k in rules),'missing or extra rule')
    term=d['example_mask'];lat=[48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23]
    if rules:
        need(term==min(rules,key=lambda k:(lat[min(len(rules[k][0]),15)],k)),'bad example mask')
        need(d['first_spike']==lat[min(len(rules[term][0]),15)],'bad spike time')
    else:need(term==0 and d['first_spike']==241,'spurious activation')
    pos,neg=(direct,set()) if direct else rules[term][:2] if term else (set(),set())
    need(d['evidence']==sorted(pos) and d['outside']==sorted(neg),'unjustified source')


def receipt(path):
    z=json.loads(path.read_bytes());pr=z['proof'];need(z['sha256']==seal(pr),'modified receipt')
    rows=json.loads((D.parent/'episodes.json').read_bytes())['episodes'];need(seal(rows)==pr['history_sha'],'history changed')
    q=pr['input'];live=snapshot(rows,q[7]);need(pr['record_ids']==[e['id'] for e in live],'event list')
    log=pr['frames'];need(len(log)==len(live)+4,'missing exchanges');data=[];first=bytes.fromhex(log[0][0])[3]
    for n,(req,rx) in enumerate(log):
        req=bytes.fromhex(req);ans=unpack(req,bytes.fromhex(rx));seq=(first+n)%256
        if n==0:need(req==frame(0,seq,req[4:15]) and ans[5:]==req[4:15],'identify')
        elif n==1:need(req==frame(1,seq,bytes(11)) and ans==bytes(16),'clear')
        elif n<len(live)+2:
            row=live[n-2]['record'];need(req==frame(2,seq,row) and ans==bytes([n-1,0,0,0,0]+row),'record')
        else:need(req==frame(3,seq,q+[0,0,0]),'query with answer or changed query');data.append(ans)
    need(data[0]==data[1] and explain(data[0],live)==pr['decision'],'decision changed')
    verify([e['record'] for e in live],q,explain(data[0],[{'id':k} for k in range(len(live))]))
    print('Consistent replay; origin is not authenticated by a file digest.')

if __name__=='__main__':
    if len(sys.argv)>1:receipt(Path(sys.argv[1]));sys.exit()
    simulated=json.loads((D/'simulated.json').read_bytes())
    for item in simulated['trace']:
        verify(item['events'],item['query'],item['decision'])
    meta=json.loads((D.parent/'rtl/candidate.json').read_bytes())
    for n,digest in {**meta['inputs'],'lab.sbit':meta['bit']}.items():
        need(hashlib.sha256((D.parent/'rtl'/n).read_bytes()).hexdigest()==digest,n)
    rows=json.loads((D.parent/'episodes.json').read_bytes())['episodes'];validate(rows)
    print('PASS',len(simulated['trace']),'synthetic decisions, evidence, scopes, latencies and all design hashes. No board access.')
    print('Owner data:',len(rows),'records;',len({a['record'][8] for a in rows}),'source groups. Not a user test.')
