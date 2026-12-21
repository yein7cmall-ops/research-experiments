"""Choose evidence for one positive, single-entity claim. Standard library only.
Input: JSON lines with claim, target, other, sentences and lang. No changes are executed.
The caller supplies two verified distinct entity names and the original sentence boundaries.
"""
import json,re,sys,unicodedata
def clean(s):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',s).strip().casefold().replace('’',"'"))
def has(s,n):
    if re.search('[一-鿿]',n):return n in s
    return bool(re.search(r'(?<![a-z0-9])'+re.escape(n)+r'(?![a-z0-9])',s))
def compact(s):return clean(s).strip(' .。！!?？;；')
def join(sentences,lang):
    return (' ' if lang=='en' else '').join(s.strip() for s in sentences)
DEPEND=re.compile(r"""代为|代答|代回|转告|转发|代表|代发|代称|代号|代替|替.+(?:答|说|通知)|别名|原名|简称|又称|俗称|更名|也叫|即为|也就是|指的|指代|曾用|前者|后者|双方|二者|两者|两家|这两|那家|这家|该馆|该店|该校|同样|相同|一样|同上|也如此|正相反|相反|不同于|相比|一致|按照|参照|反过来|照旧|也不例外|分别|其中|它|他|她|都有|都不|均已|均不|均可|撤回|作废|更正|纠正|改口|收回|先前|此前|原先|未必|若是|如果|假如|除非|取决于|引述|所说|“|”|「|」|[<>"]|\b(?:he|she|them|his|her|their|these|those|former|latter|both|either|neither|each other|other one|also known|nickname|alias|formerly|referred to|short for|renamed|aka|a\.k\.a|same|likewise|so (?:does|do|is|has|did|will)|instead|too|as well|in contrast|compared|unlike|respectively|opposite|behalf|for both|as a proxy|relays?|forwarded|withdraw\w*|retract\w*|correction|corrected|supersed\w*|disregard|ignore|earlier|previous|if|unless|except|depends on|according to)\b""",re.I)
ELLIPSIS=re.compile(r"""(?:也|还|却|则|倒|就|并|反而|仍然|依然|暂时|肯定)?(?:是|不是|有|没有|没了|行|不行|会|不会|可以|不可以|不收|收|能|不能|照办|也不|也行|也能|也会|也有|也要|也没有|也一样|也提供|不提供|也支持|不支持|一样的|也是如此|也如此|也不是)(?:的|了|呢|吧)?$|\b(?:does|doesn't|does not|did|didn't|is|is not|isn't|will|won't|can|cannot|can't|has|hasn't|has not|do|do not|did not|so|not so|as above|so too|to[o])$""",re.I)
UNCERTAIN=re.compile(r"""(?:还|尚|仍|暂|一直|目前|并)?(?:没(?:有)?|无|未|不)(?:任何|收到|得到|给出|发布|公布|提供|传来|传出|更新|新的|正式|明确|进一步|相关|具体|确切|正面|最新|可靠|公开|作出|给)(?:的|过|了)?(?:任何|新的|正式|明确|进一步|相关|具体|确切|正面|最新|可靠|公开)?(?:消息|答复|说法|通知|回应|回复|公告|结果|信息|资料|进展|情况|结论)|(?:尚未|还未|没有|还没|仍未|暂无|尚无|依然没有|目前没有|还没有)(?:消息|答复|说法|通知|回应|回复|公告|结果|信息|资料|进展|结论|公布|表态|确认|明确|说明|可查|更新|披露|决定|核实|定论)|未定|待定|未知|不详|不清楚|不确定|待确认|待核实|不明朗|没有下文|没动静|没说|无从得知|仍是空白|无法确认|\b(?:no (?:new |official |further |clear |confirmed |reliable |definitive |current |fresh |firm |public |recent |final |specific )*(?:news|reply|update|word|response|answer|information|comment|confirmation|announcement|decision|details|report)|not (?:yet )?(?:known|announced|confirmed|decided|specified|clear|available|reported|responded|replied|said|stated|provided|heard|disclosed|published)|has(?:n't| not) (?:yet )?(?:responded|replied|announced|confirmed|commented|said|issued|provided|shared|reported|sent|posted|given)|unconfirmed|uncertain|unclear|unknown|pending|undecided|unverified|remains silent|yet to (?:hear|confirm|reply|say|respond|announce|decide)|still waiting|nothing (?:yet |new )?(?:from|about|on))\b""",re.I)
CONFLICT=re.compile(r"(?:但是|不过|其实|后来|尽管|;|却已|已经确定|现已|只要|除外|除了|然而|\b(?:but|despite|although|however|except|actually|now confirms|yet confirmed that)\b)",re.I)
def decision(text,entity,claim):
    """A deliberately narrow exact-match shortcut. The optional U rule needs an independent target."""
    s,h=compact(text),compact(claim)
    if s==h:return 'T','exact'
    if not h.startswith(entity):return None,'model'
    rest=h[len(entity):].strip()
    if not rest:return None,'model'
    if re.search('[一-鿿]',entity):
        forms={'不'+rest,'没有'+rest,'并不'+rest,'并未'+rest}
        if rest.startswith('有'):forms.add('没'+rest)
        if rest.startswith('已'):forms.update(('尚未'+rest.lstrip('已经'),'还没'+rest.lstrip('已经')))
        if rest.startswith('可以'):forms.add('不可以'+rest[2:])
        if s.startswith(entity) and s[len(entity):].strip() in forms:return 'F','explicit_negative'
    elif s.startswith(entity):
        forms={re.sub(r'^(is|are|can|will|has|have|was|were)\b',r'\1 not',rest)}
        if rest.startswith('can '):forms.add('cannot '+rest[4:])
        verb,_,tail=rest.partition(' ')
        roots=[verb[:-1]] if verb.endswith('s') else []
        if verb.endswith('ies'):roots.append(verb[:-3]+'y')
        if verb.endswith('es'):roots.append(verb[:-2])
        if verb=='has':roots.append('have')
        forms.update('does not '+r+' '+tail for r in roots)
        if s[len(entity):].strip() in forms and s!=h:return 'F','explicit_negative'
    return None,'model'
def select(q,mode='guard'):
    rows=q['sentences'];lang=q['lang']
    if not isinstance(rows,list) or not rows or not all(isinstance(s,str) and s.strip() for s in rows) or lang not in ('en','zh'):raise ValueError('Invalid sentences or language')
    original=join(rows,lang)
    target,other=clean(q.get('target','')),clean(q.get('other',''))
    def all_text(reason):
        return dict(e=original,indices=list(range(len(rows))),reason=reason,fixed=None)
    if mode=='full':return all_text('full')
    if not target or not other or target in other or other in target:return all_text('names')
    h=clean(q['claim'])
    if not has(h,target) or has(h,other):return all_text('target')
    parts=list(map(compact,rows))
    hits=[i for i,s in enumerate(parts) if has(s,target)]
    if mode=='literal':
        if not hits:return all_text('no_match')
        return dict(e=join([rows[i] for i in hits],lang),indices=hits,reason='literal',fixed=None)
    if mode not in ('guard','fast'):raise ValueError(mode)
    if len(hits)!=1:return all_text('history')
    if any(int(has(s,target))+int(has(s,other))!=1 for s in parts):return all_text('ambiguous')
    if DEPEND.search(clean(original)):return all_text('related')
    i=hits[0]
    for j,s in enumerate(parts):
        who=target if i==j else other
        bare=s.replace(who,'').strip("的 ：:,，'’")
        if not bare or ELLIPSIS.fullmatch(bare):return all_text('ellipsis')
        if re.search(r'\b(?:it|its|they|that site|that branch|that one)\b',bare) and not s.startswith(who):return all_text('pronoun')
        if not s.startswith(who) and not UNCERTAIN.search(s) and not re.match(r'^(?:today|currently|as of|on |this |for |at |regarding |关于|至于|据|今天|目前|截至|现在|本周|经确认|刚刚|最新|从|在|就)',s):return all_text('scope')
    text=rows[i];answer=None;reason='selected'
    if mode=='fast':
        answer,why=decision(text,target,h)
        if answer:reason=why
        elif UNCERTAIN.search(parts[i]) and not CONFLICT.search(parts[i]) and not re.search(r'[,，]\s*(?:但|并且|同时|可|而且|同时|但已|and|still allows|yet it)\b',parts[i]):answer='U';reason='unknown'
    return dict(e=text,indices=[i],reason=reason,fixed=answer)
if __name__=='__main__':
    for line in sys.stdin:
        if line.strip():print(json.dumps(select(json.loads(line),sys.argv[1] if len(sys.argv)>1 else 'guard'),ensure_ascii=False))
