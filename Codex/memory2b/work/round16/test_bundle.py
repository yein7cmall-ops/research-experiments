from pathlib import Path
from subprocess import run
import sys,json
here=Path(__file__).resolve().parent/'unpacked'
cmd=[sys.executable,'-X','utf8','-B']
def call(args,data=None):
    return run(cmd+args,check=True,cwd=here,input=data,capture_output=True,encoding='utf8').stdout
print(call(['preview.py','--test']).strip())
print(call(['gate_eval.py']).splitlines()[-1])
data=call(['preview.py'],(here/'examples.jsonl').read_text(encoding='utf8'))
rows=[json.loads(s) for s in data.splitlines()]
assert [v['action'] for v in rows]==['ASK','ASK','CANCEL']
assert rows[1]['follow_up']==dict(action='WRITE',simulated=True)
assert rows[2]['reason']=='outside_scope'
cases=[];expect=[]
for sub in ['','validation','regression','blind']:
    x=here/sub
    outputs=json.loads((x/'reviewed.json').read_text(encoding='utf8'))['decisions']
    for r in json.loads((x/'records.json').read_text(encoding='utf8')):
        q={k:r[k] for k in ('target','other','lang','claim','sentences')}
        q.update(origin='inferred_condition',action=r['answers']['full']['act'])
        cases.append(json.dumps(q,ensure_ascii=False))
        expect.append(outputs[r['id']])
result=call(['preview.py'],'\n'.join(cases)+'\n')
assert [json.loads(s) for s in result.splitlines()]==expect
print('PASS: end-to-end run against all',len(expect),'recorded previews')
