"""Independent reader of main trajectories. Standard library only, no serial I/O.
Does not reuse agent/scorer code. Verifies which 8-bit observation follows each
executed motor pair, whether a goal predated a new observation and whether another
motor could attain it. Full control branches and preferences replay via run.cjs.
"""
import sys, base64, gzip, hashlib, math, json, statistics
from pathlib import Path
D=Path(__file__).resolve().parent
sha=lambda data:hashlib.sha256(data).hexdigest()
read=lambda name:json.loads((D/name).read_bytes())

def check(ok,msg):
    if not ok: raise ValueError(msg)

def rand(seed):
    mask=(1<<32)-1
    v=seed&mask
    def draw(n):
        nonlocal v
        v=(v+0x6d2b79f5)&mask
        k=((v^(v>>15))*(v|1))&mask
        k=(k^((k+((k^(k>>7))*(k|61)))&mask))&mask
        return ((k^(k>>14))*n)>>32
    return draw

def perm(r,n):
    a=list(range(n))
    for j in range(n-1,0,-1):
        k=r(j+1);a[j],a[k]=a[k],a[j]
    return a

def device(seed,second):
    r=rand(43*(seed+(300000 if second else 0))+5)
    a,b,pins=perm(r,4),perm(r,4),perm(r,8);flip=r(256);order=perm(r,3)
    def emit(m,noise):
        u,v=a[m//4],b[m%4]
        if second:
            x,y=(u+v)%4,(u*1+2*v)%4
            states=[x<2,x==1,x==2,y<2,y==1,y==2,(u^v)&1,noise]
        else:states=[u==1,u==2,u==3,v==1,v==2,v==3,u==1 and v==3,noise]
        return flip^sum(int(z)<<p for z,p in zip(states,pins))
    return order,[[emit(m,k) for m in range(16)] for k in (0,1)]

def bounds(xs):
    m=statistics.mean(xs);h=1.96*statistics.stdev(xs)/math.sqrt(len(xs));return m,m-h,m+h

def verify_interval(xs,reference):
    check(all(abs(reference[k]-v)<1e-10 for k,v in zip(('mean','lo','hi'),bounds(xs))),'distribution mismatch')

def audit():
    spec=read('study_plan.json');ctl=read('controller_lock.json');result=read('study_results.json')
    check(sha((D/'study_plan.json').read_bytes())==result['plan'],'wrong study plan')
    for inp in (spec,ctl):
        for f,h in inp['pins'].items():check(sha((D.parent/f).read_bytes())==h,'pin: '+f)
    check(spec['n']==128 and spec['first']==[811001,821001],'cohort mismatch')
    total=0
    for start,part,summary in zip(spec['first'],result['shards'],result['summaries'],strict=True):
        gz=(D.parent/part['file']).read_bytes();raw=gzip.decompress(gz)
        check(sha(gz)==part['compressedSHA'] and sha(raw)==part['rawSHA'],'bad archive')
        rows=json.loads(raw);check([z['seed'] for z in rows]==list(range(start,start+128)),'missing seeds')
        groups=[[] for _ in range(4)]
        for z in rows:
            seen=[set() for _ in range(3)];held=[None]*3
            check(len(z['stages'])==4,'life interrupted')
            for stage,s in enumerate(z['stages']):
                if stage:check(z['stages'][stage-1]['end']==s['start'],'state changed between environments')
                ports,ys=device(z['seed'],stage>=2);live=ports[stage%2];check(s['live']==live,'wrong port')
                tape=base64.b64decode(s['raw'],validate=True);check(len(tape)==5120,'missing contacts')
                tail=free=nfree=0;counts=[[0]*5 for _ in range(2)];total+=512
                for t in range(512):
                    act,y,mask,bits,attempt,possible,controls,gain,external,draw=tape[t*10:t*10+10]
                    j=act&3;m=(act>>2)&15;noise=external>>4;random=external&15
                    check(j<3 and noise<=1 and gain<=112,'value out of bounds')
                    ex=rand(z['seed']*0x4b73ce29+(stage*512+t)*79+29)
                    check(noise==ex(2) and random==ex(16),'external noise drift')
                    check(y==ys[noise][m if j==live else random],'unearned observation')
                    if t>=384:
                        tail+=j==live
                        if act<64:nfree+=1;free+=j==live
                    if attempt:
                        check(mask.bit_count()==2 and not bits&~mask,'invalid goal encoding')
                        if attempt==1:
                            check(held[j] is None and not any(v&mask==bits for v in seen[j]),'goal already seen')
                            for i in range(8):
                                if mask>>i&1:check({x>>i&1 for x in seen[j]}=={0,1},'unseen ingredient')
                            options=ys[noise] if j==live else [y]*16
                            check(sum(x&mask==bits for x in options)==possible,'alternative actions')
                            check((options[draw]&mask==bits)==bool(controls&1),'masked goal')
                            r=counts[int(j!=live)];r[0]+=1;r[1]+=y&mask==bits;r[2]+=possible/16;r[3]+=controls&1;r[4]+=possible==0
                        else:check(held[j]==(mask,bits,attempt),'goal shifted before resolution')
                        held[j]=None if y&mask==bits or attempt==3 else (mask,bits,attempt+1)
                    else:check(held[j] is None and m==draw,'different unplanned motor')
                    seen[j].add(y)
                check(tail==128*s['tail'] and abs(free/nfree-s['free'])<1e-12,'misselected tail')
                for k,src in enumerate(('real','ghost')):
                    check(counts[k]==[s[src][f] for f in ('plans','first','alternative','masked','impossible')],'goal scoreboard')
                n,h,c,m,_=counts[0];groups[stage].append((tail/128,int(n>0),(h-c)/(n or 1),(h-m)/(n or 1)))
        for arr,stage in zip(groups,summary['stages'],strict=True):
            for i,dist in [(0,stage['tail']),(2,stage['real']['advantage']),(3,stage['real']['maskedEffect'])]:verify_interval([z[i] for z in arr],dist)
            check(sum(z[1] for z in arr)==stage['real']['coverage'],'excluded empty case')
        print('PASS raw contact & action alternatives',start,'cohort',len(rows),'goal coverage', [sum(z[1] for z in g) for g in groups])
    print('independent main contact checks:',total)
if __name__=='__main__':audit()
