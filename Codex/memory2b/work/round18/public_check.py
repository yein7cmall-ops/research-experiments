"""Offline recount, no inference. The public logs contain predictions and judge flags; no answer references."""
from extract import ROOT,get,sha,stable,DATA_HASH
import hashlib,json,sys
from pathlib import Path
def recount(directory,source=None):
    data=get(ROOT/'qa2_results.json')['rows'];dev=get(ROOT/'recall_dev_results.json')
    universe={r['id'] for r in data}|{r['id'] for r in dev}
    assert len(universe)==500
    if source is not None:
        assert sha(source)==DATA_HASH and universe=={q['question_id'] for q in get(source)}
    log=[];sigs={};record={}
    for i in (1,2):
        p=directory/f'basira_pass{i}.jsonl';sigs[p.name]=sha(p)
        rows=[json.loads(t) for t in p.read_text('utf8').splitlines() if t.strip()]
        assert len(rows)==500 and {r['question_id'] for r in rows}==universe
        for r in rows:
            uid=r['question_id'];judge=r['autoeval_label'];assert type(judge['label'])==bool and judge['model']=='gpt-4o-2024-08-06'
            d=record.setdefault(uid,dict(hash=hashlib.sha256(r['hypothesis'].encode()).hexdigest(),judgments=[]))
            assert d['hash']==hashlib.sha256(r['hypothesis'].encode()).hexdigest()
            d['judgments'].append(judge['label'])
        log.append(sum(r['autoeval_label']['label'] for r in rows))
    diff=[k for k,v in record.items() if v['judgments'][0]!=v['judgments'][1]]
    out=dict(n=len(universe),scores=log,files=sigs,differ=diff,receipts=record)
    print('Two published passes',log,'different flags',diff)
    stable(ROOT/'external_qa.json',out);return out
if __name__=='__main__':recount(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT,Path(sys.argv[2]) if len(sys.argv)>2 else None)
