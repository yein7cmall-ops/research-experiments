"""K01 deterministic arithmetic check, not a new blinded trial. No projects or archives read."""
import hashlib, json, random, time, sys, shutil
from pathlib import Path
N = 32

def nxt(r):
    return ((r*2)&65535)|((r>>15^r>>13^r>>12^r>>10)&1)

def cases():
    r=random.Random(831466)
    for _ in range(N//2):
        a,b=r.randrange(1,65536),r.randrange(1,65536)
        route=list(range(12))
        while any(i==x for i,x in enumerate(route)):r.shuffle(route)
        mask=sum(1<<x for lo,n in [(0,6),(6,6),(12,4)] for x in r.sample(range(lo,lo+n),n//2))
        xx=list(range(6));yy=list(range(6,12));r.shuffle(xx);r.shuffle(yy);q=[]
        for j,k in enumerate(r.sample(range(6),4)):
            for i,x in enumerate(xx):
                u,v=x,yy[(i+k)%6]
                if r.getrandbits(1):u,v=v,u
                q.append([u,v,j&1])
        r.shuffle(q)
        for f in (0,4032):yield dict(teacher=a,listener=b,mask=mask^f,route=route),q

def run(device):
    import torch as t
    gpu=device=='cuda';c=t.cuda
    if gpu:
        assert t.version.hip and c.is_available() and c.device_count()>=1
        free,total=c.mem_get_info(0);assert free>0.9*total and free>1024**3
        c.reset_peak_memory_stats(0)
    def tensor(x):return t.tensor(x,device=device,dtype=t.int64)
    tapes=[];starts=[];ties=[];routes=[];tests=[];masks=[]
    for a,q in cases():
        x=a['teacher'];bits=[]
        for i in range(96):bits.append(x>>6&1);x=nxt(x)
        tapes.append(bits);x=a['listener'];w=[]
        for i in range(12):w.append([2*(x>>j&1)-1 for j in range(4)]);x=nxt(x)
        starts.append(w)
        for _ in range(24):x=nxt(x)
        ties.append([x>>(k%16)&1 for k in range(24)]);routes.append(a['route']);tests.append(q)
        masks.append([a['mask']>>j&1 for j in range(16)])
    bits=tensor(tapes).reshape(N,6,16);prior=tensor(starts);tie=tensor(ties);route=tensor(routes)
    x,y,need=tensor(tests).unbind(2);mask=tensor(masks)
    ix=t.arange(12,device=device);ref=t.arange(4,device=device)
    def train():
        w0=t.zeros_like(mask);w1=t.zeros_like(mask);log=[]
        for j in range(6):
            m=t.where(w0.abs()==w1.abs(),bits[:,j],(w1.abs()<w0.abs()).long())
            observed=m^mask
            log.append(2*observed+m)
            w0=w0+(1-m)*(2*observed-1);w1=w1+m*(2*observed-1)
        match=(w0[:,:12,None]==w0[:,None,12:])&(w1[:,:12,None]==w1[:,None,12:])
        refs=t.where(match,ref,4).sort(dim=2).values[:,:,:2]
        normal=4*ix[None,:,None]+refs
        symbols=t.stack((normal,t.full_like(normal,63),4*route[:,:,None]+refs),dim=1).reshape(N,3,24)
        return w0,w1,t.stack(log,dim=1),symbols
    def listen(symbols):
        on=((symbols>>2).unsqueeze(-1)==ix).long()
        stim=4*((symbols&3).unsqueeze(-1)==ref).long()-1
        return prior[:,None]+(on.unsqueeze(-1)*stim.unsqueeze(-2)).sum(2)
    def predict(w):
        pick=lambda u:w.gather(2,u[:,None,:,None].expand(-1,3,-1,4))
        v=(pick(x)*pick(y)).sum(-1)
        motor=t.where(v==0,tie[:,None],((v>0)==need[:,None]).long())
        return v,motor
    def once():
        a,b,history,symbols=train();w=listen(symbols);v,m=predict(w)
        return a,b,history,symbols,w,v,m
    sync=c.synchronize if gpu else lambda:None
    with t.inference_mode():
        once();sync();start=time.perf_counter();loops=5
        for _ in range(loops):out=once()
        sync();elapsed=time.perf_counter()-start
        assert all(z.is_cuda==gpu for z in out)
        mem=c.max_memory_allocated(0) if gpu else 0
        sha=hashlib.sha256(b''.join(z.cpu().numpy().astype('<i4').tobytes() for z in out)).hexdigest()
        return dict(torch=str(t.__version__),hip=str(t.version.hip),gpu=c.get_device_name(0) if gpu else None,arch=str(getattr(c.get_device_properties(0),'gcnArchName','')) if gpu else '',count=c.device_count() if gpu else 0,device=str(out[0].device),freeMiB=free//1048576 if gpu else None,totalMiB=total//1048576 if gpu else None,peakBytes=mem,reservedBytes=c.max_memory_reserved(0) if gpu else 0,seconds=elapsed,batch=N,loops=loops,worldsPerSecond=N*loops/elapsed,sha=sha)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('checks required')
    expected=sys.argv[1];assert len(expected)==64
    assert shutil.disk_usage('.').free>64*2**20
    result=run('cuda');result['verified']=result['sha']==expected
    with open('result.json','x') as f:json.dump(result,f,indent=1)
    assert json.loads(Path('result.json').read_text())==result
    print('SAVED',str(Path('result.json').resolve()))
    for k,v in result.items():print(k,v)
    assert result['verified']
