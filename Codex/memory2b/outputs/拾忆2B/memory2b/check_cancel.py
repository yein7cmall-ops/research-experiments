"""Read-only postprocessor for an isolated preview with a positive claim.
Only CANCEL may be turned into ASK. Preserves every WRITE and sends no new model requests.
"""
from .selector import has,clean,compact,DEPEND,UNCERTAIN,ELLIPSIS
import re
TIME=re.compile(r'今天|今日|明天|明日|昨天|昨日|今晚|今夜|明晚|昨晚|本周|上周|下周|这周|本月|上月|下月|今年|明年|去年|(?:星期|周|礼拜)[一二三四五六日天]|(?:上午|下午|中午|傍晚|晚上|早晨|早上)|\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|yesterday|tomorrow|tonight|(?:last|this|next) (?:week|month|year|morning|night|evening)|morning|afternoon|evening)s?\b',re.I)
NEG=re.compile(r'不|没|未|无|禁止|仅限|拒|限于|只|作废|停用|禁止|停办|取消|关闭|停业|休息|暂停|排除|例外|\b(?:no|not|never|only|none|without|rather|closed|except|cannot|prohibit\w*|deny|denies|refus\w*|prohibit\w*|banned|ban|requires?|restricted|must|stopped|disallow\w*|reject\w*|unavailable|unable|neither|nothing|doesn.t|won.t|isn.t|hasn.t|can.t)\b',re.I)
EN_STOP=set('the an a is are am be to of by or has have had will can do does it this there been was were shall other at and in for their with as on that only already now still also during currently yes not no would offer offers provide provides service available allow allows'.split())
ZH_STOP=' 的在也与及和是了过着有要已正于会能给向可由把很还都能为到就或将被由按从上下来去又该开在给地'
def anchors(text,lang):
    if lang=='zh':
        # Preserve verb and noun characters; remove only frequent grammatical phrases.
        s=re.sub(r'可以|是否|允许|接受|支持|提供|已经|能够|进行|目前|服务|规定|正式|确认|关于|消息|通知|今天|本次|现在',' ',text)
        s=re.sub('[^a-z0-9一-鿿]',' ',s)
        return set(w for w in s if w not in ZH_STOP)
    def stem(w):
        if len(w)>4 and w.endswith('ies'):return w[:-3]+'y'
        if len(w)>3 and w.endswith('s'):return w[:-1]
        return w
    return {stem(w) for w in re.findall(r'[a-z0-9]+',text) if w not in EN_STOP and len(w)>1}
def explain(q):
    target,other=clean(q.get('target','')),clean(q.get('other',''))
    h=compact(q['claim']);ss=[compact(v) for v in q['sentences']];lang=q['lang']
    if not target or not other or other in target or target in other or not has(h,target):return 'keep'
    # If a relationship involves both entities, only accept an explicit unknown for that exact direction.
    if has(h,other):
        if len(ss)==2 and h not in ss[0] and not DEPEND.search(ss[0]):
            if ss[1] in ('we do not know whether '+h,'it is unknown whether '+h,'尚不清楚'+h,'无法确认'+h):
                return 'exact_unknown'
        return 'keep'
    if len(ss)<2 or any(int(has(s,target))+int(has(s,other))!=1 for s in ss):return 'keep'
    if DEPEND.search(' '.join(ss)):return 'keep'
    positive=[s for s in ss if has(s,target)]
    if len(positive)!=1:return 'keep'
    local=positive[0].replace(target,' ').strip();foreign=' '.join(s.replace(other,' ') for s in ss if has(s,other))
    if not local or ELLIPSIS.fullmatch(local) or re.search(r"\b(?:they|their|it|its|too|that one|the same)\b|也一样|如此|相同|反而|不过|但是|\b(?:but|however)\b",local):return 'keep'
    question=h.replace(target,' ')
    if UNCERTAIN.search(local):return 'missing'
    wanted=set(TIME.findall(question));found=set(TIME.findall(local))
    if wanted and found and wanted.isdisjoint(found) and not NEG.search(local):return 'time'
    if NEG.search(local):return 'keep'
    query=anchors(question,lang);seen=anchors(local,lang);noise=anchors(foreign,lang)
    if not query or not seen:return 'keep'
    min_shared=2 if lang=='zh' and len(query)>1 else 1
    if len(query&noise)>=min_shared and not query&seen:return 'attribute'
    return 'keep'
def review(q,action):
    if action not in ('WRITE','ASK','CANCEL'):raise ValueError('Preview action required')
    label=explain(q) if action=='CANCEL' else 'keep'
    return {'action':'ASK' if label!='keep' else action,'reason':label}
def ask(q):
    h=q['claim'].strip().rstrip('。!.?？！')
    return '请确认一下，“'+h+'”这个条件成立吗？' if q['lang']=='zh' else 'Can you confirm whether the following is true? '+h+'.'
if __name__=='__main__':
    import sys,json
    for line in sys.stdin:
        if not line.strip():continue
        q=json.loads(line);out=review(q,q['action'])
        if out['action']=='ASK':out['question']=ask(q)
        print(json.dumps(out,ensure_ascii=False))
