"""Independent audit of the experimental board's raw records (not origin attestation)."""
from pathlib import Path
from operator import xor
from functools import reduce
import json,hashlib,sys,collections,itertools,statistics
R=Path(__file__).resolve().parent
load=lambda p:json.loads(p.read_bytes())
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def frames(data):
    old=None
    for a,b in data:
        sent=bytes.fromhex(a);recv=bytes.fromhex(b)
        assert len(sent)==16 and len(recv)==27 and reduce(xor,sent)==reduce(xor,recv[2:])==0
        assert sent[:2]==bytes([105,150]) and recv[:7]==bytes([165,90])+b'BGRW2'
        assert sent[2:4]+sent[-1:]==recv[7:10];assert old is None or (old+1)%256==sent[3];old=sent[3]
        yield sent[2],int.from_bytes(sent[4:15],'little'),recv[10:26]

def weight(v):
    v=int.from_bytes(v[2:4],'little');return sum(int(f'{x:05b}',2)-32*int(x>=16) for x in [v&31,v>>5&31])

def audit_groups(f):
    d=load(f);total=0;groups=collections.defaultdict(list)
    for seed,block in d['frames'].items():
        first=None
        for arm,pairs in block.items():
            z=list(frames(pairs));total+=len(z);assert z[0][0]==24 and z[57][0]==19 and z[130][0]==19
            assert all(a==16 and b>>16==0 for a,b,_ in z[9:57]);assert not any(a==18 for a,b,_ in z)
            ids={b&65535:c[1] for a,b,c in z[1:9]};hist=collections.Counter(b for a,b,c in z[9:57]);assert sorted(hist.values())==[6]*8
            if first is None:first=ids,hist
            assert (ids,hist)==first
            edges={};index={}
            for i,(op,arg,res) in enumerate(z[58:122]):
                assert op==20 and arg==int.from_bytes(res[:2],'little');a,b=divmod(arg,32);index.setdefault(i//8,a);assert index[i//8]==a;edges[a,b]=weight(res)
            assert len(edges)==64 and len(index)==8
            expected=([0,4,1,5],[2,6,3,7]) if arm=='rebind' else ([0,1,2,3],[4,5,6,7])
            if arm=='reverse':expected=[g[::-1] for g in expected]
            successor={index[v]:index[g[(i+1)%4]] for g in expected for i,v in enumerate(g)}
            desired={frozenset(index[v] for v in g) for g in expected}
            adj={i:{j for j in range(8) if max(edges[i,j],edges[j,i])>=6} for i in range(8)}
            # Independent transitive closure, not flood fill.
            for i in adj:adj[i].add(i)
            for mid in range(8):
                for k in adj:
                    if mid in adj[k]:adj[k]|=adj[mid]
            recovered={frozenset(v) for v in adj.values()}==desired
            hits=[]
            for op,stim,c in z[122:130]:
                assert op==17 and stim not in ids
                matches=[v for x,v in ids.items() if (x^stim).bit_count()==1];assert matches==[c[1]]
                hits.append(int(bool(int.from_bytes(c[8:12],'little')&(1<<successor[c[1]]))))
            bridge=None
            if arm=='sequence':
                a,b=z[-3:-1];assert a[0]==b[0]==25 and a[1]^(b[1])==1<<(32+index[3]);dest=sum(1<<index[j] for j in expected[1]);bridge=bool(int.from_bytes(a[2][12:16],'little')&dest) and not int.from_bytes(b[2][12:16],'little')&dest and edges[index[3],index[4]]<6
            groups[arm].append((recovered,sum(hits),bridge))
    summary={k:[sum(x[0] for x in v),sum(x[1] for x in v),sum(bool(x[2]) for x in v)] for k,v in groups.items()}
    for arm,(n,h,b) in summary.items():
        s=d['results']['summary'][arm];assert s['exact']==n and s['successor']==h/128 and s.get('bridge',0)==b
    print('GROUPS [partitions/16, next/128, bridges/16]',summary,'frames',total)

def audit_transfer(f):
    d=load(f);summary={};total=0
    for seed,block in d['frames'].items():
        for arm,pairs in block.items():
            z=list(frames(pairs));total+=len(z);assert all(op!=18 for op,_,_ in z)
            ids={x&65535:c[1]for op,x,c in z[1:9]};assert len(ids)==8
            seen=set();freq=collections.Counter()
            for i in range(9,73,2):
                _,x,_=z[i];_,y,_=z[i+1];assert x>>48==1 and y>>16==0
                seen.add((ids[x&65535],ids[y]));freq.update([x&65535,y])
            success=0
            for n in range(4):
                idx=74+n*4;cue,trace,cut,direct=z[idx:idx+4];assert [a[0]for a in (cue,trace,cut,direct)]==[17,22,25,20]
                matches=[j for pat,j in ids.items() if (pat^cue[1]).bit_count()==1];assert cue[1] not in ids and matches==[cue[2][1]]
                start=matches[0];mid=(cut[1]>>32).bit_length()-1;finish=direct[1]%32
                assert (start,finish) not in seen and direct[1]//32==start and weight(direct[2])==0
                t=trace[2];steps=[int.from_bytes(t[k:k+4],'little')for k in (0,4,8)]
                valid=steps==[1<<start,1<<mid,1<<finish] and int.from_bytes(cut[2][12:16],'little')==0
                if arm in ('base','cross'):assert (start,mid) in seen and (mid,finish) in seen
                success+=valid
            summary[arm]=summary.get(arm,0)+success
    for k,n in summary.items():assert n==d['results']['summary'][k]['generalized']
    print('TRANSFER independent two-hop counts /64',summary,'frames',total)
if __name__=='__main__':
    for p in sys.argv[1:]:
        f=Path(p)
        if f.name.startswith('groups_'):audit_groups(f)
        elif f.name.startswith('transfer_'):audit_transfer(f)
        else:raise ValueError('unknown record')
