"""A cooperative compute governor for local, long-running laptop inference."""
from .common import *
from .inference import Generator,Pause,ResourcesBusy,gpu_health
import ctypes,math
def on_battery():
    if os.name!='nt':return False
    class Power(ctypes.Structure):
        _fields_=[('ac',ctypes.c_ubyte),('flags',ctypes.c_ubyte),('percent',ctypes.c_ubyte),('reserved',ctypes.c_ubyte),('seconds',ctypes.c_uint32),('total',ctypes.c_uint32)]
    x=Power()
    return bool(ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(x))) and x.ac==0
class Paced(Generator):
    def __init__(self,*args,**kw):
        if on_battery():raise ResourcesBusy('No AC power')
        super().__init__(*args,**kw)
        self.health=None;self.next_sample=0.;self.block_until=0.;self.utilization=.75;self.breaks=0
    def safe(self,hard_end):
        def gate():
            if check_stop(hard_end):raise Pause('time budget or stop')
            if on_battery():raise ResourcesBusy('AC disconnected')
        gate()
        while time.monotonic()<self.block_until:
            time.sleep(min(.45,max(0,self.block_until-time.monotonic())));gate()
        if time.monotonic()>=self.next_sample:
            h=gpu_health()
            if h is None:raise ResourcesBusy('GPU telemetry unavailable')
            self.health=h
            self.next_sample=time.monotonic()+4
            if h['free_mb']<440:
                self.cuda.empty_cache()
                h=gpu_health()
                if h and h['free_mb']<420:raise ResourcesBusy('low GPU memory headroom')
            if h['temp']>=82:
                self.breaks+=1
                start=time.monotonic()
                print('thermal pause',h['temp'],self.breaks,flush=True)
                while h['temp']>74:
                    if time.monotonic()-start>210:raise ResourcesBusy('waiting for thermal headroom')
                    time.sleep(2);gate();h=gpu_health()
                    if not h:raise ResourcesBusy('GPU telemetry unavailable')
                self.health=h;self.next_sample=time.monotonic()+3
            self.utilization= .40 if h['temp']>=80 else (.55 if h['temp']>=76 else .72)
    def generate(self,requests,limit):
        start=time.monotonic()
        result=super().generate(requests,limit)
        self.block_until=time.monotonic()+min(4,(time.monotonic()-start)*(1/self.utilization-1))
        return result
def reader7(model,bnb,until):
    from .reader_jobs import jobs,validate,F
    from .inference import run_jobs
    from .registry import brief,publish,monitor
    low_priority();validate()
    dest=OUT/'readers'/'7b'
    reqs,index=jobs()
    assert index==rows(OUT/'readers'/'mapping.jsonl.gz')
    if (dest/'complete.json').exists():
        assert read(dest/'complete.json')['hash']==sha(dest/'responses.jsonl.gz');return
    with single_lock(OUT/'gpu.lock'):
        gen=Paced(model,'7b',bnb)
        def cb(v):
            monitor(OUT/'readers',dict(phase='reader',model='7b',**v))
            publish(OUT,brief('持续研究 · 大模型复核',f"本机 Qwen2.5-7B 已执行 {v['completed']:,} / {v['total']:,} 个不重复输入。本段预计还需 {v['remaining_s']//60+1} 分钟。",'逐批保存，接近温度上限时自动减速。测试成绩不会反馈给检索器。'))
        run_jobs(gen,reqs,dest,36,10,until,dict(protocol=sha(ROOT/'READER.md'),source=sha(Path(__file__)),index=sha(F/'predictions.json')),cb)
if __name__=='__main__':
    try:reader7(sys.argv[1],sys.argv[2],time.time()+3*3600)
    except (Pause,ResourcesBusy) as e:
        print('paused',e,flush=True);sys.exit(75)

