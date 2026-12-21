from agent.common import *
import agent.reader_jobs as rr
from agent.paced import Paced,reader7,Pause,ResourcesBusy
from agent.reader_score import score
def run():
    # An interrupted first batch left all model and inference code unchanged. Only the pacing wrapper differs.
    until=float(sys.argv[4]) if len(sys.argv)>4 else time.time()+3*3600
    rr.Generator=Paced
    rr.start(sys.argv[1],'05b',None,16,until)
    score('05b')
    import gc,torch
    gc.collect();torch.cuda.empty_cache()
    reader7(sys.argv[2],sys.argv[3],until)
    score('7b')
if __name__=='__main__':
    try:run()
    except (Pause,ResourcesBusy) as err:
        print('paused',err,flush=True);sys.exit(75)
