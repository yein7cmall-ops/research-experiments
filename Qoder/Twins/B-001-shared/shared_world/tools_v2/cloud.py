"""Only this session, single lease. Stop at a committed batch, never extend the deadline."""
import sys,os,signal,gzip,json,hashlib,shutil,time,traceback,itertools,tarfile
from pathlib import Path
R=Path(__file__).resolve().parent
K=R.parent/'K01S1';OUT=R/'data';CAP=64<<20;LOW=20<<30;HALT=False
CORE='067b3ea49b47e8eeab7e872d71c4b9264d04855e5dacdfa8ce0fc9fcf38af255'
PILOT='f2ca131290f97eb5728f5e7d409ca8eeaa827b363abc0a74425219ad1464c953'
REFERENCE='68c5e595eb25fba4dbe1220f6536149b329e69b5b1087fa547851748a5a6c281'
sha=lambda b:hashlib.sha256(b).hexdigest()
def load(f):return json.loads(gzip.decompress(f.read_bytes()) if f.suffix=='.gz' else f.read_bytes())
def save(p,v):
 b=json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode();b=gzip.compress(b,mtime=0) if p.suffix=='.gz' else b
 assert len(b)<131072
 tmp=p.with_suffix(p.suffix+'.tmp')
 with tmp.open('wb') as f:f.write(b);f.flush();os.fsync(f.fileno())
 tmp.replace(p);return sha(b)
def cancel(*_):
 global HALT
 HALT=True

def cells():
 yield 32,240,1,2,25
 for steps in [240,480,960,1440]:
  for cost in [1,2,3]:
   for eps in [25,5,0,50,100,15,35]:
    for n in [3,2,4,6,8]:
     for net in [2,1,3]:
      if (n,steps,cost,net,eps)!=(3,240,1,2,25):yield n,steps,cost,net,eps

def seal(num,prev):
 tmp=R/'export.tmp';dst=R/'export.tar';parts=[R/f for f in ['workshop.py','cloud.py','plan.json','manifest.json','status.json','preflight.json']]+sorted(OUT.glob('*.gz'))
 size=sum(f.stat().st_size for f in R.rglob('*') if f.is_file());extra=10240+sum(512+512*((f.stat().st_size+511)//512) for f in parts);assert size+extra+262144<CAP and shutil.disk_usage(R).free>LOW+extra
 with tarfile.open(tmp,'w',format=tarfile.USTAR_FORMAT) as tf:
  for f in parts:tf.add(f,arcname=f.relative_to(R).as_posix(),recursive=False)
 h='origin';count=0
 with tarfile.open(tmp) as tf:
  for item in tf:
   if not item.name.endswith('.gz'):continue
   b=tf.extractfile(item).read();v=json.loads(gzip.decompress(b));assert v['prev']==h and v['i']==count and v['gpuMs']>0 and v['source']==CORE
   h=sha(b);count+=1
 assert count==num and prev==h;tmp.replace(dst);save(R/'seal.json',dict(done=num,hash=h,bytes=dst.stat().st_size,sha=sha(dst.read_bytes()),utc=time.time()))

def run():
 import fcntl
 assert __debug__ and len(sys.argv)==2
 deadline=int(sys.argv[1]);assert 120<deadline-time.time()<11000
 lock=(K/'instance.lock').open('a+');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 old=load(K/'seal.json');before=load(K/'status.json');assert old['done']==before['done']==3017 and before['state']=='stopped:STOP' and old['last']==before['chain'] and sha((K/'export.tar').read_bytes())==old['exportSHA']
 deadline=min(deadline,load(K/'manifest.json')['deadline']);assert sha((R/'workshop.py').read_bytes())==CORE
 assert shutil.disk_usage(R).free>LOW+CAP and not (R/'STOP').exists();signal.signal(signal.SIGINT,cancel);signal.signal(signal.SIGTERM,cancel)
 import workshop as W
 assert W.PLAN==sha((R/'plan.json').read_bytes());T=W.T;c=T.cuda
 assert T.version.hip and c.is_available() and c.device_count()==1
 free,total=c.mem_get_info();assert total>180*2**30 and free>0.90*total
 job=R.name;man=R/'manifest.json';code=sha((R/'cloud.py').read_bytes());now=time.time();OUT.mkdir(exist_ok=True)
 if man.exists():
  saved=load(man);assert saved['code']==code and saved['source']==CORE;deadline=min(saved['deadline'],deadline)
 else:save(man,dict(job=job,source=CORE,code=code,plan=W.PLAN,deadline=deadline,start=now,torch=str(T.__version__),hip=T.version.hip,arch=c.get_device_properties(0).gcnArchName,device=0,free=free,total=total,old=old,order=W.KEYS))
 hard=time.monotonic()+deadline-time.time();assert hard>time.monotonic()+100
 num=0;prev='origin';last=0;used=0;peak=0;cell=None;ms=0;stage='preflight';longest=10
 def heartbeat(state,t=0):
  nonlocal last
  last=time.monotonic();save(R/'status.json',dict(job=job,pid=os.getpid(),now=time.time(),done=num,stage=stage,cell=cell,tick=t,peak=peak,gpuMs=ms,remain=int(deadline-time.time()),chain=prev,state=state,bytes=used))
 def guard(t):
  if HALT or (R/'STOP').exists():raise InterruptedError('STOP')
  if min(hard-time.monotonic(),deadline-time.time())<90+2*longest:raise InterruptedError('budget')
  if time.monotonic()-last>8:heartbeat('running',t)
 heartbeat('checking');start=time.monotonic();pre=R/'preflight.json'
 if not pre.exists():
  a=W.simulate(30271,3,3,48,'cuda');b=W.simulate(31001,1,32,240,'cuda');c.synchronize();assert a['sha']==PILOT and b['sha']==REFERENCE and b['version']=='S-001/2D'
  save(pre,dict(short=a['sha'],full=b['sha'],sec=time.monotonic()-start,verified=True,offline=b['arms']['offline']))
 assert load(pre)['full']==REFERENCE and load(pre)['verified']
 stage='worlds';label='complete'
 try:
  for i,cell in enumerate(cells()):
   n,steps,price,topology,epsilon=cell;batch=2048 if n<=4 else 1024;seed=510000+i*4096;path=OUT/('%04d.gz'%i)
   if path.exists():
    rec=load(path);assert rec['prev']==prev and rec['source']==CORE and rec['i']==i and rec['first']==seed and rec['cell']==list(cell)
    prev=sha(path.read_bytes());used+=path.stat().st_size;num+=1;continue
   guard(0)
   if used>=12*2**20 or shutil.disk_usage(R).free<=LOW+CAP:raise InterruptedError('quota')
   if i%12==0 and sum(f.stat().st_size for f in R.rglob('*') if f.is_file())>CAP-22*2**20:raise InterruptedError('log')
   c.reset_peak_memory_stats();a=c.Event(enable_timing=True);b=c.Event(enable_timing=True);start=time.monotonic();a.record()
   result=W.simulate(seed,batch,n,steps,'cuda',price,topology,epsilon,heartbeat=guard);b.record();c.synchronize();sec=time.monotonic()-start;longest=max(longest,sec);ms=a.elapsed_time(b);peak=c.max_memory_allocated()
   assert peak>0 and ms>0
   for name,x in result['arms'].items():
    assert x['moves']+x['wait']+x['limited']==batch*steps*(1 if name=='solo' else n)
    assert x['good']+x['bad']==x['markShift'] and x['cost']==sum(x[k] for k in ['write','take','place','link','unlink','send'])*price
    assert name=='open' or x['send']==x['delivered']==x['relayed']==0
    if name in ('erased','solo'):assert x['markShift']==0
    if topology==1:assert x['relayed']==0
   rec=dict(i=i,prev=prev,cell=cell,source=CORE,first=seed,sec=sec,gpuMs=ms,device='cuda:0',peak=peak,utc=time.time(),result=result)
   prev=save(path,rec);used+=path.stat().st_size;num=i+1;heartbeat('running')
   if num in (1,15,90,315,630,945):seal(num,prev)
 except InterruptedError as e:label='stopped:'+str(e)
 except Exception:label='error';raise
 finally:heartbeat(label);seal(num,prev)
if __name__=='__main__':
 try:run()
 except BlockingIOError:raise SystemExit('lock held')
 except BaseException:
  save(R/'error.json',dict(at=time.time(),reason=traceback.format_exc()[-1800:]));raise
