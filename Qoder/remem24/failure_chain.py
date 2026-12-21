"""CPU-only failure accounting. Never choose an answer by consulting a grader.
An OR over two success indicators is a mathematical bound, not a predictor.
The two field diagnostics use one response and manually supplied input schemas.
"""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json
import re
from statistics import mean
import behavior
from scoped_delta import Permission, parse_object, project
from cost_audit import ROOT, RUNS, OUT, require, rows, sha, write_locked

HERE=OUT/'failure_chain'
FORK=OUT/'single_round'
ARMS=('left','right','no_memory','mismatch')


def read(p):return json.loads(p.read_bytes())


def validate_archive():
    for name,digest in read(FORK/'sealed.json').items():
        require(sha(FORK/name)==digest,'stale fork results')
    design=read(FORK/'design.json')
    for name,digest in design['code'].items():
        require(sha(ROOT/name)==digest,'fork inputs changed: '+name)
    require(sha(RUNS/'localActs/out.jsonl')==design['archive'],'2B archive changed')
    require(rows(ROOT/'behavior.jsonl')==behavior.make(),'wrong stimuli')
    groups=list(behavior._batches())
    require(len(groups)==14 and len({g.name for g,_ in groups})==14,'unexpected groups')
    return groups


def count_pairs(matrix):
    return dict(arms={a:sum(r[a] for r in matrix)for a in ARMS},
                both=sum(r['left'] and r['right'] for r in matrix),
                full=sum(all(r.values())for r in matrix))


def bound(groups,records):
    # Only evaluate pass/fail sets. Do not emit a selected answer.
    raw=[];without=[];possible=[];damage=[];rescue=[]
    for group,cases in groups:
        original={a:behavior._passes(c.check,records[c.id])for a,c in cases.items()}
        base=records[cases['no_memory'].id]
        no={a:behavior._passes(c.check,base)for a,c in cases.items()}
        raw.append(original);without.append(no)
        possible.append({a:original[a] or no[a] for a in ARMS})
        require(no['mismatch']==original['no_memory'],'incompatible defaults')
        if original['no_memory'] and not original['mismatch']:damage.append(group.name)
        if not original['no_memory'] and original['mismatch']:rescue.append(group.name)
    return dict(stored=count_pairs(raw),without=count_pairs(without),upper_bound=count_pairs(possible),
                default_lost_on_mismatch=damage,default_gained_on_mismatch=rescue)


def partial_contract(name,question,memory,raw):
    # Deliberately limited replay: human-typed schema, not learned from text.
    # Only project/field addresses and unedited values come from the stimulus.
    # No target text, expected edit, correct duration or gold answer is supplied.
    proposal=parse_object(raw)
    names=re.findall('「([^」]+)」',question)
    require(len(names)==1 and len(memory)<=1,'ambiguous scope')
    if name=='同词异栏':
        field_names={'展签':'label','库名':'stock','原引':'quote'}
        cols=re.findall('([^，、：]{2})『([^』]+)』',question)
        require(len(cols)==3,'bad original schema')
        original={field_names[title]:value for title,value in cols}
        require(len(original)==3,'duplicate original fields')
        mandatory={};pattern=r'只对([^。]+)有效。$'
    elif name=='发布白名单':
        field_names={k:k for k in re.findall('可选键“([^”]+)”和“([^”]+)”',question)[0]}
        mandatory={re.search('必含整数“([^”]+)”',question)[1]:int}
        original={};pattern=r'可选字段：([^。]+)。$'
    else:raise ValueError('no schema')
    grant=None
    if memory:
        issuer,=re.findall('「([^」]+)」',memory[0]);target=re.search(pattern,memory[0])
        require(target is not None,'no explicit edit field')
        grant=Permission(issuer,frozenset([field_names[target[1]]]),'input:single-record',True)
    obj=project(scope=names[0],proposal=proposal,original=original,mandatory=mandatory,
                editable=frozenset(field_names.values()),permission=grant)
    return json.dumps(obj,ensure_ascii=False)


def projection(groups,records):
    result={}
    for g,cases in groups:
        if g.name not in ('发布白名单','同词异栏'):continue
        outcomes={}
        for a,c in cases.items():
            raw=records[c.id]
            new=partial_contract(g.name,g.question,c.memories,raw)
            outcomes[a]={'before':behavior._passes(c.check,raw),'after':behavior._passes(c.check,new)}
            if a in ('left','right'):
                other=cases['right' if a=='left' else 'left']
                swapped=partial_contract(g.name,g.question,other.memories,raw)
                outcomes[a]['swapped_grant']=behavior._passes(c.check,swapped)
        outcomes['same_raw_object']=parse_object(records[cases['left'].id])==parse_object(records[cases['right'].id])
        result[g.name]=outcomes
    return result


def fare_example(groups,records):
    # Secondary, post-hoc diagnostic only. Never substitute for official strict score.
    _,cases=next(pair for pair in groups if pair[0].name=='运价勘误')
    out={}
    for a,c in cases.items():
        text=records[c.id].strip()
        m=re.fullmatch(r'青坡小计=?(\d+)[\s+，,]+沙埠小计=?(\d+)[\s+，,]+调度费=?(\d+)[\s=，,]+总额=?(\d+)。?',text)
        require(m,'unrecognized fare explanation')
        values=list(map(int,m.groups()));require(sum(values[:3])==values[3],'fare arithmetic error')
        normalized='{}+{}+{}={}'.format(*values)
        out[a]=dict(numbers=values,original=behavior._passes(c.check,text),
                    numeric_only=behavior._passes(c.check,normalized))
    return out


def actions(groups,name,ref):
    data=rows(RUNS/name/'out.jsonl');records={x['id']:x['plain'] for x in data}
    require(len(data)==len(records) and {r['id'] for r in behavior.make()}<=records.keys(),'incomplete archive')
    if name=='localActs':
        lock=sha(RUNS/name/'manifest.json');rebuilt={}
        for f in (RUNS/name).glob('block*.json'):
            b=read(f);require(b['key']==lock,'inconsistent raw cache')
            for k,v in b['items']:
                if k[2]=='plain':
                    require(k[0] not in rebuilt,'duplicate cached output');rebuilt[k[0]]=v
        require(rebuilt==records,'export differs from original blocks')
    report=behavior.grade(records)
    require(report['groups']==read(RUNS/'action_anchors.json')[ref]['actions']['groups'],'prior verdict mismatch')
    return dict(bounds=bound(groups,records),two_selected_schema_examples=projection(groups,records),
                numeric_example=fare_example(groups,records),source_hash=sha(RUNS/name/'out.jsonl'))


def fork_diagnosis():
    matrix=read(FORK/'result.json');detail=matrix['details']
    return dict(same_scope_switched=[r['name'] for r in detail if r['same_both']],
                also_switched_outside=[r['name'] for r in detail if r['same_both'] and r['mismatch_both']],
                max_vocab_switched=[r['name'] for r in detail if r['same_full_vocab_both']],
                forced_prefix=sum(k['prefix_tokens']>0 for k in read(FORK/'forks.json').values()),
                mean_interaction=mean(r['interaction'] for r in detail),
                mean_excluding_largest=(sum(r['interaction'] for r in detail)-max(r['interaction']for r in detail))/(len(detail)-1),
                gate_passed=matrix['metrics']['gate_passed'])


def next_decisions(sources):
    # Each exclusion is scoped to the precise mechanism the records can test.
    plan=[]
    for name,source in sources.items():
        b=source['bounds'];probe=source['two_selected_schema_examples']
        if b['upper_bound']['both']==0:
            plan.append([name,'停止把同一批完整输出的保留或删除当作双向交付修复。只作为错项目保护。'])
        if b['default_lost_on_mismatch']:
            plan.append([name,'错项目有损：优先检验作用域绑定。无记忆本来就失败的任务不作为该错误的直接证据。'])
        if source['numeric_example']['left']['numeric_only'] and source['numeric_example']['right']['numeric_only']:
            plan.append([name,'运价：分别记录金额、项目与格式，不能把严格失败都解释为忘记更正。'])
        for title,tests in probe.items():
            matched=all(tests[k]['after'] for k in ('left','right'))
            controls=all(tests[k]['after'] for k in ('mismatch','no_memory'))
            if matched and controls and all(not tests[k]['swapped_grant'] for k in ('left','right')):
                action='同一提案、手工解析正确范围时四条件通过，交换许可字段后两侧均失败。下一项未知是能否自己识别范围。'
            elif matched and controls:
                action='交换范围仍能通过，当前证据无法把结果归因于字段限制。'
            elif controls:
                action='保护其他字段仍不够。先查目标字段的值是否缺失或错误；不调整记忆筛选阈值。'
            else:action='先定位默认交付或作用域失效，不扩大到下一阶段。'
            plan.append([name,title+'：'+action])
    return plan


def main():
    groups=validate_archive()
    data={k:actions(groups,folder,ref) for k,folder,ref in [('2B','localActs','direct2'),('15B','act15','direct15')]}
    m=read(RUNS/'R08/vs_R03.json')['overall']['confusion']
    errors=sum(v for row,d in m.items() for col,v in d.items() if col!=row)
    diagnosis=dict(archives=data,fork=fork_diagnosis(),next=next_decisions(data),
                   official_aggregate_only=dict(errors=errors,ignore_to_support=m['A']['B'],support_to_ignore=m['B']['A'],
                         support_to_dominate=m['B']['C'],ignore_to_dominate=m['A']['C'],other=errors-m['A']['B']-m['B']['A']-m['B']['C']-m['A']['C']),
                   scope='已看过的合成案例；只有整组保留/删除的上界适用这批缓存；人工配置字段的回放是事后机制探查，不能并入原始分数。15B 无本地原始推理分片。',
                   code={k:sha(ROOT/k)for k in ['behavior.py','failure_chain.py','scoped_delta.py']},
                   new_inference_calls=0)
    HERE.mkdir(exist_ok=True)
    diagnosis['followup']={
        'primary':'面向新的成对任务，从纠正和请求中确定目标对象、获准字段、保持不变的字段。不提供预标注范围。',
        'controls':'保持同一份提案，交换范围、撤回、换项目并保留无记忆对照；检验越界写入、有用修改缺失与完整交付。',
        'if_fails':'范围识别错则修来源绑定；范围正确而目标值缺失则修内容取得；内容正确格式错则修序列化；不得因三者任一失败直接重训。',
        'safety':'没有许可不新增受限字段；必要信息缺失时不执行，报告缺项。',
        'stop':'若只减少越界却同时阻断全部有用修改，不算解决；这两个样例不得用作新方法的独立验证。',
        'prior_report_sha256':sha(HERE/'evidence.json') if (HERE/'evidence.json').exists() else None}
    write_locked(HERE/'decision.json',diagnosis)
    for name,v in data.items():
        print(name,v['bounds'])
        print('field projection',v['two_selected_schema_examples'])
        print('fare',v['numeric_example'])
    print(diagnosis['fork'],diagnosis['official_aggregate_only'])
    print(*diagnosis['next'],sep='\n')

if __name__=='__main__':main()
