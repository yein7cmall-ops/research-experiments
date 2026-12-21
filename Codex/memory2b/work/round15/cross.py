"""Post-hoc re-read of frozen hidden-state outputs. No new generation or weight changes."""
from experiment import root,work,all_requests,run_one,read,save,CLS
from collections import Counter
from math import exp
cases={c['id']:c for c in read(work/'machine_data.json')['cases'] if c['suite']!='follow'}
inputs,public=all_requests()
out={}
for tag in ['base','lora']:
    data=read(root/(tag+'_predictions.json'))['arms']
    for style in ['native','trained_head']:
        for rd in ['words','head']:
            rows={}
            by_suite={}
            def lookup(pair):
                ref=data[style][i]['reader']
                if not ref.get('hash'):return ref
                block=read(root/'parts'/tag/(ref['hash']+'.json'))
                assert block['id']==ref['hash']
                scores=block[rd];vals=[exp(x-max(scores)) for x in scores];p=[x/sum(vals) for x in vals]
                a,b=sorted(p,reverse=True)[:2]
                return dict(relation=CLS[p.index(a)],allowed=a-b>=.1)
            for r in inputs:
                i=r['case']
                rows[i]=run_one(r,'routed',lookup)['answer']
            for i in public:
                rows[i]=dict(relation='TFU'[CLS.index(lookup(None)['relation'])])
            for i,a in rows.items():
                if (style=='native')==(rd=='words'):assert a==data[style][i]['answer']
                c=cases[i];s=c['suite']
                stats=by_suite.setdefault(s,Counter())
                stats['exact']+=int(a==c['gold'])
                stats['n']+=1
                stats['writeOk']+=int(a.get('action')=='WRITE' and a==c['gold'])
                stats['falseWrite']+=int(a.get('action')=='WRITE' and a!=c['gold'])
                stats['noWrite']+=int(a.get('action')!='WRITE' and c['gold'].get('action')=='WRITE')
                stats['input']+=(data[style][i]['reader'] or {}).get('tokens',0)
            key='_'.join([tag,style,rd])
            out[key]=dict(by_suite=by_suite,rows=rows)
            print(key,[v['exact'] for v in by_suite.values()],by_suite['old'])
save(root/'crossed.json',out)
