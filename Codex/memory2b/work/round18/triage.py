"""Select a review budget without seeing labels. Returned suggestions never commit a write."""
import hashlib,json,math
from memory2b.risk import softmax
def evidence_key(q):
    # Includes the complete item, not only the display name.
    return hashlib.sha256(json.dumps(q,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def queue(items,budget):
    """Each input has a unique id, a request in q, and original T/F/U scores. No network calls."""
    if type(budget) is not int or not 0<=budget<=len(items):raise ValueError('复核数必须是 0 至题目数之间的整数')
    result=[];seen=set()
    for x in items:
        uid=x['id']
        if not isinstance(uid,str) or not uid or uid in seen:raise ValueError('需要唯一的题号')
        seen.add(uid)
        _,tag,gap=softmax(x['scores'])
        result.append(dict(id=uid,predicted=tag,gap=gap,key=evidence_key(x['q'])))
    return sorted(result,key=lambda r:(r['gap'],r['id']))[:budget]
def combine(items,selected,replies):
    """Preview the split of responsibility. No assistant response can authorize persistent storage."""
    if len({row['id'] for row in selected})!=len(selected):raise ValueError('复核任务重复')
    approved={r['id']:r['key'] for r in selected}
    if len({x['id'] for x in items})!=len(items) or not set(approved)<={x['id'] for x in items}:raise ValueError('题目集合不一致')
    votes={}
    for r in replies:
        uid=r['id']
        if uid in votes or uid not in approved or approved[uid]!=r['key'] or r.get('tag') not in ('T','F','U'):
            raise ValueError('复核编号、版本或判断不一致')
        votes[uid]=r['tag']
    out=[]
    for x in items:
        uid=x['id'];key=evidence_key(x['q'])
        if uid in approved and key!=approved[uid]:raise ValueError('原始证据已更新，必须重新复核')
        _,pred,gap=softmax(x['scores'])
        final=votes.get(uid,'U') if uid in approved else pred
        out.append(dict(id=uid,tag=final,key=key,source=('review' if uid in votes else 'pending') if uid in approved else '2B'))
    return out
