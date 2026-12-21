"""Checks all counterexamples, including position of evidence, against an independent set partition."""
from protocol import *
import itertools,random,collections
sys.path.insert(0,str(D.parent/'checks'))
from audit import verify

def grouped(rows,q):
    eligible=[e for e in rows if e['record'][:2]==q[:2] and e['record'][7]<=q[7]]
    current=[e for e in eligible if e['record'][6]==q[6]]
    out=[]
    for t in range(1,8):
        columns=[i+3 for i in range(3) if t&(1<<i)];parts=collections.defaultdict(list)
        for e in current:
            tokens=tuple(e['record'][i] for i in columns)
            if all(tokens):parts[tokens].append(e)
        different=False;counter=[];seen=False
        for block in parts.values():
            for a,b in itertools.combinations(block,2):
                if a['record'][2]==b['record'][2]:continue
                seen=True
                if a['record'][-1]!=b['record'][-1]:
                    if a['record'][8]!=b['record'][8]:different=True
                    counter.append((a,b))
        if different:counter=[(u,v) for u,v in counter if u['record'][8]!=v['record'][8]]
        out.append(('insufficient_alone' if counter else 'not_refuted' if seen else 'no_comparable_pair',different,[[a['id'],b['id']] for a,b in counter]))
    shifts=[[a['id'],b['id']] for a,b in itertools.combinations(eligible,2) if a['record'][2:6]==b['record'][2:6] and all(a['record'][2:6]) and a['record'][6]!=b['record'][6] and q[6] in {a['record'][6],b['record'][6]} and a['record'][-1]!=b['record'][-1]]
    return out,shifts

def check(r,q,d):
    out,shifts=grouped(r,q)
    for (state,cross,valid),z in zip(out,d['tested'],strict=True):
        need(state==z['status'] and z['different_groups']==cross and z['witness'] in (valid or [[]]),(z,state,valid))
    need(d['different_periods_not_a_conflict'] in (shifts or [[]]),'bad temporal label')

def history():
    events=json.loads((D.parent/'replay/contexts.json').read_bytes())['reports'];ys=json.loads((D.parent/'replay/review.json').read_bytes())['decisions']
    return [dict(id=e['id'],record=[1,7]+e['x']+[1,e['when'],e['episode'],1,ys[e['id']][0]])for e in events]

def trials():
    bank=history();q=scope(1,7,1,7)
    for cutoff in range(1,8):yield 'prefix'+str(cutoff),bank,scope(1,7,1,cutoff)
    for group in sorted({e['record'][8] for e in bank}):yield 'drop'+str(group),[e for e in bank if e['record'][8]!=group],q
    yield 'reverse_order',bank[::-1],q
    yield 'no_contrast',[dict(id=e['id'],record=e['record'][:-1]+[3]) for e in bank],q
    yield 'empty',[],q
    v=lambda n,kind,level,epoch=1,rel=7,actor=1,group=1,arrive=2:dict(id='e'+str(n),record=[actor,rel,n,kind,6,2,epoch,arrive,group,1,level])
    u=v(1,3,1);w=v(1,3,3,epoch=2);w['id']='later'
    yield 'era_only',[u,w],q
    yield 'different_actor',[u,v(2,3,3,actor=2)],q
    yield 'different_relation',[u,v(2,3,3,rel=8)],q
    yield 'same_object_conflict',[u,dict(id='correction',record=u['record'][:-1]+[2])],q
    yield 'missing_class',[u,v(2,0,2)],q
    yield 'independent_source',[u,v(2,3,2),v(3,3,3,group=3)],q
    yield 'last_slot',[v(i,4,1,rel=2) for i in range(4,34)]+[u,v(2,3,2,group=2)],q
    rnd=random.Random(49001)
    for n in range(32):
        a=[]
        for i in range(1,rnd.randint(4,13)):
            a.append(dict(id='r'+str(i),record=[1,7,i,rnd.randrange(4),rnd.randrange(4),rnd.randrange(4),rnd.randint(1,2),rnd.randint(1,8),rnd.randint(1,5),1,rnd.randint(1,3)]))
        yield 'rand'+str(n),a,q

def packets():
    for name,r,q in trials():
        yield name,r,q,[(0,[17]*11),(1,[0]*11)]+[(2,e['record']) for e in r]+[(5,q),(5,q)]
    for case in json.loads((D.parent/'checks/simulated.json').read_bytes())['trace']:
        r=[dict(id=i,record=e)for i,e in enumerate(case['events'])];q=case['query'];yield 'v1_'+case['name'],r,q,[(1,[0]*11)]+[(2,e['record'])for e in r]+[(3,q+[0]*3)]*2

def audit(wire):
    result={};n=0
    for name,bank,q,ops in packets():
        replies=[]
        for op,data in ops:
            tx=send(op,n%256,data);rx=bytes.fromhex(wire[n]);reply=response(tx,rx);n+=1
            if op==0:need(reply[5:]==bytes(data),'probe')
            elif op==1:need(reply==bytes(16),'clear')
            elif op==2:need(reply[5:]==bytes(data),'bad echo')
            else:replies.append(reply)
        need(len(replies)==2 and replies[0]==replies[1],'non-deterministic')
        if name.startswith('v1_'):
            d=explain(replies[0],bank);verify([e['record'] for e in bank],q,d)
        else:
            d=decode(replies[0],bank);check(bank,q,d)
        result[name]=d
    need(n==len(wire),'frame count');return result

if __name__=='__main__':
    mode=sys.argv[1];p=D/'counter_simulation.json'
    if mode=='prepare':
        n=0
        with Path('wire.in').open('x') as out:
            for name,bank,q,ops in packets():
                for op,d in ops:out.write(send(op,n%256,d)[::-1].hex()+'\n');n+=1
        sys.exit()
    if mode=='capture':
        lines=Path('wire.log').read_text().splitlines();assert any(l.startswith('PASS') for l in lines)
        wire=[bytes.fromhex(l.split()[1])[::-1].hex()for l in lines if l.startswith('RX ')]
        result={'backend':'BLAB2 RTL simulation, not physical','results':audit(wire),'rx':wire}
        if not p.exists():
            with p.open('x') as out:json.dump(result,out,indent=2)
        else:assert result==json.loads(p.read_bytes())
    r=json.loads(p.read_bytes());d=audit(r['rx']);assert d==r['results']
    print('PASS: verified',len(d),'cases and',len(r['rx']),'serial frames',seal(d))
    for k in ['prefix2','prefix3','prefix7','drop3','era_only','independent_source']:
        print(k,[(a['mask'],a['witness'],a['different_groups']) for a in d[k]['tested'] if a['witness']],d[k]['different_periods_not_a_conflict'])
