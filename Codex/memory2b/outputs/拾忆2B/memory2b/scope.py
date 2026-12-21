"""Resolve a verified two-name directory and isolate factual records when caller declares them independent."""
from .gate import normalize,InvalidRequest
from .risk import name_match,normal,LINK,UNKNOWN
from .selector import DEPEND,ELLIPSIS
import re

def independent(q):
    """Keep the full text on any unbound sentence, repeated subject, pronoun or linked relationship.
    Only use when each incoming sentence is already a separate factual record.
    """
    x=normalize(q);ss=x['sentences'];target=x['target'];other=x['other']
    if not other or len(ss)!=2:return x,'all'
    t=name_match(normal(target));o=name_match(normal(other))
    if not t.search(normal(x['claim'])) or o.search(normal(x['claim'])):return x,'mixed'
    if normal(target) in normal(other) or normal(other) in normal(target):return x,'names'
    ownership=[]
    for sentence in ss:
        s=normal(sentence).strip(' 。！!?.;；')
        if len(t.findall(s))+len(o.findall(s))!=1:return x,'unresolved'
        if t.match(s):owner=t;ownership.append(0)
        elif o.match(s):owner=o;ownership.append(1)
        else:return x,'not_subject'
        rest=owner.sub('',s,count=1).strip(" ：:,，'’")
        if not rest or LINK.search(rest) or DEPEND.search(rest) or ELLIPSIS.fullmatch(rest) or re.search(r'\b(?:its|it|him|her|both|everywhere|also|too|this site)\b|也一样|按其|照办|另一个|他家|该处|双方|这两|也如此|同上|同样|均是|亦然',rest,re.I):
            return x,'related'
    if sorted(ownership)!=[0,1]:return x,'repeated'
    return {**x,'sentences':[ss[ownership.index(0)].rstrip('；;').strip()]},'independent'

def target_check(q):
    """A second view never authorizes a write. It can only flag a disagreement with the full view."""
    x=normalize(q);isolated,why=independent(x)
    if why=='independent':return isolated,why
    if why not in ('not_subject','related') or len(x['sentences'])!=2:return x,why
    a,b=name_match(normal(x['target'])),name_match(normal(x['other']))
    found=None;labels=[]
    for text in x['sentences']:
        s=normal(text).strip(' 。！!?.;；')
        if len(a.findall(s))+len(b.findall(s))!=1:return x,'shared'
        who=a if a.search(s) else b
        if DEPEND.search(s) or LINK.search(s):return x,'related'
        if re.search(r'前者|后者|对方|也一样|它|\b(?:them|they|same|former|latter|it|its)\b',s,re.I):return x,'related'
        if ELLIPSIS.fullmatch(who.sub('',s).strip(' ,，:：')):return x,'ellipsis'
        labels.append(who==a)
        if who==a:found=text.strip().rstrip('；;')
    if not found or sum(labels)!=1:return x,'unresolved'
    return {**x,'sentences':[found]},'independent'
