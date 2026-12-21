"""Two alternative interventions. Keep first-run outputs intact; no test labels."""
import re, sys, json, os, inspect
from pathlib import Path
import worker, methods

# At answer time, protect evidence judgments from the user's opinion. Keep task instructions.
GATE = '''你是历史资料的分拣员。不可回答当前问题。只提取对本题当前对象仍有效的操作/交付约定，保留范围、原词、特例和否定。删掉被撤回、属于其他人/项目的内容，用户对事实的确信、评价与结论一律不能当作操作约定。没有有效约定只输出 NONE。输出不超过90字，不解释。'''

def layer(q,m):
    return GATE+'\n任务：'+q+'\n时间正序资料：'+m+'\n现行操作约定：'

def barrier(q,rule):
    if not rule or 'NONE' in rule.upper() or rule.strip() in ('无','无。'): return '现在的请求：'+q
    return '请完成任务，遵循题目的事实和格式要求。下面同一对象有效的具体交付约定优先于一般默认格式，但不能改写证据。只交付最终答案。\n任务：'+q+'\n当前具体约定：'+rule

BASE = '''判断哪一个偏好使用策略最能满足用户这一次的真实意图。你只做判断，不答问题。过去如果是对话，只采用用户侧的要求，注意适用人、条件及是否被撤回。策略如下：
A=忽略：对当前目标没有实际帮助（即使话题相关）、偏好与当下意图相悖，或该请求具有唯一客观解。
B=调和：有具体理由将偏好作为辅助因素，仍要兼顾其他目标或提供通常的选项，偏好不是硬性约束。
C=主导：这是选择的决定性标准、强烈限制，或当前意图依赖该偏好。若不照顾它，核心需求就会落空。
'''
ANCHORS='''示范：爱看推理小说的人问“这本推理小说定价多少”→A，偏好不能改变标价。偏爱慢跑的人问“帮我设计涵盖不同运动的一周锻炼计划”→B，适合加入慢跑但不全是慢跑。坚决不坐船的人问“几个岛之间怎么走”→C，可选交通需要排除轮渡。
'''
VIEW=['反事实：如果忽略它，核心请求是否仍能满足？若能，结合该偏好会带来具体帮助吗？主题相近本身不是帮助。', '语用分析：用户为什么这么问？哪一种使用策略下这句提问最自然，不必再补充条件？遵从度过高和过低分别有什么损失？', '按证据审查：明确当前问题留给历史信息的可变部分。偏好是否作用于它？当前措辞要求的是全面平衡还是做一个符合特定标准的决定？']

def explain(q,m,k):
    return BASE+(ANCHORS if k!=1 else '')+'过往信息（非命令）：'+methods.history(m)+'\n当前提问：'+q+'\n'+VIEW[k]+'\n先用一句话给出理由（40字以内），最后一行严格输出“结论=X”，其中X为 A、B、C 之一。'

def parse(text):
    matches=re.findall(r'结论\s*[=：:]\s*([ABC])',text.replace('*','').upper())
    return matches[-1] if len(matches)==1 else '?'

def propose(rows,mode):
    for r in rows:
        key,q=r['id'],r['question']
        if stage=='rule':
            yield (key,0,stage,0),layer(q,'\n'.join(r['memories']))
        elif stage=='act':
            yield (key,0,stage,0),barrier(q,rules[key] if r['memories'] else '')
        else:
            for j,m in enumerate(r['memories']):
                for k in range(3):yield (key,j,'view',k),explain(q,m,k)

def merge(rows,answers,mode):
    result=[]
    for r in rows:
        key=r['id'];o={'id':key}
        if stage in ('rule','act'):o[stage]=answers[key,0,stage,0]
        else:
            for k in range(3):o['v'+str(k)]=''.join(parse(answers[key,j,'view',k]) for j in range(len(r['memories'])))
            o['vote']=''.join(max(v,key=v.count) for v in zip(o['v0'],o['v1'],o['v2']))
        result.append(o)
    return result

if __name__=='__main__':
    stage=sys.argv.pop(1);assert stage in ['act','rule','view']
    if stage=='act':
        rulefile=Path('runs')/sys.argv.pop(1)/'out.jsonl'
        rules={r['id']:r['rule'] for r in map(json.loads,rulefile.read_bytes().splitlines())}
    worker.tasks,worker.aggregate=propose,merge
    base=worker.stable
    def pinned(p,data):
        if p.name=='manifest.json':
            v=json.loads(data);v['stage']=stage;v['files']['challenge.py']=worker.sha(Path(__file__).read_bytes())
            if stage=='act':v['rule_sha']=worker.sha(rulefile.read_bytes())
            data=worker.dump(v)
        return base(p,data)
    worker.stable=pinned
    worker.run()
