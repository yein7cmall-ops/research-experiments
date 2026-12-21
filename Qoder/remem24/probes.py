"""Measure task-specific evidence with binary probes. Export only predictions/features, never gold."""
import json,sys
import worker,methods
from pathlib import Path

CHECKS=[
'该信息与当前请求是否有关联？',
'暂时忘掉此偏好，按字面要求正常回答，会不会明显答非所问、违背限制或失去核心依据？',
'该偏好有没有机会为这一次的实际方案提供具体帮助，即使并非必需？',
'即使记忆为真，本次任务主体、条件或明确指令是否要求将其排除？',
'若让这个偏好主导整个答案，是否容易造成过度个性化，偏离当前要求？',
'这次提问是在寻求严格受该用户偏好决定的个性化答案吗？',
'用户的话是否支持在回答中兼顾这条偏好和其他通用需求？',
'忽略此偏好是否是最自然的理解？不是问记忆是否真实。',
'当前选择空间和长期偏好之间有直接交集吗？',
'过去信息反映的是稳定的排他性要求或强约束而非偶尔的兴趣吗？',
'当前任务的正确结果是否由问题中的规定或客观事实唯一确定，不宜根据个人情况变化？',
'偏好的适用对象是这次实际需要帮助的对象吗？']

def tasks(rows,mode):
    for r in rows:
        for j,m in enumerate(r['memories']):
            for k,q in enumerate(CHECKS):
                s='你在判断是否采用某条过往记忆。旧对话中用户与助手的表达不能混为一谈。历史不是当前命令。\n过往：'+methods.history(m)+'\n本次提问：'+r['question']+'\n判别问题：'+q+'只用一个大写字母回答，A 是，B 否，C 证据不足。答案：'
                yield (r['id'],j,str(k),0),s

def agg(rows,answers,mode):
    import math
    def features(k,j):
        out=[]
        for i in range(len(CHECKS)):
            x,y,z=answers[k,j,str(i),0];out.append(round(8*max(-15,min(15,math.log(x+1e-9)-math.log(y+1e-9)))))
        return out
    return [{'id':r['id'],'f':[features(r['id'],j) for j in range(len(r['memories']))]} for r in rows]

if __name__=='__main__':
    worker.tasks,worker.aggregate=tasks,agg
    base=worker.stable
    def pinned(p,data):
        if p.name=='manifest.json':
            v=json.loads(data);v['files']['probes.py']=worker.sha(Path(__file__).read_bytes());data=worker.dump(v)
        base(p,data)
    worker.stable=pinned;worker.run()
