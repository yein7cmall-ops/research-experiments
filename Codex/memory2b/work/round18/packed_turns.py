"""Extract evidence windows for small readers; no original IDs, answer annotations or category inputs."""
import re,math
from recall import clean,tokenize
from passages import pack,prompt
def focus(t,ask,size):
    t=re.sub(r'\s+',' ',t.strip())
    if len(t)<=size:return t
    windows=[t[i:i+size] for i in range(0,len(t),max(1,size//3))]
    return max(windows,key=lambda z:len(ask.intersection(tokenize(z))))
def reduced(q,sessions,dates,picks,scores,limit=3400):
    # scores is a list per session of question cosine for each user message.
    terms=set(tokenize(q));assistant=bool(re.search(r"\b(?:you|your|recommend(?:ed|ations?)?|suggest(?:ions?|ed)?|advice|told me|proposed|suggestions?)\b",q,re.I))
    budget=limit//max(1,len(picks));blocks=[]
    for i in sorted(picks):
        ss=clean(sessions[i]);userpos=[j for j,(r,s) in enumerate(ss) if r=='user' and s.strip()]
        if not userpos:continue
        vals=scores[i];assert len(vals)==len(userpos)
        def weight(z):
            j=userpos[z];m=ss[j][1];ov=len(terms&set(tokenize(m)))/max(1,len(terms))
            pv=0.
            if assistant and j+1<len(ss) and ss[j+1][0]=='assistant':
                pv=len(terms&set(tokenize(ss[j+1][1])))/max(1,len(terms))
            return vals[z]+.22*ov+.10*pv
        order=sorted(range(len(userpos)),key=lambda z:-weight(z));top=userpos[order[0]]
        selected={top:focus(ss[top][1],terms,270 if assistant else 390)}
        head='['+dates[i]+']'
        room=budget-len(selected[top])-len(head)-30
        if assistant and room>60 and top+1<len(ss) and ss[top+1][0]=='assistant':
            selected[top+1]=focus(ss[top+1][1],terms,room)
        else:
            for t in order[1:]:
                j=userpos[t]
                if room<55:break
                selected[j]=focus(ss[j][1],terms,min(room,245))
                room-=len(selected[j])+10
        text=head+'\n'+'\n'.join(ss[p][0]+': '+s for p,s in sorted(selected.items()))
        blocks.append(text[:budget-1])
    return '\n'.join(blocks)
