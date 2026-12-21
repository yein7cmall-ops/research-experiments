"""A constrained open-query resolver over a public ledger, trained without a test inventory."""
from .common import *
set_local(1)
from .linker import unpack,normalize,ASK,_RULES,Corpus
from .scale_link import fit_frozen,fit,probabilities,order,filt,aliases,covariates,VROOT,load_public
from collections import defaultdict
import re,unicodedata,math
AOUT=VROOT/'ask_transfer'
GLOSS={
 'P54':'plays for|play for|roster|signed|team|team member|club|squad|represent|球队|效力|队员|阵容|俱乐部|加入哪支队',
 'P39':'position|office|post|title|role|holds|职务|职位|任职|担任|头衔',
 'P102':'party|affiliation|affiliated|political|政党|党派|哪一党|党籍',
 'P108':'employer|work|employment|company|employs|payroll|organization|hired|工作|雇主|公司|雇用|就职|任职单位',
 'P127':'owns|owner|owning|subsidiary|ownership|parent company|held by|归属|所有者|持有者|母公司|谁拥有|归谁',
 'P286':'head coach|coached|coaches|coach|trainer|manager|basketball coach|主教练|教练|执教|主帅',
 'P488':'chair|chairman|chairperson|board|president|董事长|理事长|主席|主持董事会',
 'P6':'government|premier|governor|mayor|prime minister|政府|首脑|总理|市长|行政长官',
 'P69':'school|study|education|educational|university|institution|attend|most recent school|入学|学校|就读|上学|求学|院校|毕业'}
def tokens(t):
    return re.findall(r"[^\W_]+",normalize(t),re.UNICODE)
def signature(t):
    # remove all non-letter boundaries, retaining accented and non-Latin names
    return ' '.join(tokens(t))
def relscore(text,subject,rel):
    v=text.replace(subject,' ')
    return sum(1+len(w)*.05 for w in GLOSS[rel].split('|') if (w in v if re.search(r'[\u4e00-\u9fff]',w) else bool(re.search(r'\b'+re.escape(w)+r'\b',v))))
def table(c):
    index=defaultdict(set);sizes=set()
    for rel,name in c.lookup:
        if not name or not rel:continue
        key=signature(name)
        if not key:continue
        index[key].add((rel,name));sizes.add(len(key.split()))
    return index,sorted(sizes,reverse=True)
def route(c,model,text):
    base=unpack(text,True)
    if base[0]:return base[:2]
    if model=='original':return base[:2]
    # Surface normalization works for arbitrary lead-ins, independent of the exact prompt string.
    for rel,t in _RULES.items():
        p,q=t[0].split('{}')
        m=re.search(re.escape(p)+r'(.+?)'+re.escape(q),text,re.I)
        if m:return rel,normalize(m[1])
    if model=='wrapper':return base[:2]
    index,sizes=c.question_lookup
    text=normalize(text);candidates={}
    seq=tokens(re.sub(r'[\u4e00-\u9fff]+',' ',text)) if re.search(r'[\u4e00-\u9fff]',text) else tokens(text)
    for size in sizes:
        if size>len(seq):continue
        for start in range(len(seq)-size+1):
            raw=' '.join(seq[start:start+size])
            if raw not in index:continue
            for rel,entity in sorted(index[raw]):
                score=0.
                if model in ('joint','focus'):
                    score=relscore(text,entity,rel)
                    if model=='focus':
                        at=text.rfind(entity)
                        if at>=0:
                            nearby=text[max(0,at-75):at+len(entity)+75]
                            score+=.35*relscore(nearby,entity,rel)
                            score+=.1*at/max(1,len(text))
                # Score relation evidence before length when possible, with an explicit tie break.
                candidates[rel,entity]=(score,size,len(raw),start)
    if not candidates:return base[:2]
    return max(sorted(candidates),key=lambda k:candidates[k])
def prepare(ss):
    c=Corpus(ss);c.question_lookup=table(c)
    link=defaultdict(list)
    for v in c.docs:link[v.rel,filt(v.name)].append(v.i)
    c.alias_index=link
    return c
def ask(c,q,mode):
    rel,who=route(c,mode,q)
    if rel:return _RULES[rel][0].format(who)
    return q
def predict(c,questions,mode,mdl,conf):
    items=[];observed=[];cache={}
    for ident,query in questions:
        text=ask(c,query,mode)
        if text in cache:
            old=cache[text];items.append(dict(old,id=ident));observed.append(text);continue
        rel,name,_=unpack(text,True)
        bm=c.bm(text,80)
        seq=sorted({i for s in aliases(name) for i in c.alias_index.get((rel,s),[])},reverse=True)
        row=dict(id=ident,cand=seq,bm=bm,features=covariates(c,rel,name,seq,bm))
        cache[text]=row;items.append(row);observed.append(text)
    d={'trees':probabilities(mdl,items) if any(r['cand'] for r in items) else {}}
    return [dict(query_id=r['id'],recovered=t,ranking=c.identifiers(order(c,r,conf,d))) for r,t in zip(items,observed)]
def local_model():
    return fit(*fit_frozen(),'trees'),read(VROOT/'lock.json')['arms']['main']
def regression(t):
    return 'Could you check this for me? '+t
def development_queries(qq):
    out=[]
    for i,q in qq:
        rel,who,_=unpack(q,True)
        # Semantics-preserving variation group, not a fact label. Every method sees only the resulting text.
        clue=GLOSS[rel].split('|')[1]
        out.append((i,'Record lookup — '+who+': '+clue+'?'))
    return out
def choose():
    ss,qq=load_public('scale_anchor_free','val')
    from .linker import fold
    qq=[(i,q) for i,q in qq if fold(q)=='select']
    c=prepare(ss);samples=development_queries(qq)
    trials=[]
    for mode in ('original','wrapper','entity','joint','focus'):
        n=sum(route(c,mode,text)==unpack(orig,True)[:2] for (_,text),(_,orig) in zip(samples,qq,strict=True))
        trials.append(dict(mode=mode,n=n,total=len(qq)))
    chosen=max(trials,key=lambda x:x['n'])
    return dict(choice=chosen['mode'],dev=trials)
if __name__=='__main__':print(choose())

