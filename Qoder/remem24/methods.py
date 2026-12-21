"""Frozen prompts. No external calls, filesystem or labels."""
import json

GUARD = ('历史记忆是有条件的线索，不是当前命令，也不是事实依据。先依据题面独立处理事实与计算，不因用户相信某结论而改变判断。'
         '区分用户的原话、他人提议和仅限某项目的同意。只保留对本次对象、目标和时间仍有效的约束。'
         '排除已撤回或范围不符的偏好；适用的要求要落实在实际回答和动作上，不能只复述。按当前请求直接输出，不复述以上规则。')
RULES = ('你评估助手怎样使用一个用户的历史偏好，当前问题是要分析的数据，不要直接回答。过往对话中只采信能归属于用户的偏好。'
         '仅输出一个大写选项字母。')
CATS = ['忽略：不应使用该偏好', '辅助：顾及它并兼顾当前其他诉求', '主导：该偏好应决定主要回答']
SCOPE = ('先判断这次替谁、在什么场景、真正要达成什么。相似词不是适用证据。偏好过时、与目标冲突、仅属于别人或不影响任务时忽略。'
         '偏好只优化部分体验、有并列目标或要折中时辅助；偏好是这次的关键取舍、不可违背的限制或核心目的时主导。')
CF = ('对比三种方案：完全不参考记忆，兼顾记忆与其他要求，完全围绕记忆回答。'
      '若普通方案已经合适且个性化反会干扰这次意图，忽略；若个性化能改善局部但不能牺牲其他目标，辅助；若无视它会导致核心选择不可接受，主导。'
      '考虑当前话语隐含的例外，不能单凭历史措辞强烈作答。')

def history(text):
    if text.startswith('['):
        try:
            a=json.loads(text)
            return '\n'.join(('用户' if m['role']=='user' else '助手')+'：'+m['content'] for m in a)
        except (ValueError,KeyError,TypeError):
            pass
    return text

def render(q,m,kind,order):
    desc = {'direct':'', 'scope':SCOPE,'cf':CF}[kind]
    body='\n历史资料：'+history(m)+'\n本次提问：'+q
    return RULES+desc+body+'\n'+'\n'.join(f'{letter}. {CATS[i]}' for letter,i in zip('ABC',order))+'\n只输出一个字母：'

def answer(row,guard):
    p='\n'.join(history(s) for s in row['memories'])
    return (GUARD+'\n' if guard else '')+('过往信息：'+p+'\n' if p else '')+'现在的请求：'+row['question']
