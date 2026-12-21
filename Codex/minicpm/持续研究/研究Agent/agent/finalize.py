"""Finalize the optional BEMULA task when the user has the pinned local upstream source."""
from .common import *
from .bemula_rank import DIR,ARMS
from . import bemula_metric,external_audit,bemula_delta
from collections import Counter
def run(judge,metrics):
    if not __debug__:raise RuntimeError('assertions required')
    if not (DIR/'complete.json').is_file():raise RuntimeError('finish generation and freeze predictions before audit')
    complete=read(DIR/'complete.json')
    if complete['metrics']!=sha(DIR/'metrics.json'):raise ValueError('changed metrics')
    external_audit.bemula(judge,metrics)
    bemula_delta.run()
    # Negative control. It must fail the control-variant gate. Retain only aggregate checks.
    refs=rows(DIR.parent/'grading/labels.jsonl.gz')
    checks={}
    for arm in ARMS:
        records=rows(DIR/'receipts'/(arm+'.jsonl.gz'));ids=set();replies={}
        for obj in rows(DIR/'outputs'/(arm+'.jsonl.gz')):
            assert obj['id'] not in replies
            replies[obj['id']]=obj['answer']
        missing=[]
        for t,r in zip(refs,records,strict=True):
            good,leak=bemula_metric.mock(t['item'],'UNKNOWN')
            missing.append(dict(r,ok=good,leaked=leak))
        fallback=bemula_metric.aggregate(missing)
        assert fallback['score']==0 and fallback['strict']==0
        checks[arm]=dict(unknown=sum(s.strip().upper()=='UNKNOWN' for s in replies.values()),no_output=sum(not s.strip() for s in replies.values()),
            n=len(replies),sum_capped=sum(r['capped'] for r in records),count_control=sum(r['side']=='control' for r in records),
            reference_receipt=sha(DIR/'receipts'/(arm+'.jsonl.gz')))
    result=dict(by_arm=checks,constant_unknown=dict(raw_efficacy=fallback['counts']['efficacy']['raw'],
      gated_efficacy=fallback['counts']['efficacy']['correct'],efficacy_n=fallback['counts']['efficacy']['n'],
      score=fallback['score'],strict=fallback['strict'],requests=fallback['requests']))
    external_audit.write_once(DIR/'controls.json',result)
    from .bottleneck import run as analyze
    analyze()
    print('independent check and negative control',result,flush=True)
    return result
if __name__=='__main__':run(Path(sys.argv[1]),Path(sys.argv[2]))
