"""Backward evidence-graph prompt; it collects hypotheses, never decides X/Y.
The output is designed to be loaded into justification.Graph after validation.
"""
from __future__ import annotations
import json
from methods import history

RULES='''你是动态记忆的证据图收集器，不是聊天助手，也不回答当前选项。历史资料按时间排列，但请从当前请求要决定的对象和字段反向追溯：先问最后一句可能改变哪个结论，再寻找它作用的较早事实、限制或理由。不要把“最近出现”当成覆盖。
只记录用户明确表达或明确发生的变化；问题、假设、助手建议、重复描述和无法消歧的关系必须保留为 uncertain，不得擅自选一个。区分对象、字段、选项值、说话人和时间范围。一个事实可以同时有多个支持；一个支持也可以被多个独立阻断。撤回/回滚是对理由或记录的操作，不是删除历史文本。
输出一个 JSON 对象，只有 facts、justifications、uncertain 三个数组；不输出最终状态、不输出 X/Y、不输出 A/B/C。每个数组元素都必须是对象，字段如下：
facts：id、kind（preference|constraint|blocker|observation）、scope、key、value（不知道就省略）、source（历史记忆编号，如 m3）、speaker（user|assistant|unknown）。同一事实可有多个 source，但不要复制节点。
justifications：id、conclusion（fact id）、supports（事实或较早 justification id 数组）、blockers（事实或较早 justification id 数组）、requires（事实或较早 justification id 数组）、source（触发这条关系的历史编号）。每条关系只表达一件事；不确定的引用不要硬连。
uncertain：source、claim、alternatives（每个 alternative 是事实或关系的简短对象），说明缺少什么证据。即使最后看起来很明显，也保留真正的歧义。
所有 id 非空且唯一；引用必须指向更早或已定义节点。'''

def build(question, memories):
    if not isinstance(question,str) or not isinstance(memories,list) or not memories:
        raise ValueError('question and memories')
    history_text='\n'.join(f'm{i+1}: {history(m)}' for i,m in enumerate(memories))
    return RULES+'\n当前请求（只用于确定查询槽，不输出答案）：\n'+question+'\n历史证据：\n'+history_text+'\n只输出 JSON 对象：'

def validate(raw):
    if not isinstance(raw,dict) or set(raw)!={'facts','justifications','uncertain'}:raise ValueError('top-level schema')
    ids=set();known=set()
    for row in raw['facts']:
        if not isinstance(row,dict) or not all(isinstance(row.get(k),str) and row[k].strip() for k in ('id','kind','scope','key','source')):raise ValueError('fact schema')
        if row['id'] in ids:raise ValueError('duplicate id')
        ids.add(row['id']);known.add(row['id'])
    for row in raw['justifications']:
        if not isinstance(row,dict) or not isinstance(row.get('id'),str):raise ValueError('justification schema')
        if row['id'] in ids:raise ValueError('duplicate id')
        ids.add(row['id']);
        for field in ('supports','blockers','requires'):
            if not isinstance(row.get(field,[]),list) or not all(isinstance(x,str) for x in row[field]):raise ValueError('edge schema')
        target=row.get('conclusion');
        if not isinstance(target,str) or target not in known:raise ValueError('unknown conclusion')
        refs=sum((row.get(f,[]) for f in ('supports','blockers','requires')),[])
        if any(x not in known and x not in ids for x in refs):raise ValueError('unknown edge')
        known.add(row['id'])
    for row in raw['uncertain']:
        if not isinstance(row,dict) or not isinstance(row.get('source'),str) or not isinstance(row.get('claim'),str) or not isinstance(row.get('alternatives'),list):raise ValueError('uncertain schema')
    return raw
