"""Anonymous logic fixtures only. No access to conversation or to the live Agent-B registry."""
from pathlib import Path
import sys,json,random,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from link import snapshot,frame,unpack,explain,seal
C=Path(__file__).resolve().parent
commands=[];targets=[];queries=[]
def add(op,data,expected):
    commands.append(frame(op,len(commands)%256,data));targets.append(expected)

def item(obj,category,context,group,value,epoch=1,report=1,actor=1,pred=2,condition=4):
    return [actor,pred,obj,category,context,condition,epoch,report,group,1,value]

def trial(name,bank,q,status,level,features=None):
    assert len(q)==8
    add(1,[0]*11,bytes(16))
    for i,r in enumerate(bank):add(2,r,bytes([i+1,0,0,0,0]+r))
    for t in range(2):
        queries.append((len(commands),name,bank,q,status,level,features));add(3,q+[0]*3,None)

nonce=list(range(11));add(0,nonce,bytes([0]*5+nonce))
a=item(10,3,1,1,3);b=item(11,3,2,2,3);c=item(12,8,1,3,1);q=[1,2,13,3,9,4,1,1]
trial('new_object',[a,b,c],q,'hypothesis',3,2)
trial('cut_first',[b,c],q,'unknown',None)
trial('cut_second',[a,c],q,'unknown',None)
trial('cut_contrast',[a,b],q,'unknown',None)
trial('same_source',[a,item(11,3,2,1,3),c],q,'unknown',None)
trial('one_object_twice',[a,item(10,3,2,2,3),c],q,'unknown',None)
trial('reverse_actor',[a,b,c],[13,2,1]+q[3:],'unknown',None)
trial('other_relation',[a,b,c],[1,9]+q[2:],'unknown',None)
trial('refute',[a,b,c,item(14,3,5,4,1)],q,'unknown',None)
trial('missing_role',[a,b,c,item(14,0,5,4,1)],q,'unknown',None)
trial('negative',[item(10,3,1,1,1),item(11,3,2,2,1),item(12,8,1,3,3)],q,'hypothesis',1,2)
trial('weak',[item(10,3,1,1,2),item(11,3,2,2,2),c],q,'hypothesis',2,2)
trial('query_only',[a,b,c],q,'hypothesis',3,2)
trial('direct',[a,b,c],a[:8],'reported',3)
trial('direct_conflict',[a,b,c,item(10,3,1,4,1)],a[:8],'conflict',None)
trial('cross_conflict',[a,b,c,item(14,8,9,4,1),item(15,7,9,5,1)],q,'conflict',None)
trial('no_future',[a,item(11,3,2,2,3,report=2),c],q,'unknown',None)
trial('report_arrived',[a,item(11,3,2,2,3,report=2),c],q[:-1]+[2],'hypothesis',3,2)
trial('past',[a,item(10,3,1,2,2,epoch=2,report=2)],a[:6]+[1,2],'reported',3)
trial('now',[a,item(10,3,1,2,2,epoch=2,report=2)],a[:6]+[2,2],'reported',2)
trial('new_epoch_unknown',[a,b,c],q[:6]+[2,2],'unknown',None)
trial('combination',[a,item(11,3,1,2,3),item(12,8,1,3,1),item(15,3,2,4,1)],q[:4]+[1]+q[5:],'hypothesis',3,6)
trial('last_slot',[item(20,4,7,8,1,actor=9)]*29+[a,b,c],q,'hypothesis',3,2)
add(2,a,b'\xff'+bytes(15));add(1,[0]*11,bytes(16))
for nonowner in [0,2,3,4,255]:add(2,a[:9]+[nonowner,3],b'\xff'+bytes(15))
add(3,q+[0,0,3],b'\xff'+bytes(15))
# Reassign every symbol, interchange evidence order and polarity; nothing names a user choice.
rnd=random.Random(5431)
for j in range(24):
    pos=1+j%3;neg=1+pos%3;u,v,w,z,k,n,o=rnd.sample(range(7,250),7)
    bank=[item(u,k,1,1,pos),item(v,k,2,2,pos),item(w,n,1,3,neg)];rnd.shuffle(bank)
    trial('rename_'+str(j),bank,[1,2,z,k,o,4,1,1],'hypothesis',pos,2)
from discover import probes
source=[dict(id='i'+str(i),record=[1,2,20+i,cat,ctx,6,1,i+1,group,1,label]) for i,(cat,ctx,group,label) in enumerate([(3,9,1,3),(3,9,2,3),(3,8,3,1),(4,9,4,1)])]
for idx,probe in enumerate(probes(source,4)):
    if not probe['ready']:continue
    qry=probe['fields'];bank=[e['record'] for e in source]
    if qry[3:6]==[3,9,6]:
        trial('open_discovery',bank,qry,'hypothesis',3,6)
        for j in range(4):trial('drop_source_'+str(j),bank[:j]+bank[j+1:],qry,'unknown' if j<2 else 'hypothesis',None if j<2 else 3)
    else:trial('open_abstain_'+str(idx),bank,qry,'unknown',None)
rows=[{'id':'x','record':a},{'id':'y','supersedes':'x','record':item(10,3,1,2,1,report=2)}]
assert snapshot(rows,1)==rows[:1] and snapshot(rows,2)==rows[1:]
if sys.argv[1]=='prepare':
    Path('wire.in').write_text(''.join(f'{x[::-1].hex()}\n' for x in commands));sys.exit(0)
log=Path('wire.log').read_text().splitlines();raw=[bytes.fromhex(l.split()[1])[::-1] for l in log if l.startswith('RX ')]
assert len(raw)==len(commands) and any(l.startswith('PASS') for l in log)
answers=[]
for i,(cmd,packet,target) in enumerate(zip(commands,raw,targets)):
    ans=unpack(cmd,packet);answers.append(ans)
    if target is not None:assert ans==target,(i,cmd,ans,target)
trace=[]
for i,name,bank,q,status,level,features in queries[::2]:
    assert answers[i]==answers[i+1]
    dec=explain(answers[i],[{'id':j} for j in range(len(bank))])
    assert (dec['status'],dec['degree'])==(status,level),(name,dec)
    if features:
        assert dec['example_mask']==features and dec['first_spike']==41,(name,dec)
        assert len(dec['evidence'])==2 and len(dec['outside'])>=1
        assert all(bank[x][-1]==level for x in dec['evidence'])
        assert any(bank[x][-1]!=level for x in dec['outside'])
    trace.append(dict(name=name,query=q,events=bank,rx=raw[i].hex(),decision=dec))
report={'backend':'Icarus RTL UART simulation, anonymous symbols only','frames':len(raw),'checks':len(trace),'input_sha':seal([x.hex() for x in commands]),'trace':trace}
print('PASS',len(raw),'frames',len(trace),'paired anonymous checks',seal(report));print('derived:',trace[0]['decision']);print('combined:',trace[21]['decision'])
path=C/'simulated.json'
if path.exists():assert json.loads(path.read_bytes())==report
else:
    with path.open('x') as f:json.dump(report,f,indent=2)
