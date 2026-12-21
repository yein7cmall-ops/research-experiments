"""Optional track for typed records, where scope, ownership and the claim are supplied by a trusted host."""
from contextvars import ContextVar
from pathlib import Path
import json
from memory2b import Memory,InvalidRequest
from memory2b.risk import softmax,normal
from memory2b.gate import validate,question
_FROM_BOUND=ContextVar('approved_record_input',default=None)
def cutoff():
    return json.loads(Path(__file__).with_name('record_policy.json').read_text('utf8'))['cutoff']
def bind(label,text,lang):
    return label+('：' if lang=='zh' else ': ')+text
def bare(target,statement,claim,lang):
    return dict(lang=lang,target=target,other='',claim=claim,sentences=[statement])
class RecordMemory(Memory):
    """Full + owner-verified veto or strictly isolated one-read mode. Default remains a dry run."""
    def _after_assessment(self,q,result,write_when):
        info=_FROM_BOUND.get()
        if not info or info[0] is not self or q!=info[1] or write_when!='T' or info[4]!='verify':return result
        z=info[2](info[3])
        _,tag,gap=softmax(z['scores']);extra=z.get('tokens',0)
        if not isinstance(extra,int) or extra<0:raise InvalidRequest('invalid token count')
        info[5].update(read=True,extra=extra,tag=tag,gap=gap)
        if tag!='T' and gap>=cutoff():
            return dict(result,action='ASK',guard=['record_disagreement'],question=question(q))
        return result
    def propose_record(self,scope,key,value,*,owner,claim,records,lang='zh',mode='isolate',reader=None,
                      request_id=None,auto_commit=False,expected_version=None):
        """records maps distinct owner names to authoritative keys in a single scope.
        Use only for already independent record texts. No self-discovered authorization.
        """
        if mode not in ('isolate','verify') or lang not in ('en','zh'):raise InvalidRequest('未知模式或语言')
        if not isinstance(records,dict) or not 1<=len(records)<=2 or (len(records)!=2 and mode=='verify'):
            raise InvalidRequest('请按对象指定独立的来源字段')
        owner=validate(owner,'owner',180);claim=validate(claim,'claim',800)
        if owner not in records or any(not isinstance(k,str) or k.strip()!=k for k in records):raise InvalidRequest('未提供目标的来源字段')
        pairs=[(validate(a,'label',180),validate(b,'source',160)) for a,b in records.items()]
        if len({normal(a) for a,b in pairs})!=len(pairs) or len({b for a,b in pairs})!=len(pairs):
            raise InvalidRequest('两条记录必须有不同的归属和键')
        if any(':' in normal(a) or '\n' in a for a,b in pairs):raise InvalidRequest('名称不能包含冒号或换行')
        if any(normal(a) in normal(b) for a,_ in pairs for b,_ in pairs if a!=b):
            raise InvalidRequest('请使用无歧义的对象名称')
        if not self.can_write(scope):return dict(action='DEFER',reason='permission_denied')
        call=reader or self.reader
        if not call:raise InvalidRequest('未提供读取器')
        picked=[(a,b) for a,b in pairs if a==owner or mode=='verify']
        snap=self.snapshot(scope,[b for a,b in picked])
        if len(snap)!=len(picked):
            self.invalidate(scope,key)
            return dict(action='ASK',reason='missing_source')
        if any(not isinstance(z['value'],str) for z in snap.values()):raise InvalidRequest('来源必须是独立文本')
        statements={a:snap[b]['value'] for a,b in picked}
        from memory2b.gate import normalize,preflight
        for a,text in statements.items():
            check=normalize(dict(claim=a,target=a,sentences=[text,a],lang=lang))
            if preflight(check)=='untrusted_text':
                self.invalidate(scope,key)
                return dict(action='ASK',reason='untrusted_text')
        raw=bare(owner,statements[owner],claim,lang)
        other=next((a for a,b in picked if a!=owner),'')
        q=normalize(dict(target=owner,other=other,lang=lang,claim=bind(owner,claim,lang),
                    sentences=[bind(a,statements[a],lang) for a,b in picked]))
        meta={};token=_FROM_BOUND.set((self,q,call,raw,mode,meta))
        def single(model_input):
            if model_input!=q:raise InvalidRequest('对象绑定发生变化')
            return call(raw)
        try:
            result=self.propose(scope,key,value,q,request_id=request_id,expected_version=expected_version,auto_commit=auto_commit,
                reader=single if mode=='isolate' else call,dependencies={b:snap[b]['version'] for a,b in picked})
        finally:_FROM_BOUND.reset(token)
        if result.get('detail') is not None:
            result['record_audit']={**meta,'mode':mode,'total_input_tokens':result['detail'].get('tokens',0)+meta.get('extra',0) if meta or mode=='isolate' or result['detail'].get('action')!='WRITE' and not result['detail'].get('guard') else None}
        return result
