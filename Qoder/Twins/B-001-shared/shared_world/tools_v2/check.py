"""Independent scalar checks for recorded S-001 2D worlds."""
import gzip, sys
from pathlib import Path
if __package__:
    from . import workshop as s
else:
    import workshop as s

W,H,N=s.WIDTH,s.HEIGHT,s.CELLS
DIRS=((-1,0),(1,0),(0,-1),(0,1),(0,0))

def move(p,a):
    dx,dy=DIRS[a]
    return max(0,min(H-1,p//W+dy))*W+max(0,min(W-1,p%W+dx))

def choose(p,q,d,f,r):
    allowed=[a for a in range(4) if move(p,a)!=p]
    def delay(a):
        z=q[a]*(2*d-1)
        return s.LAT[max(4,min(38,20+((abs(z)+8191)//8192)*((z>0)-(z<0))))]
    explore=((r>>7)&7)==0
    if f<4 or (((r>>4)&3)==3 if explore else s.LAT[36-f]<min(map(delay,allowed))):return 4
    return min(allowed,key=lambda a:(0 if explore else delay(a),(a-(r>>2))%4))

def validate(res,log,boards):
    stats={}
    n=res['n'];steps=res['steps']
    assert s.geometry()==[[move(p,a) for a in range(5)] for p in range(N)]
    for b,arm in enumerate(s.ARMS):
        init=s.initial(res['first'],n);site=init[1];kinds=init[2:2+N];rules=init[2+N:2+2*N]
        start=2+3*N;tools=init[start:start+s.DEVICES];start+=s.DEVICES
        prev=None;cool=[0]*N;prior=[[-1]*6 for _ in range(N)]
        for i,p in enumerate(tools):prior[p]=[i,-1,0,-1,-1,-1]
        total=1 if arm=='solo' else n
        dirs=[0]*5;visits=[set() for _ in range(total)];updates=0;paths=[set() for _ in range(total)]
        for tick in range(1,steps+1):
            data=boards[tick-1][b];gust,loc=data[:2];assert loc==site
            tiles=[data[2+N+6*i:2+N+6*(i+1)] for i in range(N)]
            rows=[dict(zip(s.FIELDS,v,strict=True)) for v in log[tick-1][b][:total]]
            ids=[x[0] for x in tiles if x[0]>=0]+[e['hand'] for e in rows if e['hand']>=0]
            assert sorted(ids)==list(range(s.DEVICES))
            fresh=[max(0,c-1) for c in cool];claimed=set();edits=set()
            for j,e in enumerate(rows):
                p,m,t,f,d,r=[e[k] for k in ('p','mode','tool','fuel','demand','random')]
                if prev:
                    old=prev[j];assert (p,f,d)==(old['dest'],old['end'],old['demand']^(old['y']==old['demand']))
                else:assert p==init[start+j] and f==24
                assert prior[p]==[e[k] for k in ('device','bit','connected','writer','wrote','placed')]
                assert e['object']==kinds[p] and e['ready']==(cool[p]==0)
                assert m==choose(p,[e[k] for k in ('left','right','up','down')],d,f,r)
                assert e['neutral']==choose(p,[e[k] for k in ('rawL','rawR','rawU','rawD')],d,f,r)
                assert m==4 or move(p,m)!=p
                dest=p if m==4 else move(move(p,m),gust)
                assert dest==e['dest'] and 0<=dest<N
                dirs[m]+=1;updates+=e['state']!=0;visits[j].add(dest);paths[j].add(m)
                rule=rules[p]^(3 if p==site and tick>=res['flip'] else 0)
                def outcome(a):return -1 if a==4 else (a%2)^((rule>>(a//2))&1)
                assert e['y']==outcome(m) and e['removedY']==outcome(e['zero'])
                assert e['end']==(min(24,max(0,f-1)+6) if m==4 else f-4-e['cost']+4*e['bonus'])
                if e['bonus']:
                    assert p not in claimed and not cool[p] and e['y']==d
                    claimed.add(p);fresh[p]=12
                if 1<=t<=5:
                    assert p not in edits;edits.add(p)
                    if t==1:assert tiles[p][0]==-1 and e['hand']==e['device']
                    if t==2:assert tiles[p][5]==tick and e['hand']==-1 and tiles[p][0]==prev[j]['hand']
                    if t in (3,4):assert tiles[p][1]==t-3 and tiles[p][3:5]==[j,tick]
                    if t==5:assert tiles[p][2]==1-e['connected']
                if arm!='open' or tick>res['cut']:assert e['signal']==e['packet']==-1
                if e['signal']>=0:
                    src=prev[e['speaker']];q=src['p']
                    assert j!=e['speaker'] and src['packet']==e['signal'] and e['msgT']==tick-1
                    if e['route']:assert abs(prev[j]['p']%W-q%W)+abs(prev[j]['p']//W-q//W)==1 and src['connected']==1
                    else:assert q==prev[j]['p']
                if e['cross']:
                    writer=e['writer'];at=e['wrote']
                    assert e['witness'] and m!=e['zero'] and e['zero']<4 and e['removedY']!=e['y']
                    source=dict(zip(s.FIELDS,log[at-1][b][writer]))
                    assert source['p']==p and source['tool']==3+e['bit'] and source['device']==e['device'] and at>res['cut'] and writer!=j and rows[writer]['p']!=p
            assert fresh==data[2:2+N];cool=fresh;prior=tiles;prev=rows
        assert sum(dirs[:4])==res['arms'][arm]['moves']
        stats[arm]=dict(directions=dirs,active=total,updates=updates,bothAxes=sum(bool(a&{0,1}) and bool(a&{2,3}) for a in paths),visited=len(set.union(*visits)),checked=sum(dirs))
    return stats

def f01_reference():
    sys.path.insert(0,str(s.ROOT.parents[1]/'living/fast'))
    import model as F
    orig=[F.U.trace(F.sense(i,a,False)) for i in range(8) for a in (False,True)]+[F.U.trace((0,0,0,0))]
    assert [q[:2] for q in s.traces()]==[[a.flatten().tolist(),a.T.flatten().tolist()] for a in orig]
    assert s.LAT==F.E.lat and s.OBJECTS==list(F.H.OBJECTS)

def collect(seed=31001,n=32,steps=240,wind=False):
    if not __debug__:raise RuntimeError('Enable assertions for validation')
    assert s.sha((s.ROOT/'plan.json').read_bytes())==s.PLAN
    s.T.set_num_threads(1)
    result,log,boards=s.simulate(seed,1,n,steps,record=True,wind=wind)
    stats=validate(result,log,boards)
    result.update(checks=stats,source=s.sha((s.ROOT/'workshop.py').read_bytes()),protocol=s.PLAN)
    episode=dict(summary=result,fields=s.FIELDS,arms=s.ARMS,log=log,board=boards)
    return result,gzip.compress(s.pack(episode),compresslevel=5,mtime=0)

if __name__=='__main__':
    f01_reference()
    buffers,sizes=s.private_memory(2,3,'cpu')
    assert sum(x.nbytes for x in buffers.values())==2*3*sum(sizes.values())==2*3*696
    from unittest.mock import patch
    with patch.object(s,'MEMORY_CAP',695):
        try:s.private_memory(1,1,'cpu')
        except MemoryError:pass
        else:raise AssertionError('over-budget allocation allowed')
    result,data=collect()
    assert result['memory']['bytesPerAgent']==696
    assert result['sha']=='68c5e595eb25fba4dbe1220f6536149b329e69b5b1087fa547851748a5a6c281'
    assert result['sha']==s.simulate(31001,1,32,240)['sha']
    assert result['checks']['open']['bothAxes']==32 and result['arms']['open']['relayed']>0
    assert all(result['checks']['open']['directions'])
    collect(42,8,65,True)
    print('F01, replay, boundaries, control arms, optional wind: PASS',result['sha'],result['checks'])
