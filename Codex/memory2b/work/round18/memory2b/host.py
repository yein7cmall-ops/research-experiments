"""Trusted local host dispatcher. Never use model-generated text as a command."""
from .store import Memory,Rejected
from .gate import InvalidRequest,assess
from .local import MiniCPM,find_model
from pathlib import Path
import os,json,sys,threading

def default_db():
    root=Path(__file__).resolve().parents[1]
    if not (root/'启动记忆程序.cmd').is_file():root=Path.cwd()
    return Path(os.environ.get('MEMORY2B_DB') or root/'data'/'memory.sqlite3')
def open_store(path=None,model=None,device='auto'):
    db=path or default_db()
    if str(db)!=':memory:':
        db=Path(db).expanduser().resolve();db.parent.mkdir(parents=True,exist_ok=True)
    return Memory(db,reader=MiniCPM(model,device))

def dispatch(store,req):
    """Allow a fixed set of host operations. No file paths, shell commands, SQL or callable names from user data."""
    if not isinstance(req,dict):raise InvalidRequest('需要 JSON 对象')
    cmd=req.get('op');s=req.get('scope');key=req.get('key')
    def need(k):
        if k not in req:raise InvalidRequest('缺少 '+k)
        return req[k]
    def opt(*fields):return {k:req[k] for k in fields if k in req}
    if cmd=='health':
        model=store.reader
        try:found=find_model(getattr(model,'model_dir',None)).is_dir()
        except (OSError,ValueError):found=False
        return {'ready':getattr(model,'net',None) is not None,'available':found,'engine':getattr(model,'version','custom'),'local':True}
    if cmd=='permission':return store.set_permission(s,need('enabled'))
    if cmd=='snapshot':return dict(active=store.snapshot(s,req.get('keys')),writable=store.can_write(s),pending=store.pending(s),history=store.history(s,limit=30))
    if cmd=='get':return store.get(s,key)
    if cmd=='explain':return store.explain(s,key)
    if cmd=='remember':return store.remember(s,key,need('value'),**opt('expected_version'))
    if cmd=='withdraw':return store.withdraw(s,key,need('version'))
    if cmd=='forget':return store.forget(s,key,**opt('expected_version'))
    if cmd=='context':return store.context(s,need('keys'),**opt('max_bytes'))
    if cmd=='chat':return store.chat(s,need('keys'),need('message'),**opt('max_bytes','max_new_tokens'))
    if cmd=='assess':return assess(need('condition'),store.reader,**opt('write_when'))
    if cmd in ('propose','from_memory'):
        opts=opt('request_id','origin','auto_commit','write_when','expected_version')
        if cmd=='propose':return store.propose(s,key,need('value'),need('condition'),**opts)
        return store.from_memory(s,key,need('value'),sources=need('sources'),target=need('target'),claim=need('claim'),
                    **opt('other','lang','aliases','separate_records'),**opts)
    if cmd=='status':return store.status(s,need('ticket'))
    if cmd=='answer':return store.answer(s,need('ticket'),need('answer'),**opt('confirm_replace','auto_commit'))
    if cmd=='cancel':return store.cancel(s,need('ticket'))
    if cmd=='invalidate':return store.invalidate(s,key)
    if cmd=='commit':return store.commit(s,need('ticket'))
    if cmd=='history':return store.history(s,key,**opt('limit'))
    raise InvalidRequest('未知操作')

def response(store,req):
    try:return {'ok':True,'result':dispatch(store,req)}
    except (Rejected,InvalidRequest,ValueError,TypeError,KeyError,OSError,RuntimeError,ImportError) as ex:
        return {'ok':False,'error':str(ex)[:600],'type':type(ex).__name__}
    except Exception as ex:return {'ok':False,'error':'操作没有完成，请检查本机配置或存储状态。','type':type(ex).__name__}
