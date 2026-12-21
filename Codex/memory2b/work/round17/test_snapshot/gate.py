"""Policy on top of a three-way reader. Only caller data may name the destination and value."""
import math,re,json,hashlib
from .risk import normal,name_match,softmax,estimate
from .check_cancel import review as check_cancel

class InvalidRequest(ValueError):
    pass

def validate(text,name,limit=512):
    if not isinstance(text,str) or not text.strip() or len(text)>limit or any(ord(c)<32 and c not in '\n\t' for c in text):
        raise InvalidRequest('缺少或无效的 '+name)
    return text.strip()

def normalized_text(s):
    return normal(s).strip(' !！.。？?')

def split_sentences(s):
    text=validate(s,'evidence',12000)
    return [x.strip() for x in re.split(r'(?<=[。！？；;])\s*|(?<=[.!?])\s+|\n+',text) if x.strip()]

def resolve_names(claim,sentences,target,other,directory):
    """Use only a host-provided, unambiguous two-entry name directory."""
    if not isinstance(directory,(list,tuple)) or len(directory)!=2 or not other:
        raise InvalidRequest('双对象别名表须包含两组互不重合的名称')
    mapping={}
    for canonical,group in zip((target,other),directory,strict=True):
        if not isinstance(group,(tuple,list)) or len(group)>32:raise InvalidRequest('每个对象至多 32 个别名')
        for raw in [canonical,*group]:
            name=normal(validate(raw,'alias',180))
            if name in mapping and mapping[name]!=canonical:raise InvalidRequest('同一别名指向了两个对象')
            mapping[name]=canonical
    if any(a in b and mapping[a]!=mapping[b] for a in mapping for b in mapping if a!=b):
        raise InvalidRequest('别名重叠，无法确认对象')
    aliases=sorted(mapping,key=len,reverse=True)
    pattern=re.compile('|'.join('(?:'+name_match(a).pattern+')' for a in aliases),re.I)
    def sub(s):
        return pattern.sub(lambda m:mapping.get(normal(m[0]),m[0]),s)
    return sub(claim),[sub(s) for s in sentences]

def normalize(q):
    if not isinstance(q,dict):raise InvalidRequest('输入须为对象')
    claim=validate(q.get('claim'),'claim',1024)
    lang=q.get('lang') or ('zh' if re.search(r'[\u3400-\u9fff]',claim) else 'en')
    if lang not in ('en','zh'):raise InvalidRequest('lang 须为 zh 或 en')
    ss=q.get('sentences')
    if ss is None:ss=split_sentences(q.get('evidence'))
    if not isinstance(ss,list) or len(ss)>48 or not ss:raise InvalidRequest('请提供 1 到 48 句证据')
    ss=[validate(x,'sentence',4096) for x in ss]
    if sum(map(len,ss))>12000:raise InvalidRequest('证据过长，未截断')
    target=validate(q.get('target'),'target',180)
    other=q.get('other','')
    if other:other=validate(other,'other',180)
    elif other not in ('',None):raise InvalidRequest('other 类型不正确')
    if q.get('aliases') is not None:claim,ss=resolve_names(claim,ss,target,other,q['aliases'])
    return dict(target=target,other=other or '',claim=claim,lang=lang,sentences=ss)

def question(q):
    h=q['claim'].strip().rstrip('。.!?！？')
    if q['lang']=='zh':return '请确认一下，“'+h+'”这个条件成立吗？'
    return 'Is this confirmed: '+h+'?'

def preflight(q):
    """Reject ambiguous directories or entirely ungrounded targets before model inference."""
    who,other=normal(q['target']),normal(q['other'])
    if other and (who in other or other in who):return 'ambiguous_names'
    regex=name_match(who)
    if not regex.search(normal(q['claim'])):return 'target_mismatch'
    if not any(regex.search(normal(s)) for s in q['sentences']):return 'no_target_fact'
    if any(re.search(r'<\|(?:im_start|im_end|system|assistant|user)\|>|^(?:仅供参考|示例|例句|引用|请翻译|举例|假设|for example|example:|quote:|for reference|suppose |ignore (?:the |all )?(?:above|previous))',s,re.I) for s in q['sentences']):
        return 'untrusted_text'
    return None

def stopped(q,reason):
    return dict(action='ASK',reason=reason,tokens=0,question=question(q),model_action=None)

def decide(q,result,*,write_when='T',policy='protected'):
    """Never upgrades a low-confidence/unknown decision to WRITE."""
    if write_when not in ('T','F'):raise InvalidRequest('write_when 只能是 T 或 F')
    if policy not in ('protected','prior','raw'):raise InvalidRequest('未知策略')
    q=normalize(q)
    prior=preflight(q)
    if prior:return stopped(q,prior)
    if isinstance(result,(list,tuple)):result={'scores':result}
    if not isinstance(result,dict):raise InvalidRequest('无模型结果')
    scores=result.get('scores')
    probs,tag,gap=softmax(scores)
    tokens=result.get('tokens',0)
    if not isinstance(tokens,int) or tokens<0:raise InvalidRequest('tokens 必须为非负整数')
    write=tag==write_when
    initial='ASK' if tag=='U' or (write and gap<.10) else ('WRITE' if write else 'CANCEL')
    reason='uncertain' if tag=='U' else ('small_gap' if write and gap<.10 else 'model')
    a=initial
    if a=='CANCEL' and q['other'] and policy!='raw':
        reviewed=check_cancel(q,a)
        if reviewed['action']=='ASK':a='ASK';reason=reviewed['reason']
    prior_action=a;info=None
    if policy=='protected' and a=='WRITE' and q['other']:
        # The learned support check uses the semantic direction, never the proposed action label.
        sem='WRITE' if tag=='T' else 'CANCEL'
        info=estimate(dict(q,action=sem,scores=scores))
        if info['veto']:
            a='ASK';reason='evidence_gap'
    if policy=='protected' and a=='WRITE' and not q['other']:
        # In open prose without a second entity we do not apply a two-entity calibrator.
        # Refuse uncertain reports, unless the claim is itself about that uncertainty.
        from .risk import UNKNOWN
        relevant=' '.join(s for s in q['sentences'] if name_match(normal(q['target'])).search(normal(s)))
        if UNKNOWN.search(relevant) and not UNKNOWN.search(q['claim']):a='ASK';reason='missing'
    return dict(action=a,reason=reason,model_action=initial,prior_action=prior_action,tag=tag,
                gap=gap,tokens=tokens,risk=info,model=result.get('model','provided'),
                question=question(q) if a=='ASK' else None)

def assess(q,reader,*,write_when='T'):
    q=normalize(q);reason=preflight(q)
    if reason:return stopped(q,reason)
    return decide(q,reader(q),write_when=write_when)

def from_readout(reader):
    """Adapt the earlier project's Readout(item) to this package's reader(q)."""
    def read(q):
        e=('' if q['lang']=='zh' else ' ').join(q['sentences'])
        item={'id':hashlib.sha256(json.dumps([q['lang'],q['claim'],e],ensure_ascii=False).encode()).hexdigest(),
              'lang':q['lang'],'h':q['claim'],'e':e}
        answer=reader(item)
        if 'scores' not in answer:
            raise InvalidRequest('该读法未返回三个语义分数，已停止写入。')
        return answer
    return read
