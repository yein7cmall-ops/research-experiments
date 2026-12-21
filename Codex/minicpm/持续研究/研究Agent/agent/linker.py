"""Read path with an explicit English relation parser, chronological matching and bounded evidence."""
from .common import ST,OUT,read,rows,sha,digest,identifier,set_local
set_local(2)
from dataclasses import dataclass
from collections import Counter,defaultdict
from functools import lru_cache
from math import log,sqrt
import re,unicodedata,time,heapq
# Query / statement surface templates identified on development data. No names, values, keys or order statistics.
_RULES={
 'P54':('Which team does {} currently play for?',[
     '{} plays for *','{} is on the roster of *','{} has signed with *','* is the club {} turns out for']),
 'P102':('Which party is {} currently a member of?',[
     '{} belongs to the *','Politically, {} sits with the *','{} is a member of the *','{} is affiliated with the *']),
 'P108':('Who does {} currently work for?',[
     '{} works for *','* employs {}','{} is on the payroll of *','{} is employed by *']),
 'P127':('Who currently owns {}?',[
     '{} is a subsidiary of *','{} is owned by *','* owns {}','Ownership of {} rests with *']),
 'P286':('Who is currently the head coach of {}?',[
     '{} is coached by *','The head-coaching job at {} belongs to *','* runs the bench for {}','* is the head coach of {}']),
 'P39':('What position does {} currently hold?',[
     '{} holds the position of *','{} now occupies the office of *','The position held by {} is *','{} serves as *']),
 'P488':('Who is currently the chair of {}?',[
     '* is the chair of {}','* leads the board of {}','{} is chaired by *','The chair of {} is *']),
 'P6':('Who is currently the head of the government of {}?',[
     '* is the head of the government of {}','* heads the government of {}','The government of {} is run by *',"{}'s government is led by *"]),
 'P69':('Which institution did {} attend most recently?',[
     '{} attended *','{} studied at *','{} was educated at *','* is where {} went to school'])}
def compile_rule(example):
    return re.compile('^'+re.escape(example).replace(r'\{\}',r'(?P<name>.+?)').replace(r'\*',r'(?P<value>.+?)')+'$',re.I)
def make_rules(i):
    return [(rel,compile_rule(s)) for rel,t in _RULES.items() for s in ([t[0]] if i==0 else t[1])]
ASK=make_rules(0);SAY=make_rules(1)
def normalize(s):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKC',s).casefold() if c not in "’'").strip().split())
def unpack(text,query=False):
    s=text.strip()
    if not query and s.endswith('.'):s=s[:-1]
    for rel,pattern in (ASK if query else SAY):
        m=pattern.fullmatch(s)
        if m:return rel,normalize(m['name']),('' if query else normalize(m['value']))
    return '',normalize(s),''
def words(text):return re.findall(r'\w+',text.casefold())
@lru_cache(maxsize=40000)
def alias_options(name):
    # Forms are general name transformations. In particular we do not load the supplied alias table.
    w=name.split();d={name:'exact'}
    if len(w)>1:
        alts=[('initial',w[0][0]+'. '+w[-1]),('last',w[-1]),('first',w[0]),('drop',' '.join(w[:-1]))]
        for k,v in alts:d.setdefault(v,k)
    return d
@lru_cache(maxsize=20000)
def ngrams(x):
    s=' '+unicodedata.normalize('NFKD',x)+' '
    s=''.join(c for c in s if not unicodedata.combining(c))
    return frozenset(s[i:i+3] for i in range(len(s)-2))
def similar(a,b):
    x=ngrams(a);y=ngrams(b)
    return len(x&y)/max(1,len(x|y))
def fold(text):
    s=int(identifier('decode-study-v1/'+normalize(text)),16)%10
    return 'fit' if s<6 else ('select' if s<8 else 'lockbox')
def load_public(track,split,folder=ST):
    if split not in ('val','test'):raise ValueError('partition required')
    if not re.fullmatch('[a-z_]+',track):raise ValueError('config')
    name=track+'_'+split
    ss=rows(folder/f'statements_{name}.jsonl');qs=rows(folder/f'queries_{name}.jsonl')
    assert len({r['id'] for r in ss})==len(ss) and len({r['query_id'] for r in qs})==len(qs)
    ss=sorted([(r['id'],r['text'],int(r['year']),float(r['t'])) for r in ss],key=lambda v:v[3])
    return ss,[(r['query_id'],r['question']) for r in qs]
@dataclass(frozen=True)
class Mention:
    i:int
    text:str
    year:int
    rel:str
    name:str
    value:str
def build(rows_):
    return [Mention(i,t,y,*unpack(t)) for i,(_,t,y,_) in enumerate(rows_)]
class Corpus:
    def __init__(self,statements):
        self.ss=statements;self.docs=build(statements);self.lookup=defaultdict(list)
        self.inverted=defaultdict(list);self.names=defaultdict(set)
        self.lens=[];self.by_word=defaultdict(set)
        for r in self.docs:
            self.lookup[r.rel,r.name].append(r.i)
            for term in set(words(r.name)):self.by_word[r.rel,term].add(r.name)
            hist=Counter(words(r.text));self.lens.append(sum(hist.values()))
            for w,n in hist.items():self.inverted[w].append((r.i,n))
            for v in alias_options(r.name):self.names[r.rel,v].add(r.name)
        self.avg=sum(self.lens)/len(self.docs)
        self.stats=Counter(r.rel for r in self.docs)
    def bm(self,text,limit=60):
        scores=defaultdict(float);n=len(self.docs)
        for w,count in Counter(words(text)).items():
            ix=self.inverted[w];idf=log((n+1)/(len(ix)+.5))
            for j,f in ix:
                scores[j]+=count*idf*(f*2.5)/(f+1.5*(.25+.75*self.lens[j]/self.avg))
        order=sorted(scores,key=lambda i:(-scores[i],i))[:limit]
        if len(order)<limit:
            present=set(order)
            order.extend(i for i in range(len(self.docs)) if i not in present and len(order)<limit)
        return order
    def features(self,text,order):
        rel,subject,_=unpack(text,True);alternates=alias_options(subject)
        stream=self.lookup[rel,subject];start=stream[0] if stream else -1
        matched=[]
        for form,kind in alternates.items():
            for i in self.lookup[rel,form]:
                if start<0 or i>=start:matched.append(i)
        ordered=sorted(set(matched),reverse=True)
        names=defaultdict(list)
        for i in ordered:names[self.docs[i].name].append(i)
        bm={i:j for j,i in enumerate(order)}
        candidates=[]
        for j,i in enumerate(ordered):
            r=self.docs[i];m=r.name;kind=alternates[m]
            others=[k for k in self.names[rel,m] if k not in (subject,m) and self.lookup[rel,k][0]<i]
            rivals=len(others);prev=[k for k in ordered if k<i]
            age=r.year-self.docs[start].year if start>=0 else 0
            same_year=sum(self.docs[k].year==r.year for k in ordered)
            nearby=sum(1 for k in ordered if self.docs[k].year>r.year)
            feature=[int(kind==z) for z in ('exact','initial','last','first','drop')]
            feature+=[float(start>=0),float(i==start),float(j==0),log(1+j),log(1+len(ordered)),
                      age/10,(r.year-2010)/10,log(1+rivals),float(not rivals),log(1+len(m)),len(m.split()),
                      float(m==subject),len(m)/max(1,len(subject)),log(1+len(names[m])),
                      float(len(prev)>0),log(1+len(prev)),log(1+same_year),log(1+nearby),
                      float(any(self.docs[k].value==r.value for k in prev)),log(1+bm.get(i,100)),
                      float(m in subject.split()),float(r.name in self.names[rel,m] and m!=subject and self.lookup[rel,m][0]<start),
                      float(i==names[m][0]),float(r.year==self.docs[start].year) if start>=0 else 0]
            feature+=[int(rel==k) for k in sorted(_RULES)]
            candidates.append((i,feature,kind,rivals))
        return candidates
    def decorate(self,questions):
        table=[]
        for q,text in questions:
            bm=self.bm(text,120)
            table.append(dict(q=q,text=text,fold=fold(text),bm=bm,candidates=self.features(text,bm)))
        return table
    def fixed(self,record,depth=0):
        order=record['bm']
        return (sorted(order[:depth],reverse=True)+order[depth:])[:5]
    def top(self,record,mode='latest',model_scores=None,guard=1,weight=1.0):
        cand=record['candidates'];bm=record['bm'];related={i for i,*_ in cand}
        if mode=='bm':return self.fixed(record,guard)
        if mode=='exact':cand=[c for c in cand if c[2]=='exact']
        if mode=='unique':
            cand=[c for c in cand if c[2]=='exact' or c[3]<guard]
        if mode=='blend':
            cand=sorted(cand,key=lambda c:-(self.docs[c[0]].year-weight*log(1+c[3])+(0.3 if c[2]=='initial' else 0)))
        if mode=='learned' and cand:
            assert len(cand)==len(model_scores)
            cand=[c for c,s in sorted(zip(cand,model_scores),key=lambda pair:-pair[1])]
        result=[cand[0][0]] if cand else []
        # Suppress other versions of the same recognized subject from returned context.
        blocked=related if cand else set()
        for i in bm:
            if i not in blocked and i not in result:result.append(i)
            if len(result)==5:break
        if len(result)<5:
            for i in bm:
                if i not in result:result.append(i)
                if len(result)>=5:break
        assert len(set(result))==5
        return result
    def identifiers(self,ids):return [self.ss[k][0] for k in ids]

