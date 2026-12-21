"""K01S1 | fixed-budget transmission on ROCm. No files outside this experiment as inputs."""
import os,sys,time,hashlib,json,signal,gzip,shutil,math,random,traceback
from pathlib import Path
import torch as t
ROOT=Path(__file__).resolve().parent
ID='K01S1'
CAP=64*1024**2
LOW=20*1024**3
STOP=False

def encode(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def save(p,obj):
    b=encode(obj);b=gzip.compress(b,mtime=0) if p.suffix=='.gz' else b
    if len(b)>512*1024:raise ValueError('size fence')
    tmp=p.with_name('.'+p.name+'.tmp')
    with open(tmp,'wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
    os.replace(tmp,p)
    return sha(b)
def load(p):return json.loads(gzip.decompress(p.read_bytes()) if p.suffix=='.gz' else p.read_bytes())
def stop(*_):
    global STOP
    STOP=True

def design():
    # Each cell gets a disjoint seed. All arms within a cell use the same exogenous draws.
    for en in range(3):
        for b in (12,18,21,15,9,6,23,16,20,22):
            for e in (0,5,15,30):yield ('dose',b,e,en,1,1,1,0,0,0)
    for b in (18,22,12,20,23):
        for e in (5,0,15):
            for policy in range(3):yield ('relay',b,e,policy,32,1,1,0,0,0)
    for b in (18,22,12,23):
        for e in (5,0):
            for rate in (8,4,2,1):
                for mix in (0,1):yield ('replace',b,e,1,8,8,rate,mix,0,0)
    # Long horizon experiment: cross loss geometry, corruptions, teacher network,
    # coverage and fraction of seats replaced. Start with 18 tokens/5% corruption.
    for horizon in (16,32,64):
        for group in (8,16,4,32):
            for b in (18,23,15,21,12,22,20):
                for e in (5,1,10,0,20):
                    for policy in (1,0,2):
                        for fixed in (0,1):
                            if not e and fixed:continue
                            for topology in (0,1):
                                for rate in (group,group//2,group//4):
                                    for mix in (0,1):yield ('turnover',b,e,policy,horizon,group,rate,mix,fixed,topology)

@t.inference_mode()
def experiment(spec,seed,pairs,device,keepalive=None):
    stage,budget,err,policy,horizon,size,rate,mix,fixed,topology=spec
    n=2*pairs;gpu=device=='cuda';g=t.Generator(device=device);g.manual_seed(seed)
    def nums(*shape):return t.randint(0,2**30,shape,generator=g,device=device)
    def paired(u):return u.repeat_interleave(2,dim=0)
    def seeds(k):return 1+paired(nums(pairs,k)%65535)
    refs=t.arange(4,device=device);ix=t.arange(12,device=device);slots=t.arange(16,device=device);offset=t.arange(24,device=device)%16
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
    sources=seeds(1).flatten();ranks=nums(pairs,2,6).argsort(-1);types=t.cat(((ranks<3).flatten(1),nums(pairs,4).argsort(-1)<2),1).long()
    masks=paired((types<<slots).sum(1))^((t.arange(n,device=device)&1)*4032)
    sy,a,b,log=teacher(n)
    expected=2*((masks[:,None]>>slots)&1)-1
    assert bool(((a==3*expected)&(b==-a)).all()) and bool((sy<48).all())
    del log,expected,a,b,sources,types,ranks
    # normal, equal-volume shuffled IDs, empty slots. Each is isolated in its own index.
    def receive(enc,k):
        # enc: (3,n,k,12,2) of ref IDs. Perturbations shared across arms/directions.
        rr=nums(pairs,k,12,2);ordr=nums(pairs,k,12).argsort(-1)
        if policy==0:rank=rr.flatten(-2).argsort(-1).view_as(rr)
        elif policy==1:rank=rr.argsort(-1)*12+ordr.unsqueeze(-1)
        else:rank=ordr.unsqueeze(-1)*2+rr.argsort(-1)
        u=nums(pairs,k,12,2) if not fixed else fixedmask.expand(-1,k,-1,-1)
        shift=(u%100<err).long()*(1+((u//100)%3))
        z=(enc+paired(shift))%4
        # A random cycle deranges object IDs; no single object's ID stays fixed.
        path=nums(pairs,k,12).argsort(-1);perm=path.roll(1,-1).gather(-1,path.argsort(-1))
        ids=t.stack([ix.expand(n,k,-1),paired(perm)],0).unsqueeze(-1)
        noisy=t.where(paired(rank)<budget,z[:2]+4*ids,63)
        symbols=t.cat((noisy,t.full_like(noisy[:1],63)),0).reshape(-1,24)
        initial=seeds(k).expand(3,n,k).reshape(-1)
        w,r=listen(symbols,initial)
        return w.reshape(3,n,k,12,4),r.reshape(3,n,k)
    def encode_rows(w):
        ties=paired(nums(pairs,rate,12,4).argsort(-1))
        return (w*8+ties).topk(2,-1).indices
    def assess(w,r):
        # Independent question generator runs AFTER the sender and transient messages disappear.
        # No training feedback is provided in this phase. Pair within X and Y is never asked.
        qg=t.Generator(device=device);qg.manual_seed(seed+500000000)
        def permute(k):return t.randint(0,2**30,(pairs,k),device=device,generator=qg).argsort(-1)
        xs=permute(6);ys=permute(6);off=permute(6)[:,:4];base=t.arange(6,device=device)
        xx=xs.repeat(1,4);yy=6+ys.gather(1,((base+off[:,:,None])%6).flatten(1));d=(t.arange(24,device=device)//6%2).expand(pairs,24)
        flip=permute(24)<12;order=permute(24)
        Q=paired(t.stack([v.gather(1,order) for v in [t.where(flip,yy,xx),t.where(flip,xx,yy),d]],2))
        v,m=reply(w.reshape(-1,12,4),r.reshape(-1),Q[None,:,None].expand(3,n,size,24,3).reshape(-1,24,3))
        v=v.view(3,n,size,24);m=m.view_as(v)
        # External scoring only after independent actions have been formed.
        x,y,d=Q.unbind(-1);pol=((masks[:,None]>>x)^(masks[:,None]>>y))&1
        assert bool((pol[::2]!=pol[1::2]).all())
        good=(m==(d^pol)[:,None]);strict=(v!=0)&((v<0)==pol[:,None].bool())&good
        assert bool((m[2,0::2]==m[2,1::2]).all())
        if gpu:assert w.is_cuda and v.is_cuda and m.is_cuda
        qnum=48*size;by=strict.reshape(3,pairs,qnum).sum(-1)
        act=good.flatten(1).sum(-1);unknown=(v==0).flatten(1).sum(-1)
        assert int(act[2])==pairs*qnum//2
        # Paired unit is the whole independent seed, not a probe or a repeated generation.
        dlt=by[0]-by[1:];mom=t.cat((by,dlt),0).double()/qnum
        mean=mom.mean(1);se=mom.std(1)/math.sqrt(pairs)
        return dict(n=pairs*qnum,strict=by.sum(1).tolist(),act=act.tolist(),unknown=unknown.tolist(),allCorrect=(by==qnum).sum(1).tolist(),avg=mean.tolist(),se=se.tolist(),example=[Q[0,0].tolist(),v[:,0,0,0].tolist(),m[:,0,0,0].tolist()])
    fixedmask=nums(pairs,1,12,2)
    original=sy.reshape(n,1,12,2)%4;del sy
    chain=stage in ('relay','dose')
    if chain:
        w,r=receive(original.expand(3,n,1,12,2),1)
    else:
        # Only founders receive intact teaching; measured only after every founder is gone.
        msg=original+4*ix[:,None]
        prior,rr=listen(msg.expand(n,size,12,2).reshape(-1,24),seeds(size).flatten())
        w=prior.view(1,n,size,12,4).expand(3,-1,-1,-1,-1).clone();r=rr.view(1,n,size).expand(3,-1,-1).clone();del prior,rr,msg
    del original
    results={};idx=t.arange(rate,device=device)
    for cycle in range(1,horizon+1):
        if cycle>1 or not chain:
            for lo in range(0,size,rate):
                if chain:donors=w
                else:
                    # Random global model or one of the nearest two seats; selection never uses trials' labels.
                    j=nums(pairs,rate,12 if mix else 1)
                    j=(idx[None,:,None]+lo+1-2*(j%2))%size if topology else j%size
                    donors=w.gather(2,paired(j.expand(pairs,rate,12))[None,:,:,:,None].expand(3,n,rate,12,4))
                enc=encode_rows(donors);new,nr=receive(enc,rate);del donors,enc
                w[:,:,lo:lo+rate]=new;r[:,:,lo:lo+rate]=nr;del new,nr
            if keepalive:keepalive(cycle)
        if cycle in (1,2,4,8,16,32,64,horizon):results[cycle]=assess(w,r)
    return results

def main():
    import fcntl
    assert __debug__ and len(sys.argv)==3 and sys.argv[1]=='gpu'
    active=open(ROOT/'instance.lock','a+');fcntl.flock(active,fcntl.LOCK_EX|fcntl.LOCK_NB)
    deadline=int(sys.argv[2]);now=time.time();assert now+30<deadline<=now+14400
    signal.signal(signal.SIGINT,stop);signal.signal(signal.SIGTERM,stop)
    out=ROOT/'data';out.mkdir(exist_ok=True);status=ROOT/'status.json';manifest=ROOT/'manifest.json'
    source=sha(Path(__file__).read_bytes());plan=sha((ROOT/'protocol.json').read_bytes());job=ROOT.name
    if manifest.exists():
        h=load(manifest);assert (h['source'],h['plan'])==(source,plan);deadline=min(deadline,h['deadline'])
    else:save(manifest,dict(job=job,source=source,plan=plan,deadline=deadline,start=now,arms=['normal','shuffled','silent'],seedBase=94618227))
    hard=time.monotonic()+deadline-now
    assert t.version.hip and t.cuda.is_available() and t.cuda.device_count()==1
    c=t.cuda;free,total=c.mem_get_info();assert total>180*2**30 and free>.90*total
    env=dict(pid=os.getpid(),job=job,deadline=deadline,arch=c.get_device_properties(0).gcnArchName,hip=t.version.hip,torch=str(t.__version__),device=str(c.current_device()),total=total)
    last=time.monotonic();num=0;prev='origin';saved=0;seed=0;phase='';spec=None;checkpoint=None;elapsed=0
    def heartbeat(state,cycle=0):
        nonlocal last
        last=time.monotonic();save(status,dict(**env,done=num,stage=phase,cycle=cycle,state=state,now=time.time(),remain=int(deadline-time.time()),peak=c.max_memory_allocated(),bytes=saved,chain=prev,latest=checkpoint,spec=spec,sec=elapsed))
    def guard(cycle):
        if STOP or (ROOT/'STOP').exists():raise InterruptedError('STOP')
        if time.monotonic()>=hard-8 or time.time()>=deadline-8:raise InterruptedError('budget')
        if time.monotonic()-last>12:heartbeat('running',cycle)
    def archive():
        import tarfile
        p=ROOT/'export.tar';tmp=ROOT/'.export.tmp'
        with tarfile.open(tmp,'w',format=tarfile.USTAR_FORMAT) as tf:
            for f in [manifest,ROOT/'social.py',ROOT/'protocol.json',status]+sorted(out.glob('*.gz')):tf.add(f,arcname=f.relative_to(ROOT).as_posix(),recursive=False)
        with tarfile.open(tmp) as tf:
            chain='origin';i=0
            for entry in tf:
                if not entry.name.endswith('.gz'):continue
                data=tf.extractfile(entry).read();entrydata=json.loads(gzip.decompress(data));assert entrydata['prev']==chain and entrydata['i']==i
                chain=sha(data);i+=1
            assert chain==prev and i==num
        os.replace(tmp,p);save(ROOT/'seal.json',dict(done=num,last=prev,exportSHA=sha(p.read_bytes()),at=time.time(),size=p.stat().st_size))
    try:
        for i,spec in enumerate(design()):
            if i>=5200:break
            f=out/('%05d.gz'%i);seed=94618227+i*1009;phase=spec[0]
            if f.exists():
                rec=load(f);assert rec['prev']==prev and rec['i']==i and rec['spec']==list(spec) and rec['seed']==seed and rec['src']==source
                prev=sha(f.read_bytes());saved+=f.stat().st_size;num+=1;checkpoint=f.name;continue
            guard(0)
            if saved>=13*2**20 or shutil.disk_usage(ROOT).free<LOW+CAP:raise InterruptedError('disk')
            if i%16==0 and sum(x.stat().st_size for x in ROOT.rglob('*') if x.is_file())>CAP-24*2**20:raise InterruptedError('quota')
            pairs=4096 if spec[5]<=8 else 2048
            c.reset_peak_memory_stats();start=c.Event(enable_timing=True);end=c.Event(enable_timing=True);start.record();wall=time.monotonic()
            result=experiment(spec,seed,pairs,'cuda',guard);end.record();c.synchronize();elapsed=time.monotonic()-wall;ms=start.elapsed_time(end)
            assert ms>0 and c.max_memory_allocated()>0 and elapsed>0 and result[spec[4]]['n']==pairs*48*spec[5]
            rec=dict(i=i,spec=spec,seed=seed,pairs=pairs,prev=prev,src=source,device='cuda:0',hip=t.version.hip,peak=c.max_memory_allocated(),gpuWindowMs=ms,sec=elapsed,utc=time.time(),results=result)
            prev=save(f,rec);saved+=f.stat().st_size;num=i+1;checkpoint=f.name
            if i<3 or i%8==0 or time.monotonic()-last>4:heartbeat('running')
            if num in (120,165,229):heartbeat('running');archive()
        heartbeat('complete')
    except InterruptedError as ex:heartbeat('stopped:'+str(ex))
    except Exception:
        save(ROOT/'error.json',dict(i=num,error=traceback.format_exc()[-2000:],at=time.time()));heartbeat('error');raise
    finally:archive()
if __name__=='__main__':main()
