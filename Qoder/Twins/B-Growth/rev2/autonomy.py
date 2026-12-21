"""A single 94 s sealed silent interval; no host-provided clocks, events, reads or writes during interval."""
from link import *
from test import patterns
import sys

def read(call):
    z=status(call(19));z['weak']=edge(call(20,4*32+5));z['strong']=edge(call(20,1));z['free']=struct.unpack('<4I',call(28));return z

def verify(z):
    a,b=z['before'],z['after'];print('measured idle seconds',z['seconds'],'state',a,b)
    need(z['seconds']>=93,'silent window too short')
    need(b['observations']==a['observations'] and b['cells']==a['cells']==6,'extra teaching event')
    need(3<=b['sweeps']-a['sweeps']<=4 and b['pruned']>a['pruned'],'no idle decay')
    need(sum(a['weak'])>0 and sum(b['weak'])==0,'no spontaneous removal')
    need(b['strong'][1]>a['strong'][1] and sum(b['strong'])>=6,'no consolidation')
    need(b['free'][1]>a['free'][1]+1000 and b['free'][3]!=0,'sustained propagation not observed')
    print('PASS silent clock, pruning and slow trace growth')

if __name__=='__main__':
    if sys.argv[1]=='verify':verify(json.loads(Path(sys.argv[2]).read_bytes()));sys.exit()
    need(sys.argv[1]=='exercise-experimental-board','explicit mode')
    with hardware() as (call,log):
        call(24,RESET)
        for x in patterns[:6]:call(*sample(x,True))
        for _ in range(6):
            for i in range(4):call(*sample(patterns[i]))
        call(*sample(patterns[4],True));call(*sample(patterns[5]));call(17,patterns[0]);before=read(call)
        t=time.monotonic();mark=len(log)
        # Silence is the intervention. No UART polling during this time.
        time.sleep(94)
        elapsed=time.monotonic()-t;need(mark==len(log),'unexpected exchange');after=read(call)
    output=dict(source='BGRW2 hardware, COM13',before=before,after=after,seconds=elapsed,split=mark,frames=log)
    path=R/('idle_'+str(time.time_ns())+'.json')
    with path.open('x') as f:json.dump(output,f,indent=2)
    print(path);verify(output)
