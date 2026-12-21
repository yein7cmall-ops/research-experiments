"""Bounded veto policy. An affirmative two-entity WRITE may become ASK, never the reverse."""
import re,json,math,hashlib,itertools
from pathlib import Path
from functools import lru_cache
from memory2b import Memory,normalize
from memory2b.risk import normal,name_match,features,UNKNOWN,LINK
from memory2b.gate import question
from memory2b.evidence import NO_DATA

PROXY=re.compile(r'(?:替.{0,12}(?:传|转|答|通知|报|说|捎)|代(?:答|转|报|传)|转告|转达|捎话|受托|传话|代为|帮.{0,8}报个信|on behalf of|\b(?:speaking|speak|spoke|answering|responding|reporting|responded) for\b|\bpass(?:ed)? (?:along|on)\b|\brelay(?:ed|ing)?\b|\basked .{1,40} to (?:tell|inform|report|speak|notify))',re.I)
OPEN=re.compile(r"尚待|还在(?:等|核实|确认|审批|商量)|等(?:确认|决定|结果|答复|通知)|有待|待(?:确认|定|批复|审核|核实|审批|通知)|(?:可能|或许|也许|打算|准备|计划|只说|只提|只谈)|\b(?:might|maybe|possibly|uncertain|pending|planning|plan(?:s|ned)? to|intends? to|waiting (?:on|for)|hopes? to|still deciding|only mentioned|may yet)\b",re.I)
BLOCKED=re.compile(r"(?:没能|无法|未能|没法|没|未|不)(?:拿到|读到|获取|看见|看到|查到|找到|取得|得知|获知|联系到|联系上|打开|接通)|(?:could(?:n't| not)|unable to|wasn't able to|failed to|did(?:n't| not)|can't|cannot) (?:access|find|obtain|get (?:a (?:copy|reply|response)|hold of)|reach|locate|view|open|verify|contact|check|read|confirm|see)\b",re.I)
def signals(q,v):
    out=set()
    if not q.get('other') or v.get('action')!='WRITE' or v.get('tag')!='T':return out
    ss=[normal(x) for x in q['sentences']];who=name_match(normal(q['target']));other=name_match(normal(q['other']))
    claim=normal(q['claim']);full=' '.join(ss)
    local=' '.join(s for s in ss if who.search(s))
    ft=features(dict(q,action='WRITE',scores=[0.,0.,0.]))
    def push(condition,key):
        if condition:out.add(key)
    # Expose only coarse, human-auditable predicates. No data-specific literals.
    def bucket(x,name,thresholds):
        for n in thresholds:push(x<n/100,name+'<'+str(n))
    push(bool(PROXY.search(full) and not PROXY.search(claim)),'proxy')
    push(bool((BLOCKED.search(local) or NO_DATA.search(local)) and not (BLOCKED.search(claim) or NO_DATA.search(claim))),'no_access')
    push(bool((OPEN.search(local) or UNKNOWN.search(local)) and not (OPEN.search(claim) or UNKNOWN.search(claim))),'unresolved')
    push(bool(v.get('second_tag')=='U'),'second_unknown')
    push(bool(v.get('second_tag')=='F'),'second_no')
    push(bool(v.get('second_tag') and v.get('second_tag')!='T'),'second_disagrees')
    if v.get('second_tag')=='T':bucket(v['second_gap'],'local_margin',[30,60])
    for key in ('scopeMist','sharedOnly','missingSlot','shared','refer','localUnknown','noDirect','noSpan','weakSlot','implicit','localNeg','simple'):
        push(ft[key],key)
    push(ft['diff']>.30,'strong_neighbor')
    push(ft['foreignSpan']>.60,'neighbor_phrase')
    push(ft['foreignCov']>.85,'neighbor_match')
    push(ft['foreignCov']>ft['localCov'],'neighbor_closer')
    push(ft['spanCov']==1,'local_phrase')
    bucket(ft['spanCov'],'span',[30,60]);bucket(ft['localCov'],'coverage',[35,60,80])
    bucket(v['gap'],'margin',[25,50,80])
    if v.get('risk'):
        push(v['risk']['unknown']>=.65,'unknown_risk')
        push(v['risk']['risk']>=.60,'overall_risk')
    return out
def apply_guard(q,v,policy,write_when='T'):
    if write_when!='T' or not q.get('other') or v.get('action')!='WRITE' or v.get('tag')!='T':return v
    bits=signals(q,v)
    for names in policy:
        if names and all(x in bits for x in names):
            return {**v,'action':'ASK','reason':'insufficient_support','guard':names,'pre_guard':'WRITE','question':question(q)}
    return v
@lru_cache(maxsize=1)
def shipped():
    return json.loads(Path(__file__).with_name('write_policy.json').read_text('utf8'))['rules']
class GuardedMemory(Memory):
    """Use with the bundled copy of memory2b. The store preserves all authorization and version checks."""
    def __init__(self,*args,rule_set=None,**kwargs):
        if not hasattr(Memory,'_after_assessment'):raise RuntimeError('请使用复核包内带有审核接口的 memory2b 版本')
        self._veto=tuple(tuple(z) for z in (shipped() if rule_set is None else rule_set))
        if any(not t or not all(isinstance(x,str) for x in t) for t in self._veto):raise ValueError('规则格式错误')
        super().__init__(*args,**kwargs)
    def _after_assessment(self,q,result,write_when):
        return apply_guard(q,result,self._veto,write_when)
