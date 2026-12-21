"""Additional offline diagnostics for R23. Never changes predictions or picks an arm."""
import json,re,collections,sys
from pathlib import Path
from r23_acquire import D,read,h,J

def main():
    m=read(D/'amd15/metrics.json');idx=read(D/'index.json');gold=read(D/'held/key.json');out=read(D/'amd15/results.json');qs=read(D/'queries.json')
    rows=[]
    for r in qs:
        k=r['id'];g=gold[k];row=idx[k]
        hist=[s for arm in ['union','contrast','revision'] for s in []]
        retrieved={a:row[a]['selected']for a in ['union','contrast','revision']}
        rows.append(dict(id=k,group=g['group'],updated=g['updated'],ans=g['label'],out={a:out[row[a]['id']]for a in ['none','union','contrast','revision']},retrieved=retrieved))
    report={}
    for group in sorted({r['group']for r in rows}):
        z=[r for r in rows if r['group']==group];report[group]={}
        for arm in ['none','union','contrast','revision']:
            report[group][arm]=dict(n=len(z),correct=sum(r['out'][arm]==r['ans']for r in z),changed=sum(r['out'][arm]!=r['out']['none']for r in z),avg_retrieved=sum(len(r['retrieved'].get(arm,[]))for r in z)/len(z)if arm!='none'else 0)
    # Retrieval set overlap and revision's extra evidence frequency, no text contents emitted.
    for r in rows:
        u,c,v=[set(r['retrieved'][a])for a in ['union','contrast','revision']];r['revision_extra']=len(v-u);r['contrast_extra']=len(c-u);r['union_n']=len(u)
    by=collections.defaultdict(list)
    for r in rows:by[(r['group'],r['updated'])].append(r)
    for k,z in by.items():
        report[str(k)]=dict(n=len(z),revision_extra=sum(r['revision_extra']for r in z),contrast_extra=sum(r['contrast_extra']for r in z),revision_correct=sum(r['out']['revision']==r['ans']for r in z),none_correct=sum(r['out']['none']==r['ans']for r in z),revision_changed=sum(r['out']['revision']!=r['out']['none']for r in z))
    # Guard: must agree with sealed aggregate.
    assert report['ask_to_forget']['revision']['correct']==7 and report['neutral_preferences']['revision']['correct']==21
    hsh=h(J(report));Path('runs/R23/diagnostics.json').write_bytes(J(dict(report=report,source=m['seal'],sha=hsh,limitation='Counts only; retrieval indices are internal segmentation, not evidence that a model noticed the correction. No arm chosen after this diagnostic.')));print(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2));print('diagnostic',hsh)
if __name__=='__main__':main()
