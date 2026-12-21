"""Local, rate-limited supervisor. Not a service and never scheduled. No network or command injection."""
from .common import *
from .inference import gpu_health
from .paced import on_battery
from .registry import monitor,brief,publish
import argparse,subprocess
def ready(limit=74): 
    t=gpu_health()
    ok=bool(t and t['free_mb']>=8300 and t['temp']<=limit and t['util']<35 and not on_battery())
    return ok,t
def work(task,model,small,bnb,deadline):
    options={'readers':['reader_chain.py',small,model,bnb,str(deadline)],
             'meme':['-m','agent.meme_run',model,bnb,str(deadline)],
             'scope':['-m','agent.scope_run',model,bnb,str(deadline)],
             'diagnostic':['-m','agent.diagnostic_run',model,bnb,str(deadline)]}
    if task not in options:raise ValueError(task)
    path=OUT/'supervised'/task;path.mkdir(exist_ok=True,parents=True)
    if (path/'complete.json').exists():return 'complete'
    if task=='readers' and (OUT/'readers/7b/metrics.json').exists():
        save(path/'complete.json',dict(when=now(),previous=True));return 'complete'
    attempt=len(list(path.glob('segment-*.log')))
    while not check_stop(deadline):
        eligible,health=ready()
        if not eligible:
            monitor(path,dict(phase='cooldown',pid=os.getpid(),health=health,on_battery=on_battery(),task=task))
            # The short breaks here are local hardware backpressure, not a recurring external schedule.
            time.sleep(min(15,max(.01,deadline-time.time())));continue
        if deadline-time.time()<45:return 'budget'
        attempt+=1;log=path/('segment-%04d.log'%attempt);start=time.time()
        with log.open('wb') as fp:
            sub=subprocess.Popen([sys.executable,'-B','-u',*options[task]],cwd=ROOT,stdout=fp,stderr=subprocess.STDOUT,env={**os.environ,'PYTHONUTF8':'1'})
            monitor(path,dict(phase='active',pid=os.getpid(),child=sub.pid,task=task,attempt=attempt,started=now()))
            ret=sub.wait()
        save(log.with_suffix('.json'),dict(start=start,duration=time.time()-start,status=ret))
        if ret==0:
            monitor(path,dict(phase='complete',job=task,attempts=attempt));save(path/'complete.json',dict(when=now(),attempts=attempt));return 'complete'
        if ret!=75:
            monitor(path,dict(phase='error',exit_code=ret,attempt=attempt,log=log.name));return 'error'
        if not check_stop(deadline):time.sleep(min(10,max(.01,deadline-time.time())))
    phase='stopped' if (OUT/'STOP').exists() else 'budget'
    monitor(path,dict(phase=phase,task=task,attempt=attempt));return phase
def main():
    p=argparse.ArgumentParser();p.add_argument('task',choices=['readers','meme','scope','diagnostic']);p.add_argument('model');p.add_argument('small');p.add_argument('bnb')
    p.add_argument('--seconds',type=int,default=10800);a=p.parse_args()
    low_priority()
    with single_lock(OUT/'supervisor.lock'):
        phase=work(a.task,*[str(Path(s).resolve()) for s in (a.model,a.small,a.bnb)],time.time()+a.seconds)
    print(phase,flush=True)
    if phase=='error':sys.exit(1)
if __name__=='__main__':main()

