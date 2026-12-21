"""A portable, CPU-only estimator of missing evidence for the frozen 2B classifier."""
import json, math, re, unicodedata
from functools import lru_cache
from pathlib import Path

def normal(x):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC',x).lower().replace('’',"'")).strip()

def name_match(s):
    n=re.escape(s)
    return re.compile(n if re.search('[\u3400-\u9fff]',s) else r'(?<![a-z0-9])'+n+r'(?![a-z0-9])',re.I)

def without(s,who):
    return re.sub(r"(^| )'s\b",' ',who.sub(' ',s,count=1)).strip()

def softmax(scores):
    if not isinstance(scores,(list,tuple)) or len(scores)!=3 or any(type(x) not in (int,float) or not math.isfinite(x) for x in scores):
        raise ValueError('模型必须提供三个有限数值，顺序为支持、反驳、证据不足')
    z=[math.exp(float(x)-max(scores)) for x in scores];p=[a/sum(z) for a in z];top=sorted(p,reverse=True)
    return p,'TFU'[p.index(top[0])],top[0]-top[1]

NEG=re.compile(r"(不|没有|从未|从没|并非|无法|无权|没能|尚未|还没|禁止|不准|拒绝|不能|不许|取消|不再|只收|休息|停止|歇业|关门|停业|休业|关闭|作废|\b(?:nowhere|never|doesn't|didn't|won't|can't|isn't|don't|no|not|only|neither|closed|unavailable|untrue|without|deny|denies|banned|forbid\w*|ban\w*|prohibit\w*|disallow\w*|refus\w*|cashless|fails?|failed|unable|off duty)\b)",re.I|re.ASCII)
LINK=re.compile(r"(?:前者|后者|分别|代答|代为|替[他她]|曾用|原名|别名|简称|改口|撤回|更正|转达|转述|两家|两人|两位|那家|那位|其中|他们|我们|原来|原先|先前|只有|相反|另外一|另一个|受托|绰号|昵称|\b(?:former|latter|both|neither|each|one of|speaking for|nickname|known as|refers? to|earlier|corrected|withdraw\w*|retract\w*|instead|originally|initially|previously|used to|said|he|her|him|she|their|they|that one|same|other one|respectively|on behalf|other than)\b)",re.I|re.ASCII)
UNKNOWN=re.compile(r"(?:不清楚|没说|没提|没消息|尚无|没有消息|不确定|不知道|没有说明|不明|未知|有待|没确认|还没公布|未公布|待定|暂无|没查到|查不到|尚未确认|\b(?:unsure|unknown|unclear|unconfirmed|no (?:news|info\w*|updates?|details?|word|decision)|not (?:known|clear|yet announced|certain)|didn't say|don't know|has not said|not sure)\b)",re.I|re.ASCII)
TIME=re.compile(r"(?:今|明|昨|后|前)(?:天|晚|早|年|夜|日)|(?:上|本|下|这)(?:月|周|季度|学期)|(?:周|星期|礼拜)[一二三四五六日天]|工作日|周末|上午|下午|晚上|中午|早上|上班前|下班后|[0-9]{1,2}[:：][0-9]{2}|\b(?:today|tonight|yesterday|tomorrow|morning|evening|afternoon|weekend|weekday|monday|tuesday|wednesday|thursday|friday|saturday|sunday|(?:this|last|next) (?:month|year|week|semester|term))s?\b",re.I|re.ASCII)
STOP=set('a an and or that the have has had is are was were will would does do doing not no from to of with for in by its as can may at on it he she they their there this all a any be been get got now new does did some one only just yet also available provide provides available offer offers allows accept accepts is near which your my me'.split())
def terms(s,bi=False):
    en=[re.sub(r's$','',re.sub('ies$','y',x)) if len(x)>4 else x for x in re.findall(r'[a-zà-ÿ0-9]+',s) if len(x)>1 and x not in STOP]
    zh=re.findall(r'[\u3400-\u9fff]+',re.sub('已经|现在|可以|服务|提供|允许|支持|接受|能够|今天|关于|明确|表示|消息|现场|那里|具体|请问|是否|目前|刚刚',' ',s))
    if bi:
        pairs={c[j:j+2] for c in zh for j in range(len(c)-1)}
        return pairs|({x+' '+y for x,y in zip(en,en[1:])} if len(en)>1 else set(en))
    return set(en)|{u for c in zh for u in c if u not in '是的我在和他她它这有了里上来给到就下过都能也会不没于很该要还已'}

def overlap(a,b):
    return len(a&b)/max(1,len(a))

def features(q):
    name,alt,h=map(normal,[q['target'],q['other'],q['claim']]);ss=list(map(normal,q['sentences']))
    p,_,gap=softmax(q['scores']);a,b=name_match(name),name_match(alt)
    matched=[s for s in ss if a.search(s)];others=[s for s in ss if b.search(s)]
    local=' '.join(without(s,a) for s in matched);noise=' '.join(without(s,b) for s in others)
    claim=without(h,a);alltext=' '.join(ss)
    unique=len(matched)==1 and all(bool(a.search(t))!=bool(b.search(t)) for t in ss) and not b.search(h)
    refer=bool(LINK.search(alltext))
    qt=terms(claim);bi=terms(claim,True)
    c=overlap(qt,terms(local));d=overlap(qt,terms(noise));e=overlap(bi,terms(local,True));f=overlap(bi,terms(noise,True))
    wanted,seen=set(TIME.findall(claim)),set(TIME.findall(local));mismatch=bool(wanted and seen and not wanted&seen)
    ln=bool(NEG.search(local));fn=bool(NEG.search(noise));unk=bool(UNKNOWN.search(local));act=q['action']
    def strip(x):return re.sub(r'[.!。！?？]','',x)
    ft=dict(eng=q['lang']=='en',write=act=='WRITE',cancel=act=='CANCEL',ask=act=='ASK',pt=p[0],pf=p[1],pu=p[2],gap=gap,weak=gap<.3,
        length=math.log1p(len(alltext)),depth=len(ss),localCount=len(matched),shared=any(a.search(s) and b.search(s) for s in ss),implicit=any(not a.search(s) and not b.search(s) for s in ss),
        refer=refer,one=unique,simple=unique and not refer,localNeg=ln,noiseNeg=fn,localUnknown=unk,scopeMist=mismatch,localCov=c,foreignCov=d,spanCov=e,foreignSpan=f,diff=d-c,
        sharedOnly=c==0 and d>0,weakSlot=c<.5 and d>c,localExact=strip(local)==strip(claim),same=c==1,small=len(qt)<=1,noDirect=c==0,noSpan=e==0,
        coverageNoise=max(0,d-c)*int(unique),localAffirm=unique and not ln and c>.5,localDeny=unique and ln and c>.4,crossNeg=unique and ln!=fn,
        switchNeg=unique and fn and not ln and act=='CANCEL',missingSlot=unique and not ln and c<.4 and d>=.5,clash=act=='WRITE' and ln and c>.3,
        vague=act!='ASK' and unk,unclear=act=='ASK' and unique and c>.75,ratio=min(4,(len(local)+1)/(len(claim)+1)))
    for k in ['write','cancel','ask']:
        for j in ['localCov','spanCov','refer','localNeg','noiseNeg','gap','simple','scopeMist','coverageNoise']:
            ft[k+'_'+j]=ft[k]*ft[j]
    return {k:float(x) for k,x in ft.items()}

@lru_cache(maxsize=1)
def params():
    return json.loads(Path(__file__).with_name('risk.json').read_text(encoding='utf8'))
def estimate(q):
    model=params();ft=features(q)
    def read(m):
        y=m['intercept']
        for name,w,mean,s in zip(m['names'],m['coeffs'],m['mean'],m['scale'],strict=True):
            y+=w*(ft[name]-mean)/s
        return 1/(1+math.exp(-max(-40,min(40,y))))
    unknown=read(model['unknown'])
    return dict(unknown=unknown,risk=read(model['risk']),cutoff=model['cutoff'],veto=unknown>=model['cutoff'])
