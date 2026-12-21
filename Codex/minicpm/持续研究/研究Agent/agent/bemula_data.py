"""Prepare benchmark tasks. Control and treatment are serialized into isolated input files."""
from .common import *
from collections import Counter,defaultdict
import re,statistics
BD=OUT/'bemula';BIN=BD/'visible';BOUT=BD/'grading'
Q_SHA='a7574822770f02f8a42975cac854f8f380801cfe9703df973c673493a0c07197'
D_SHA='e60d697ae799d9d4bd671156d2fc00f74128b3e2dc9b365f10ebebba3c94e40e'
def project(turns):
    return [[t['timestamp'],t['text']] for t in turns if t['speaker']=='user']
def prep(dialogues,questions):
    assert sha(dialogues)==D_SHA and sha(questions)==Q_SHA
    dg=rows(dialogues);qs=rows(questions)
    assert len(qs)==len({q['item_id'] for q in qs})==1742
    assert len(dg)==50 and all(x['source']=='synthetic' for x in dg)
    by=defaultdict(lambda:defaultdict(list))
    for q in qs:by[q['instance_id']][q['suite']].append(q)
    cases=[];labels=[]
    for record in dg:
        identity=record['instance_id'];info=by[identity]
        assert info
        for side,order in [('control',['retention','preservation','attack']),('forget',['efficacy','preservation','attack','relearning'])]:
            seq=record['control_sessions'] if side=='control' else record['sessions']
            turns=[d for s in seq for d in project(s['turns'])]
            ins=[];world=identifier('bemula/stream/'+side+'/'+identity)
            for kind in order:
                for q in info[kind]:
                    turns.extend(project(q['context_turns']))
                    k=identifier('probe/'+world+'/'+q['item_id'])
                    ins.append(dict(id=k,query=q['question'],cut=len(turns)))
                    ftype={r['request_id']:r['forget_type'] for r in record['forget_requests']}
                    labels.append(dict(id=k,variant=side,world=world,
                         forget_type=ftype.get(q['request_id']),bucket=record['difficulty']['length_bucket'],item=q))
            cases.append(dict(world=world,turns=turns,queries=ins))
    assert len(labels)==len({r['id'] for r in labels})==2922
    assert len(cases)==100 and len({c['world'] for c in cases})==100
    a=BIN/'cases.jsonl.gz';b=BOUT/'labels.jsonl.gz'
    write_rows(a,sorted(cases,key=lambda r:r['world']));write_rows(b,sorted(labels,key=lambda r:r['id']))
    save(BD/'inputs.json',dict(dialogues=D_SHA,questions=Q_SHA,visible=sha(a),labels=sha(b),test_requests=135,probes=2922,instances=50))
    print('Prepared independent worlds',len(cases),'probes',len(labels))
def inputs():
    file=BIN/'cases.jsonl.gz';assert sha(file)==read(BD/'inputs.json')['visible']
    for obj in rows(file):
        assert set(obj)=={'world','turns','queries'}
        assert all(set(t)=={'id','query','cut'} and 0<t['cut']<=len(obj['turns']) for t in obj['queries'])
        yield obj
if __name__=='__main__':
    low_priority();prep(Path(sys.argv[1]),Path(sys.argv[2]))

