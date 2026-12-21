"""A 100-item exploratory audit of lexical mismatch. No reference answer is used for ranking or generation."""
from extract import ROOT,sha,get,stable,DATA_HASH
from pathlib import Path
import sys,json,hashlib,random
def main(p):
    assert sha(p)==DATA_HASH
    q=get(ROOT/'qa_raw.json')['rows'];z=get(ROOT/'qa2_raw.json')['rows']
    allq={x['question_id']:x for x in json.loads(p.read_text('utf8'))}
    salt=lambda s:hashlib.sha256(('semantic-audit-v1/'+s).encode()).digest()
    ids=sorted([k for k in q if not k.endswith('_abs')],key=salt)[:100]
    rules=dict(n=100,sample='First 100 by SHA-256 semantic-audit-v1/ and question ID, including all answer types. Original 350 already summarized. Hide order and arm for each pair; both are graded against supplied question and reference by this conversation assistant. Not an independent or official judge. Exact metric remains primary.',
       scoring="Assign 1 if candidate expresses all required facts or a correct equivalent given the question, ignoring phrasing, precision of wording, or case. Ignore nonconflicting explanations, fail false extra claims or omitted required facts. For an unknown or vague response fail unless the reference calls for that. Preference responses must honor the relevant preference. For a range or approximate expression allow close approximations only where the question permits. No partial credit. Use 00,01,10,11. No new generation or model selection on the scores.",
       hash1=sha(ROOT/'qa_raw.json'),hash2=sha(ROOT/'qa2_raw.json'),script=sha(__file__))
    stable(ROOT/'semantic_plan.json',rules)
    blind=[];key={}
    for i,uid in enumerate(ids,1):
        a=q[uid]['base']['text'];b=z[uid]['focused']['text']
        flip=salt('flip/'+uid)[0]%2
        if flip:a,b=b,a
        key[str(i)]=dict(id=uid,flip=flip)
        blind.append([i,allq[uid]['question'],str(allq[uid]['answer']),a,b])
    stable(ROOT/'semantic_key.json',key);stable(ROOT/'semantic_blind.json',blind)
    stable(ROOT/'semantic_lock.json',{k:sha(ROOT/k) for k in ['semantic_key.json','semantic_blind.json','semantic_plan.json']})
if __name__=='__main__':main(Path(sys.argv[1]))
