"""Local chain controller. One active GPU stage, CPU diagnostics can run independently."""
from .common import *
from .registry import Journal,monitor,publish,brief
from .supervisor import work,ready
import subprocess,argparse
def wait_for_lock(deadline):
    while not check_stop(deadline):
        try:
            with single_lock(OUT/'supervisor.lock'):return True
        except OSError:time.sleep(min(10,max(.01,deadline-time.time())))
    return False
def local_chain(model,small,bnb,deadline,steps):
    low_priority()
    with single_lock(OUT/'chain.lock'):
        j=Journal(OUT/'chain_events')
        j.add('start',steps=steps,until=deadline)
        if not wait_for_lock(deadline):return 'stopped'
        with single_lock(OUT/'supervisor.lock'):
            for task in steps:
                if check_stop(deadline):return 'stopped'
                monitor(OUT/'chain_events',dict(phase='processing',task=task,pid=os.getpid(),until=deadline))
                j.add('stage',name=task)
                stage=work(task,model,small,bnb,deadline)
                j.add('stage_end',name=task,status=stage)
                if stage!='complete':
                    monitor(OUT/'chain_events',dict(phase=stage,task=task,until=deadline))
                    return stage
            j.add('finished');monitor(OUT/'chain_events',dict(phase='complete',until=deadline))
    return 'complete'
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('model');ap.add_argument('small');ap.add_argument('bnb')
    ap.add_argument('--end',type=float,required=True)
    ap.add_argument('--steps',nargs='+',choices=['readers','meme','scope','diagnostic'],default=['readers','meme'])
    args=ap.parse_args()
    result=local_chain(*[str(Path(s).resolve()) for s in [args.model,args.small,args.bnb]],args.end,args.steps)
    print('result',result,flush=True)
    if result=='error':sys.exit(1)
if __name__=='__main__':main()

