"""Encode a visible instruction under a candidate-cell view. Does not import new labels."""
from features import *
CELLS=[g+'.'+x for g in 'GHJK' for x in 'XYZ']
CELL=OUT/'cell'
def view(t,cell):
    a,b=cell.split('.')
    def mark(m):
        k=m[1]
        if k in 'GHJK':return '[THIS_ROW]' if k==a else '[ROW]'
        return '[THIS_FIELD]' if k==b else '[FIELD]'
    return 'For the cell at THIS_ROW and THIS_FIELD, decide if the quoted edit includes it.\n'+re.sub(r'\[([GHJKXYZ])\]',mark,t)+'\nIncluded:'
def questions_for(sp):
    if sp=='composition':
        f=SOURCE/'composition/inputs.jsonl';q=rows(f);assert len(q)==128 and all(set(t)=={'id','text'} for t in q);return q
    return text_inputs(sp)
def grid(sp):
    q=questions_for(sp);bank={};idx=[]
    for r in q:
        ids=[]
        for k in CELLS:
            prompt=view(r['text'],k);ids.append(bank.setdefault(prompt,len(bank)))
        idx.append(ids)
    return list(bank),np.array(idx)
def process(g,sp):
    d=CELL/sp;d.mkdir(parents=True,exist_ok=True)
    if sp not in ('train','development'):assert sha(CELL/'choice.json')==load(CELL/'choice.sha').strip()
    data,ix=grid(sp)
    lock=dict(source=sha(Path(__file__)),method=sha(ROOT/'CELL.md'),features=sha(ROOT/'features.py'),inputs=digest(data),map=digest(ix.tolist()),
        selected=sha(CELL/'choice.json') if sp not in ('train','development') else None)
    if (d/'inputs.json').is_file():assert lock==read(d/'inputs.json')
    else:save(d/'inputs.json',lock)
    if (d/'done.json').exists():assert sha(d/'features.npz')==read(d/'done.json')['sha'];return
    torch=g.cuda;block=40;datax=[];data_len=[];st=time.monotonic()
    for j in range(0,len(data),block):
        g.safe(stoptime);path=d/'chunks'/(str(j)+'.npz')
        if not path.is_file():
            b=g.tok(data[j:j+block],add_special_tokens=True,padding=True,return_tensors='pt').to('cuda')
            with torch.inference_mode():
                z=g.net.model(**b,output_hidden_states=True,use_cache=False,return_dict=True)
                h=torch.stack([torch.nn.functional.normalize(x[:,-1].float(),dim=-1) for x in (z.hidden_states[16],z.last_hidden_state)],dim=1)
                blockbuf=io.BytesIO();np.savez_compressed(blockbuf,X=h.cpu().numpy(),counts=b.attention_mask.sum(1).cpu().numpy())
                atomic(path,blockbuf.getvalue())
            del z,b,h
        with np.load(path,allow_pickle=False) as v:datax.append(v['X']);data_len.append(v['counts'])
        if (j//block)%20==0:print('cells',sp,j,len(data),round(time.monotonic()-st,1),flush=True)
    buf=io.BytesIO();np.savez_compressed(buf,X=np.concatenate(datax),counts=np.concatenate(data_len),positions=ix)
    f=d/'features.npz';atomic(f,buf.getvalue())
    if sp=='composition':
        xx,ln=[],[];q=questions_for(sp)
        for j in range(0,len(q),24):
            g.safe(stoptime);x,l=encode(g,[r['text'] for r in q[j:j+24]]);xx.append(x);ln.append(l)
        buf=io.BytesIO();np.savez_compressed(buf,X=np.concatenate(xx),tokens=np.concatenate(ln));atomic(d/'intent.npz',buf.getvalue())
    save(d/'done.json',dict(sha=sha(f),seconds=time.monotonic()-st,inputs=sha(d/'inputs.json'),count=len(data),tokens=int(sum(np.concatenate(data_len))),
        model=g.meta,intent=sha(d/'intent.npz') if sp=='composition' else None))
    print('complete',sp,len(data),round(time.monotonic()-st,1),flush=True)
if __name__=='__main__':
    low_priority();stoptime=time.time()+3600
    with single_lock(OUT/'gpu.lock'):
        m=Mini(sys.argv[1])
        for sp in sys.argv[2:]:process(m,sp)
