"""Protocol tests. Anonymous patterns only, never user labels. Run capture and physical separately."""
import sys,random,struct,time,json,hashlib
from link import *

patterns=[0x000f,0x00f0,0x0f00,0xf000,0x3333,0xcccc,0x5555,0xaaaa]

def commands():
    cmds=[]
    def add(label,op,v=0):cmds.append((label,op,v))
    def reset():add('',24,RESET)
    def event(i,first=False):add('',*sample(patterns[i],first))
    def pair(i,j,n):
        for _ in range(n):event(i,True);event(j)
    def weight(name,i,j):add(name,20,i*32+j)
    add('hello',0,0x1abcd)
    reset();add('empty',19);add('unfamiliar',17,patterns[0]);add('post_query',19)
    for i in range(3):event(i,True)
    add('three',19);add('variant',17,patterns[0]^16);add('variant_no_train',19)
    pair(0,1,3);pair(1,2,3)
    weight('ab',0,1);weight('ba',1,0);weight('cb',2,1)
    add('front',25,1);add('path',22);add('block',25,1|(2<<32));add('inhibition',25,5);add('ignore_negative',25,5|(1<<64))
    reset();event(0,True);event(1,True);pair(1,0,3);weight('reverse_ab',0,1);weight('reverse_ba',1,0)
    reset();pair(0,1,1);pair(2,3,7);weight('fragile',0,1);weight('protected',2,3);add('after16',19)
    add('',23,14);weight('faded',0,1);weight('held',2,3);add('after15sweeps',19);add('',23,1);weight('removed',2,3)
    reset();add('',*sample(patterns[0],True,(1,1,1,1)));add('first_near',17,patterns[0]^16);add('same',*sample(patterns[0]^16,True,(2,2,1,1)));add('split',*sample(patterns[0]^16,True,(3,3,3,1)));add('after_split',17,patterns[0]^16);add('original',17,patterns[0]);add('counter_witness',27);add('stats_split',19)
    reset();add('',*sample(patterns[0],True,(1,1,1,1)));add('epoch',*sample(patterns[0]^16,True,(2,2,3,2)));add('epoch_info',19)
    reset();add('',*sample(patterns[0],True,(1,1,1,1)));add('duplicate',*sample(patterns[0]^16,True,(2,1,3,1)));add('duplicate_info',19)
    reset();add('',*sample(patterns[0],True,(1,1,1,1)));add('ambiguous',*sample(patterns[0],True,(2,2,3,1)));add('muted',17,patterns[0]);add('muted_info',19)
    reset();event(0,True);event(1,True);pair(0,1,3);event(0,True);add('',*sample(patterns[1],False,(1,1,1,1)));weight('pre_error',0,1);event(0,True);add('split_error',*sample(patterns[1]^16,False,(2,2,3,1)));weight('error_old',0,1);weight('error_new',0,2)
    reset();
    for i in range(32):add('',*sample((i+1)|((i+1)<<8),True))
    add('capacity',19);add('full',*sample(0xffff,True));add('bounded',19)
    reset();
    for i in [0,1,2,3]:event(i,True)
    for _ in range(4):
        for i in [0,1,2,3,0]:event(i,i==0 and False)
    add('ring',17,patterns[0]);add('ring_0',22);add('ring_1',22,1);add('ring_2',26);add('free1',28)
    for _ in range(22):add('',19)
    add('free2',28);add('stop_loop',25,0);add('ended',19)
    return cmds

def evaluation(cmds,raw):
    need(len(cmds)==len(raw),'wrong frame count')
    d={}
    for (label,op,v),(tx,rx) in zip(cmds,raw,strict=True):
        tx=bytes.fromhex(tx);need(tx==packet(op,tx[3],v),'tx changed');r=decode(tx,bytes.fromhex(rx))
        if label:d[label]=r
    for k,v in d.items():
        if k in ['empty','post_query','three','variant_no_train','after16','after15sweeps','stats_split','epoch_info','duplicate_info','muted_info','capacity','bounded','ended']:print(k,status(v))
        elif k in ['ab','ba','cb','reverse_ab','reverse_ba','fragile','protected','faded','held','removed','pre_error','error_old','error_new']:print(k,edge(v))
        elif k.startswith('ring_') or k in ['free1','free2','path']:print(k,struct.unpack('<4I',v))
        else:print(k,v.hex())
    def wave(name):return struct.unpack('<4I',d[name])
    def eq(n,v):need(n==v,(n,v))
    eq(d['hello'][5:],(0x1abcd).to_bytes(11,'little'));eq(status(d['empty'])['cells'],0);eq(d['empty'],d['post_query']);eq(d['three'],d['variant_no_train']);eq(status(d['three'])['cells'],3);eq(d['variant'][1],0);eq(d['variant'][2],1)
    eq(edge(d['ab']),(9,0));eq(edge(d['ba']),(-6,0));eq(edge(d['cb']),(-6,0));eq(edge(d['reverse_ab']),(-6,0));eq(edge(d['reverse_ba']),(9,0))
    eq(wave('path')[:3],(1,2,4));eq(wave('block')[2:],(0,0));eq(wave('inhibition')[2],0);eq(wave('ignore_negative')[2],2)
    eq(edge(d['fragile']),(2,0));eq(edge(d['protected']),(13,1));eq(edge(d['faded']),(0,0));need(edge(d['held'])[1]>0,'missing long trace');need(status(d['after15sweeps'])['pruned']>=2,'not removed')
    eq(d['first_near'][1],0);eq(d['split'][0]&7,7);eq(d['after_split'][1],1);eq(d['original'][1],0);eq(status(d['stats_split'])['conflicts'],1);eq(status(d['epoch_info'])['conflicts'],0);eq(status(d['duplicate_info'])['conflicts'],0)
    eq(status(d['muted_info'])['suppressed'],1);eq(wave('muted')[1],0);eq(edge(d['pre_error']),(12,0));eq(edge(d['error_old']),(6,0));eq(edge(d['error_new']),(3,0))
    eq(status(d['capacity'])['cells'],32);eq(d['full'][0]&8,8);eq(d['bounded'],d['capacity']);eq(wave('ring_0')[:3],(1,2,4));eq(wave('ring_1')[:3],(1,2,4));eq(wave('ring_2'),(4,8,4,8));need(wave('free2')[1]>wave('free1')[1],'no autonomous activity')
    print('PASS',len(raw),'UART responses')

def archive(name,frames,source):
    out={'source':source,'inputs':{f.name:sha(f) for f in R.glob('*.v')},'script':sha(R/'test.py'),'frames':frames}
    path=R/name
    if path.exists():need(json.loads(path.read_bytes())==out,'record exists')
    else:
        with path.open('x') as f:json.dump(out,f,indent=1)
    print('saved',path)

def main():
    mode=sys.argv[1];cmds=commands();tx=[packet(op,i%256,x) for i,(_,op,x) in enumerate(cmds)]
    if mode=='prepare':
        with Path('wire.in').open('x') as f:
            for req in tx:f.write(req[::-1].hex()+'\n')
        return
    if mode=='capture':
        lines=Path('wire.log').read_text().splitlines();need(any(x.startswith('PASS') for x in lines),'incomplete simulation')
        frames=[[u.hex(),bytes.fromhex(v.split()[1])[::-1].hex()] for u,v in zip(tx,[l for l in lines if l.startswith('RX ')],strict=True)]
        evaluation(cmds,frames);archive('simulation.json',frames,'Icarus RTL simulation; accelerated UART');return
    if mode=='exercise-experimental-board':
        with hardware() as (call,log):
            for _,op,x in cmds:call(op,x)
            frames=log[1:]
        archive('hardware_'+str(time.time_ns())+'.json',frames,'BGRW1 COM13 115200 direct UART; experimental volatile memory');evaluation(cmds,frames);return
    if mode=='verify':
        r=json.loads(Path(sys.argv[2]).read_bytes());need(r['inputs']=={f.name:sha(f)for f in R.glob('*.v')} and r['script']==sha(R/'test.py'),'source mismatch');print(r['source']);evaluation(cmds,r['frames']);return
    raise ValueError('explicit mode required')
if __name__=='__main__':main()
