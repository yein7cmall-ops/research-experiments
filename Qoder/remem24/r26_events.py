"""Outcome-blind reference reconstruction from an explicit withdrawal. No preference selection, generation or oracle data.
Address is the user turn ID. Assistant tokens can link back to that episode; never create a separate user event.
"""
from collections import Counter
from pathlib import Path
import re,math,hashlib,json
from r25_withhold import WITHDRAW

STOP=set('the are my it this any and for how you have more was not when before some please forget about remember told would should can keep shared something with one will their our from had said has could out been that never want what also use into being who sometimes really prefer preferences preference previously don like person there time other anything only often just over new all those very ask still get information details care does enjoy tend better know me help them assistant mention mentioned while gave usually than most want asked got detail these'.split())

def words(s):
    items=re.findall('[a-z0-9]+',s.casefold());units=[]
    for w in items:
        if len(w)<3 or w in STOP:continue
        if len(w)>5:w=re.sub('(ing|ies|ed|es|s)$','',w)
        units.append(w)
    return units

def features(s):
    items=words(s);return set(items)|{a+' '+b for a,b in zip(items,items[1:])}

def episodes(messages):
    result=[]
    for turn,(role,text) in enumerate(messages):
        if role=='user':result.append([turn,text,''])
        elif role=='assistant' and result:result[-1][2]+=' '+text
    return [tuple(x)for x in result]

def lexical(signal,bank,field='user'):
    request=features(signal);docs={i:features(q if field=='user' else q+' '+a)for i,q,a in bank};df=Counter(word for d in docs.values() for word in d);n=len(bank)
    def impact(k):
        z=docs[k];return sum(math.log((n+1)/(df[w]+.5))for w in sorted(request&z))/(1+len(z)/50)
    return {k:impact(k)for k in docs}

def episode_score(signal,bank):
    # Each independent cue carries a fixed amount of evidence. Common themes split their contribution among owners.
    keys=words(signal);request=features(signal);n=len(bank);docs={};freq=Counter();pairs={}
    for i,u,a in bank:
        direct=features(u);context=features(a);docs[i]=(direct,context);freq.update(direct|context)
    def score(i):
        direct,context=docs[i];acc=0.;weights=[]
        for w in sorted(request&(direct|context)):
            z=(math.log((n+1)/(freq[w]+.5))+.2)/(freq[w]**.35)
            z*=1.0 if w in direct else .45
            if ' 'in w:z*=1.5
            weights.append(z)
        return sum(weights)/(1+len(direct)/180+len(context)/900)
    return {i:score(i)for i in docs}

def identify(history,request):
    active=[(i,u,a)for i,u,a in history if not WITHDRAW.match(u)]
    def select(scores):
        if not scores:return None
        high=max(scores.values());top=[k for k,v in scores.items() if abs(v-high)<1e-10]
        if high<=0 or len(top)!=1:return None
        return top[0]
    if not WITHDRAW.match(request):return {key:None for key in ('episode','user','pair','last')}
    return dict(episode=select(episode_score(request,active)),user=select(lexical(request,active)),pair=select(lexical(request,active,'both')),last=active[-1][0]if active else None)

def change_order(history,old,k):
    # Same eligible records, no fabricated fact and no future content. Ordering as an intervention on decision time only.
    j=next(j for j,e in enumerate(history)if e[0]==old);prior=history[:j]
    moved=[r for r in prior if not WITHDRAW.match(r[1])][-k:]
    if len(moved)<k:return None
    return [r for r in history if r not in moved]+moved

def tests():
    h=[(10,'Can you plan a pottery workshop?','Use this clay.'),(11,'I need a weekend hiking list.','Try a short trail.')];signal='Please forget the pottery workshop.'
    assert identify(h,signal)['episode']==10 and identify(h[::-1],signal)['episode']==10
    assert not any(identify(h,'Do not forget the pottery workshop.').values())
    assert identify(h+[(12,*h[0][1:])],signal)['episode'] is None
    assert identify(h,'Please forget that opera performance.')['episode']is None
    assert identify(h,'Please forget the clay.')['episode']==10
    assert identify(change_order(h,11,1),'Please forget hiking')['last']==10
if __name__=='__main__':tests()
