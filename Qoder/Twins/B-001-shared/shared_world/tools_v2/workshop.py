"""S-001: shared 2-D environment, private F01 matrices and persistent tools."""
import torch as T,random,hashlib,json,math,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ARMS=['open','offline','erased','flipped','solo']
WIDTH,HEIGHT=12,8
CELLS=WIDTH*HEIGHT
DEVICES=24
DELTAS=((-1,0),(1,0),(0,-1),(0,1),(0,0))
WAIT=4

# Per-agent private storage that carries learned values and one-step context.
# Body, RNG, shared objects, temporary arithmetic and observer logs are separate.
MEMORY_CAP=696
MEMORY_LAYOUT={
    'weights': ((256,), T.int16),  # clamped to +/-32767 before storage
    'cues': ((4,4), T.int32),      # signed +/-65536
    'policy': ((8,8), T.int8),     # targets 8*(8*hit - 2*cost) in [-48,64]
    'inbox': ((4,), T.long),
    'previous': ((3,), T.long),
}

def private_memory(batch,n,device):
    sizes={name:math.prod(shape)*dtype.itemsize for name,(shape,dtype) in MEMORY_LAYOUT.items()}
    if sum(sizes.values())>MEMORY_CAP:
        raise MemoryError(f'Private memory needs {sum(sizes.values())} bytes per agent, limit {MEMORY_CAP}')
    buffers={name:T.zeros((batch,n,*shape),dtype=dtype,device=device)
             for name,(shape,dtype) in MEMORY_LAYOUT.items()}
    buffers['inbox'].fill_(-1)
    return buffers,sizes

def geometry():
    # Flat cell IDs are for storage only. Test both bounds before linearizing.
    neighbors=[]
    for p in range(CELLS):
        x,y=p%WIDTH,p//WIDTH
        neighbors.append([(y+dy)*WIDTH+(x+dx) if 0<=x+dx<WIDTH and 0<=y+dy<HEIGHT else p
                          for dx,dy in DELTAS])
    return neighbors

OBJECTS=[3,6,0,7,2,4,1,5]
LAT=[241,241,170,106,82,68,59,53,48,44,41,38,36,34,32,30,29,28,27,26,25,24,23,23,22,22,21,20,20,20,19,19,18,18,18,17,17,17,16,16,16]
KEYS='moves hits claims wait limited cost take place write link unlink send delivered relayed useMark markShift good bad useSignal signalShift personal corrected soloReads exploreSend'.split()
FIELDS='p dest fuel end demand mode neutral y rawL rawR rawU rawD left right up down post device bit seen connected writer wrote placed hand tool cost bonus signal speaker route packet exp social alt zero inverse witness delta edge changed state diff learned toolQ random aux msgT ownUse cross oldHint newHint object ready removedY'.split()
PLAN='1fb98a8148e034901b472fae5fab1dbb2abcf8e1ff944ecb3c31dbfbfc15a3ec'
sha=lambda b:hashlib.sha256(b).hexdigest()
pack=lambda z:json.dumps(z,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def traces():
    out=[]
    for p in range(17):
        obj=OBJECTS[(p//2)%8];hist=[0]*16;v=[0]*256
        x=[15<<(4*(obj&3)),0x1111<<(obj>>2),0x8421 if p&1 else 0x1842,0x4218] if p<16 else [0]*4
        for gain,pat in zip((4,2,1,0),x):
            z=[4*(pat>>j&1)-1 for j in range(16)]
            for i in range(16):
                for j in range(16):v[i*16+j]+=z[i]*hist[j]
            hist=[a+gain*b for a,b in zip(hist,z)]
        # Use the identical private matrix for both axes; a fixed permutation
        # yields two new eligibility traces without leaking the hidden outcomes.
        vertical=[v[((i+5)%16)*16+(j+5)%16] for i in range(16) for j in range(16)]
        out.append([b for a in (v,vertical) for b in (a,[a[j*16+i] for i in range(16) for j in range(16)])])
    return out

def initial(seed,n):
    g=random.Random(seed)
    kinds=g.sample(list(range(8))*(CELLS//8),CELLS)
    signs=[g.randrange(4) for _ in range(8)]
    return [g.randrange(1,65536),g.randrange(CELLS),*kinds,*[signs[k] for k in kinds],
            *[g.randrange(2) for _ in kinds],*g.sample(range(CELLS),DEVICES),
            *g.sample(range(CELLS),n),*g.sample(range(1,65536),n),
            *[g.randrange(2) for _ in range(n)],*g.sample(range(1,2**30),n)]

def score_move(q,f,d,r,lat,valid,faces):
    drive=(20+(2*d-1).unsqueeze(-1)*q.sign()*((q.abs()+8191)>>13)).clamp(4,38)
    delay=lat[drive.long()]
    explore=((r>>7)&7)==0
    tie=(faces-((r>>2)&3).unsqueeze(-1))%4
    ranks=T.where(explore.unsqueeze(-1),0,delay)*4+tie
    chosen=ranks.masked_fill(~valid,4096).argmin(-1)
    best=delay.masked_fill(~valid,4096).amin(-1)
    wait=(f<4)|T.where(explore,((r>>4)&3)==3,lat[(36-f).long()]<best)
    return T.where(wait,WAIT,chosen)

def avgdiff(x):
    y=x.double();return [y.mean().item(),y.std().item()/math.sqrt(len(x)) if len(x)>1 else None]

@T.inference_mode()
def simulate(first,batch,n,steps,device='cpu',price=1,topology=2,epsilon=25,record=False,heartbeat=None,wind=False):
    assert 1<=n<=CELLS and batch>0 and 0<=topology<=3 and 0<steps<=2048 and 0<price<=3 and 0<=epsilon<=100
    def arr(x):return T.tensor(x,dtype=T.long,device=device)
    def zeros(*dims):return T.zeros(dims,dtype=T.long,device=device)
    seeds=[initial(k,n) for k in range(first,first+batch)];base=arr(seeds).repeat_interleave(5,0)
    B=batch*5;I=T.arange(n,device=device);J=T.arange(B,device=device);world=J[:,None];arm=world%5
    who=I.expand(B,n);actor=(arm!=4)|(who==0);sites=T.arange(CELLS,device=device)
    faces=T.arange(4,device=device);bits=T.arange(2,device=device)
    neighbors=arr(geometry())
    weather,site=base[:,:2].unbind(1)
    kinds,pol,swap,tools,p,r,d,u=base[:,2:].split([CELLS]*3+[DEVICES]+[n]*4,dim=1)
    f=zeros(B,n)+24
    private,sizes=private_memory(B,n,device)
    W=private['weights'];memory=private['cues'];policy=private['policy']
    inbox=private['inbox'];prev,ctx0,spent0=private['previous'].unbind(-1)
    V=arr(traces()).int();lat=arr(LAT)
    # Layout: deviceID, code, attached, author, write time, last put time. Empty=-1.
    board=zeros(B,CELLS,6)-1;board[world,tools,0]=T.arange(DEVICES,device=device);board[world,tools,2]=0
    bag=zeros(B,n,6)-1;cool=zeros(B,CELLS)
    actions=T.arange(8,device=device);totals=zeros(B,len(KEYS));log=[];prestock=[];intervals=[]
    cut=steps//3;flip=steps//2+1;integrity=zeros(1)
    for tick in range(1,steps+1):
        if heartbeat and tick%32==1:heartbeat(tick)
        if tick==flip:pol[J,site]^=3
        if tick>cut:inbox.fill_(-1)
        gust=(weather&7).clamp_max(WAIT) if wind else T.full_like(weather,WAIT)
        ready=cool[world,p]==0;local=kinds[world,p];adj=neighbors[p]
        ground=board[world,p];dev,bit,connected,author,wt,put=ground.unbind(2);held=bag[:,:,0]>=0;exists=dev>=0
        seen=T.where((arm==2)|(f==0)|(bit<0),-1,bit^(swap[world,p]*(arm==3)))
        sig,src,route,sent=inbox.unbind(2);sig=T.where(f==0,-1,sig)
        # F01 currents and biology. No map or global rule is read by the decision function.
        idx=T.where(f>0,2*local+ready,16);elig=V[idx];raw=(W.unsqueeze(2)*elig).sum(-1)
        mark=memory[world,who,seen.clamp_min(0)]*(seen>=0).unsqueeze(2);speech=memory[world,who,2+sig.clamp_min(0)]*(sig>=0).unsqueeze(2)
        opposite=memory[world,who,1-seen.clamp_min(0)]*(seen>=0).unsqueeze(2)
        q=raw+mark+speech;options=T.stack([q,raw+speech,raw+speech+opposite,raw+mark,raw],2)
        mode,zero,inverse,nosig,neutral=score_move(options,f[:,:,None],d[:,:,None],r[:,:,None],lat,(adj[:,:,:4]!=p[:,:,None]).unsqueeze(2),faces).unbind(2)
        mode=T.where(actor,mode,WAIT)
        moving=(mode<WAIT)&actor;exp=((r>>7&7)==0)&(f>=4);ch=mode.clamp_max(3)
        # The tool action is chosen BEFORE the outcome. Equal initial values, random ties.
        ctx=4*held.long()+2*exists.long()+d
        permit=(arm==0)&(tick<=cut)&(topology>0)
        legal=T.stack([actor,exists&~held,~exists&held,exists,exists,exists,permit.expand_as(actor),permit.expand_as(actor)],2)
        value=policy[world,who,ctx].long();randomize=(u%100)<epsilon
        # A private counter-based token per option; tie ranking is independent of observations.
        rand=((u.unsqueeze(-1)^(actions*48271))*1103515245+12345)&0x7fffffff
        ranks=T.where(randomize.unsqueeze(-1),0,value)*2147483648+rand
        want=T.where(moving&(f>=4+price),T.where(legal,ranks,-2**60).argmax(2),0)
        # Simultaneous proposals. Per-location contention has a deterministic rotating priority.
        same=p[:,:,None]==p[:,None,:];priority=(I-(tick-1))%n;earlier=priority[None,:]<priority[:,None]
        edit=(want>=1)&(want<=5);lose=(same&earlier&edit[:,None,:]).any(2)
        tool=T.where(edit&lose,0,want);take=tool==1;putdown=tool==2;write=(tool==3)|(tool==4);switch=tool==5;talk=tool>=6
        cost=(tool!=0).long()*price
        # Only now are outcomes made available to any actor.
        rule=pol[world,p]
        y=(ch&1)^((rule>>(ch>>1))&1)
        removed=T.where(zero==WAIT,-1,(zero&1)^((rule>>(zero>>1))&1))
        hit=moving&(y==d);contender=hit&ready;win=contender&~(same&earlier&contender[:,None,:]).any(2)
        before=raw.gather(2,ch.unsqueeze(2)).squeeze(2);pred=q.gather(2,ch.unsqueeze(2)).squeeze(2);direction=2*y-1
        change=moving&(before*direction<32768);used=elig[world,who,ch]
        update=used*(change*direction).int().unsqueeze(2);newW=(W+update).clamp(-32767,32767)
        updated=(newW*used).sum(2);personal=change&(before*direction<=0)&(updated*direction>0)
        # Prediction-error plasticity: only seen cues and the tried action change. Never reward a mark or a message.
        coeff=T.where(pred*direction<32768,16384,0)*direction*moving
        mod=faces==ch.unsqueeze(2);stim=T.cat([(seen.unsqueeze(2)==bits),(sig.unsqueeze(2)==bits)],2)
        contribution=mark.gather(2,ch.unsqueeze(2)).squeeze(2)
        oldHint=contribution.clone()
        memory.copy_((memory+stim.unsqueeze(3)*mod.unsqueeze(2)*coeff[:,:,None,None]).clamp(-65536,65536))
        newHint=memory[world,who,seen.clamp_min(0),ch]*(seen>=0)
        if tick>1:
            last=policy[world,who,ctx0,prev].long();ret=hit.long()*8-spent0*2
            revised=last+((ret*8-last).sign()*((ret*8-last).abs()+3)//4)
            policy[world,who,ctx0,prev]=T.where(actor,revised,last).to(policy.dtype)
        chosen=value.gather(2,tool.unsqueeze(2)).squeeze(2)
        private['previous'].copy_(T.stack((tool,ctx,cost),-1))
        # Write and movement commit to the same world. Each location has at most one writer this tick.
        alter=(take|putdown|write|switch);candidate=ground.clone();candidate=T.where(take.unsqueeze(2),-1,candidate);candidate=T.where(putdown.unsqueeze(2),bag,candidate)
        candidate[:,:,1]=T.where(write,tool-3,candidate[:,:,1]);candidate[:,:,2]=T.where(switch,1-connected,candidate[:,:,2]);candidate[:,:,3]=T.where(write,who,candidate[:,:,3]);candidate[:,:,4]=T.where(write,tick,candidate[:,:,4]);candidate[:,:,5]=T.where(putdown,tick,candidate[:,:,5])
        bag=T.where(take.unsqueeze(2),ground,T.where(putdown.unsqueeze(2),-1,bag))
        grid=p.unsqueeze(2)==sites;which=(grid&alter.unsqueeze(2)).long();chooser=which.argmax(1)
        board=T.where(which.any(1).unsqueeze(2),candidate[world,chooser],board)
        cool=T.where((grid&win.unsqueeze(2)).any(1),12,(cool-1).clamp_min(0))
        # A transmitter sends ONE bit, direct at the same cell or via an attached component
        # on the sender site at the start of the tick. Both channels reach the next tick.
        direct=same&(topology!=3)
        # Sender and recipient must have been at orthogonal neighbors before the move.
        dx=((p%WIDTH)[:,:,None]-(p%WIDTH)[:,None,:]).abs()
        dy=((p//WIDTH)[:,:,None]-(p//WIDTH)[:,None,:]).abs()
        forward=(dx+dy==1)&(connected[:,None,:]==1)&(topology>=2)
        eligible=(direct|forward)&talk[:,None,:]&(I[None,:]!=I[:,None])
        rank=T.where(eligible,priority+n*forward,4*n);speaker=rank.argmin(2);got=eligible.any(2)&actor&(tick<cut)
        relayed=got&(rank.amin(2)>=n);nextbox=T.stack([tool[world,speaker]-6,speaker,relayed.long(),zeros(B,n)+tick],2)
        nextbox=T.where(got.unsqueeze(2),nextbox,-1)
        dest=adj[world,who,mode]
        if wind:dest=T.where(moving,neighbors[dest,gust[:,None]],p)
        end=T.where(moving,f-4-cost+4*win,((f-1).clamp_min(0)+6).clamp_max(24));end=T.where(actor,end,f)
        # Read-only assessor fields. Witness author is NEVER an input to any agent discovery or choice.
        witness=(seen>=0)&(author>=0)&(author!=who)&(p[world,author.clamp_min(0)]!=p)&(wt>cut)&(wt>put)&(tick>cut)&~exp&moving&(zero<WAIT)&actor
        effect=witness&(mode!=zero)&(removed!=y);harm=effect&~hit
        smove=(sig>=0)&moving&~exp&(mode!=nosig);oldpred=pred*direction
        values=[moving,hit,win,~moving&(f>=4),f<4,cost,take,putdown,write,switch&(connected==0),switch&(connected==1),talk,got,relayed,seen>=0,effect,effect&hit,harm,sig>=0,smove,personal,personal&(oldpred<0),witness,talk&randomize]
        totals+=(T.stack(values,2)*actor.unsqueeze(2)).sum(1)
        integrity+=(end.min()<0).long()+(end.max()>24).long()+(((board[:,:,0]>=0).sum(1)+(bag[:,:,0]>=0).sum(1))!=DEVICES).any().long()
        if record:
            delta=(newW-W).abs().argmax(2);v0=W[world,who,delta];v1=newW[world,who,delta]
            data=[p,dest,f,end,d,mode,neutral,T.where(moving,y,-1),*raw.unbind(2),*q.unbind(2),T.where(moving,updated,0),dev,bit,seen,connected,author,wt,put,bag[:,:,0],tool,cost,win,sig,src,route,T.where(talk,tool-6,-1),exp,randomize,nosig,zero,inverse,witness,delta,v0,v1,change,v1-v0,personal,chosen,r,u,sent,smove,effect,oldHint,newHint,local,ready,removed]
            assert len(data)==len(FIELDS)
            log.append(T.stack(data,2).cpu().tolist());prestock.append(T.cat((gust[:,None],site[:,None],cool,board.flatten(1)),1).cpu().tolist())
        if tick in (cut,flip-1,steps):intervals.append(totals.clone())
        W.copy_(newW);inbox.copy_(nextbox)
        p,f,d=dest,end,d^hit.long()
        weather=(weather>>1)^((weather&1)*0xb400);r=((r<<1)&65535)|((r>>15^r>>13^r>>12^r>>10)&1)
        u=(u*1664525+1013904223)&0xffffffff
    assert int(integrity.item())==0 and (device=='cpu' or totals.is_cuda)
    totals=totals.reshape(batch,5,-1);vec=totals.sum(0).tolist();diff={}
    for key in ['hits','claims','cost','moves','wait']:
        val=totals[:,:,KEYS.index(key)]
        for i,j in [(0,1),(1,2),(1,3)]:diff[ARMS[i]+'-'+ARMS[j]+'-'+key]=avgdiff((val[:,i]-val[:,j])/(n*steps))
    result=dict(version="S-001/2D",width=WIDTH,height=HEIGHT,devices=DEVICES,wind=wind,first=first,batch=batch,n=n,steps=steps,price=price,topology=topology,epsilon=epsilon,cut=cut,flip=flip,arms={arm:dict(zip(KEYS,z)) for arm,z in zip(ARMS,vec)},diff=diff,worldsWithEffect=(totals[:,:,KEYS.index('markShift')]>0).sum(0).tolist(),intervals=[x.view(batch,5,-1).sum(0).tolist() for x in intervals])
    checksum=hashlib.sha256()
    for x in [kinds,pol,swap,W,p,d,r,u,f,memory,policy,board,bag,cool,inbox,totals]:checksum.update(x.contiguous().cpu().numpy().astype('<i4').tobytes())
    result['memory']=dict(capBytes=MEMORY_CAP,bytesPerAgent=sum(sizes.values()),layout=sizes)
    result['sha']=checksum.hexdigest()
    if record:return result,log,prestock
    return result
