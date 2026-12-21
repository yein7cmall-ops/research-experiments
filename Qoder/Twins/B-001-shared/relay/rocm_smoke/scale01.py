"""K01 bounded crossover and throughput pilot. Synthetic only, not a new hardware blind test."""
import torch as t, time, json, hashlib, random, statistics, sys, shutil
from pathlib import Path
import k01_smoke as K

def run(device):
    gpu=device=='cuda'; c=t.cuda; start=time.perf_counter()
    if gpu:
        assert c.is_available() and t.version.hip and c.device_count()==1
        free,total=c.mem_get_info(); assert free>0.90*total and free>4*1024**3
    else:t.set_num_threads(1)
    assert shutil.disk_usage('.').free>64*2**20
    sync=c.synchronize if gpu else lambda:None
    def tensor(x):return t.tensor(x,device=device,dtype=t.int64)
    K.N=4096; sources=[];listeners=[];perms=[];masks=[];test=[];ranks=[]
    rng=random.Random(960110)
    for i,(a,q) in enumerate(K.cases()):
        if i%2==0:rank=rng.sample(range(24),24)
        ranks.append(rank);sources.append(a['teacher']);listeners.append(a['listener']);masks.append(a['mask']);perms.append(a['route']);test.append(q)
    sources,listeners,masks,perms,ranks=map(tensor,[sources,listeners,masks,perms,ranks]);refs=t.arange(4,device=device);ix=t.arange(12,device=device);slots=t.arange(16,device=device);offset=t.arange(24,device=device)%16
    def advance(r):return (r*2&65535)|((r>>15^r>>13^r>>12^r>>10)&1)
    def teacher(n):
        mask=masks[:n,None]>>slots&1; r=sources[:n]; w0=t.zeros_like(mask);w1=t.zeros_like(mask);log=[]
        for j in range(6):
            tape=[]
            for _ in range(16):tape.append((r>>6)&1);r=advance(r)
            m=t.where(w0.abs()==w1.abs(),t.stack(tape,1),(w1.abs()<w0.abs()).long());y=m^mask
            log.append(2*y+m);w0=w0+(1-m)*(2*y-1);w1=w1+m*(2*y-1)
        same=(w0[:,:12,None]==w0[:,None,12:])&(w1[:,:12,None]==w1[:,None,12:])
        peers=t.where(same,refs,4).sort(dim=2).values[:,:,:2]
        return (4*ix[None,:,None]+peers).reshape(n,24),w0,w1,t.stack(log,1)
    def listen(symbols,initial):
        r=initial;prior=[]
        for _ in range(12):prior.append(2*(r[:,None]>>refs&1)-1);r=advance(r)
        for _ in range(24):r=advance(r)
        rows=t.stack(prior,1);valid=((symbols>>2).unsqueeze(-1)==ix).long();change=4*((symbols&3).unsqueeze(-1)==refs).long()-1
        return rows+(valid.unsqueeze(-1)*change.unsqueeze(-2)).sum(1),r
    def reply(w,r,q):
        x,y,d=q.unbind(-1);pick=lambda i:w.gather(1,i[:,:,None].expand(-1,-1,4))
        v=(pick(x)*pick(y)).sum(-1);m=t.where(v==0,r[:,None]>>offset&1,((v>0)==d).long());return v,m
    def one(n,q):
        symbols,*_=teacher(n);bank,r=listen(symbols,listeners[:n]);return reply(bank,r,q)
    def digest(arrs):return hashlib.sha256(b''.join(x.cpu().numpy().astype('<i4').tobytes() for x in arrs)).hexdigest()
    # Only normal communication is timed. Seed expansion, 96 decisions, learning, 24 symbols and 24 probes included.
    timing=[]
    for n in (32,256,1024,4096):
        q=tensor(test[:n]);one(n,q);sync();times=[]
        if gpu:c.reset_peak_memory_stats()
        for _ in range(5):
            sync();a=time.perf_counter();v,m=one(n,q);sync();times.append(time.perf_counter()-a)
        assert v.is_cuda==gpu and m.is_cuda==gpu
        timing.append([n,round(statistics.median(times)*1000,4),round(n/statistics.median(times)),c.max_memory_allocated() if gpu else 0]);print('BATCH',timing[-1],flush=True)
    del q,v,m
    if gpu:c.reset_peak_memory_stats()
    sym,a,b,log=teacher(K.N);assert bool(((a==(2*(masks[:,None]>>slots&1)-1)*3)&(b==-a)).all())
    audit=[a,b,log,sym];banks=[];counts=[0,6,12,18,24,-1]
    for limit in counts:
        rx=t.where(ranks<limit,sym,63) if limit>=0 else 4*perms.gather(1,sym>>2)+(sym&3)
        w,r=listen(rx,listeners);banks.append(w)
    bankhash=digest(audit+banks);del audit,a,b,log,sym,rx,w
    # No references to sender/feedback in reply. Same fixed synthetic probes, no learning during testing.
    q=tensor(test);scores=[reply(w,r,q) for w in banks];anshash=digest([z for pair in scores for z in pair]);x,y,d=q.unbind(-1);pol=((masks[:,None]>>x)^(masks[:,None]>>y))&1
    rows=[]
    for count,(v,m) in zip(counts,scores):
        correct=(m==(d^pol));strict=(v!=0)&((v<0)==pol.bool())&correct
        rows.append([count,int(correct.sum()),int(strict.sum()),int((v==0).sum()),int(strict.reshape(-1,48).all(1).sum())])
    result=dict(n=K.N,pairs=K.N//2,queries=K.N*24,rows=rows,bank=bankhash,answers=anshash)
    proof=hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest();assert rows[0][1]==K.N*12
    return dict(result=result,proof=proof,device=str(scores[0][0].device),arch=c.get_device_properties(0).gcnArchName if gpu else '',gpu=c.get_device_name(0) if gpu else '',torch=str(t.__version__),hip=str(t.version.hip),freeMiB=free//1048576 if gpu else 0,totalMiB=total//1048576 if gpu else 0,bench=timing,peakExperiment=c.max_memory_allocated() if gpu else 0,wall=round(time.perf_counter()-start,4))
if __name__=='__main__':
    assert __debug__ and len(sys.argv)==2
    cpu=sys.argv[1]=='local';z=run('cpu' if cpu else 'cuda');z['verified']=None if cpu else z['proof']==sys.argv[1]
    file=Path('scale_cpu.json' if cpu else 'scale_gpu.json')
    with file.open('x') as f:json.dump(z,f,sort_keys=True)
    assert json.loads(file.read_bytes())==z
    print(z);print('FILE',file.resolve(),hashlib.sha256(file.read_bytes()).hexdigest());assert cpu or z['verified']
