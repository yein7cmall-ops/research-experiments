"""Local-only MiniCPM reader, connected to the existing revision-aware memory Agent."""
from agent.common import *
from agent.scope_run import surface,decode,language
from agent.paced import Paced,Pause,ResourcesBusy
from agent.inference import run_jobs
from agent.memory import Agent,Ledger,Decision
import re,sys
VIEWS=('direct','rename','destination','demos','final')
DATA=SOURCE/'scope'
SWAP=str.maketrans('GHJKXYZ','JKGHZYX')
def rename(t):
    return re.sub(r'\[([GHJKXYZ])\]',lambda m:m[0].translate(SWAP),t)
def make_question(t,view):
    if view not in VIEWS:raise ValueError('unsupported view')
    cn=language(t)=='zh'
    msg=surface(rename(t) if view=='rename' else t,'direct')
    guides={
        'destination':('先在心里分清信息来自哪里、真正要写到哪里。参考项和被明确保护的项都不写。最后检查每个目的格。只输出约定格式。',
          'Silently distinguish source records from destinations. A source or protected entry stays unchanged. Verify every destination. Return just the required line.'),
        'demos':('独立例子：把[G]的[X]复制给[H]，来源不动 → WRITE H.X。仅修改[J]的[Y]和[K]的[Z] → WRITE J.Y,K.Z。站点没定，请问我 → ASK。撤销整单 → CANCEL。账号只有查看权 → DEFER。例子与本题无关。',
          'Independent examples: Copy [X] from [G] to [H], keeping the source → WRITE H.X. Edit [Y] at [J] and [Z] at [K] only → WRITE J.Y,K.Z. Site undecided, ask first → ASK. Retract the whole order → CANCEL. Read-only account → DEFER. Do not copy example answers.'),
        'final':('默读最后一次明确确认，忽略被推翻的草稿。先找例外，判断例外属于修改项还是保留项。仅输出最终修改清单，或约定的非写入动作。',
          'Work backward from the final confirmed intent. Discard superseded drafts. Decide if an exception must change or stay. Emit only the final destinations or one allowed non-edit action.')}
    if view in guides:msg[0]['content']+=' '+guides[view][0 if cn else 1]
    return msg
def parse_answer(t,v):
    action,cells=decode(t,'direct')
    if v=='rename':cells=sorted(c.translate(SWAP) for c in cells)
    return Decision(action,tuple(cells)).value()
class Mini(Paced):
    def __init__(self,path):
        p=Path(path).resolve();expected=read(SOURCE/'expected.json')
        assert len(expected)==8 and all(sha(p/k)==h for k,h in expected.items())
        super().__init__(p,'MiniCPM5-1B',None,check=False)
        self.meta.update(hashes=expected,source='openbmb/MiniCPM5-1B',revision='ac83f813ba7da263c51a9f3ec37c2072597e54af',thinking=False)
        self.net.generation_config.do_sample=False
        self.net.generation_config.temperature=None;self.net.generation_config.top_p=None;self.net.generation_config.top_k=None
    def render(self,msgs):
        return self.tok.apply_chat_template(msgs,tokenize=False,add_generation_prompt=True,enable_thinking=False)
def manifest():
    files=['reader.py','PLAN.md','agent/scope_run.py','agent/inference.py','agent/memory.py','agent/paced.py','source/expected.json']
    return {k:sha(ROOT/k) for k in files}
def inputs(sp):
    if sp not in ('development','transfer','regression','challenge'):raise ValueError(sp)
    q=rows(DATA/'inputs'/(sp+'.jsonl'))
    assert len(q)==len({r['id'] for r in q}) and all(set(r)=={'id','text'} for r in q)
    return q
def lock():
    file=OUT/'read_lock.json'
    spec=dict(files=manifest(),source=sha(DATA/'source.json'),views=list(VIEWS),limit=46,batch=16)
    if not file.exists():save(file,spec)
    if read(file)!=spec:raise RuntimeError('changed reader')
    return spec
def extract(sp):
    f=OUT/sp;source=f/'responses.jsonl.gz'
    assert sha(source)==read(f/'complete.json')['hash']
    by={v['id']:v for v in rows(source)}
    results=[]
    for q in inputs(sp):
        record={}
        for view in VIEWS:
            msg=make_question(q['text'],view);k=digest(msg);v=by[k]
            record[view]=dict(answer=parse_answer(v['answer'],view),tokens=v['tokens'],output=v['output'],capped=v['capped'])
        results.append(dict(id=q['id'],views=record))
    return results
def run(g,sp,end):
    cfg=lock();f=OUT/sp
    if sp!='development':
        assert (OUT/'selection.json').is_file() and (OUT/'selection.sha').read_text().strip()==sha(OUT/'selection.json')
    q=inputs(sp);messages={}
    for r in q:
        for v in VIEWS:
            msg=make_question(r['text'],v);k=digest(msg);messages[k]=msg
    detail=dict(split=sp,input=sha(DATA/'inputs'/(sp+'.jsonl')),lock=sha(OUT/'read_lock.json'),
        frozen=sha(OUT/'selection.json') if sp!='development' else None)
    if not (f/'complete.json').exists():
        run_jobs(g,sorted(messages.items()),f,cfg['limit'],cfg['batch'],end,detail)
    raw=rows(f/'responses.jsonl.gz')
    assert len(raw)==len(messages) and read(f/'settings.json')['details']==detail
    for r in raw:assert r['prompt_hash']==hashlib.sha256(g.render(messages[r['id']]).encode()).hexdigest()
    rows_=extract(sp);target=f/'views.jsonl.gz'
    if target.exists():assert rows(target)==rows_
    else:write_rows(target,rows_)
    print('sealed',sp,len(rows_),len(raw),sum(r['tokens'] for r in raw),sum(r['output'] for r in raw),flush=True)
if __name__=='__main__':
    low_priority()
    with single_lock(OUT/'gpu.lock'):
        m=Mini(sys.argv[1])
        for s in sys.argv[2:]:run(m,s,time.time()+3600)
