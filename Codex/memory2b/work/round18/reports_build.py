from extract import ROOT,sha,stable,get
import hashlib
def main():
    for k,d in get(ROOT/'special_lock.json').items():assert sha(ROOT/k)==d
    topics=(ROOT/'reports_topics.txt').read_text('utf8').strip().splitlines();assert len(topics)==24
    data=[];gold={}
    for j,line in enumerate(topics):
        a,b,v,no,step=line.split('|');zh=j<12
        def f(person,body):return person+body+'。' if zh else person+' '+body+'.'
        p=f(a,v);q=f(b,v);pre=f(a,step);fr=f(b,no)
        if zh:
            ways=['{a}跟我说，{q}','据{a}的消息，{q}','{a}刚刚来电说，{q}','{a}在群里写道：“{q}”','我从{a}那里得知，{q}','{a}的语音里提了一句，{q}']
            second=['{a}向大家宣布，{q}','{a}回复我说，{q}','{a}私下透露，{q}','听{a}说，{q}','{a}把这句话贴在门上：{q}','今天的简报出自{a}之手，原文为“{q}”']
            def say(x,y,mode=0):
                return (ways if not mode else second)[j%6].format(a=x,q=y)
            own=[f'{a}告诉{b}，自己{v}。',f'{a}向{b}说起自己{v}的事。',f'{a}对{b}说：“我{v}。”',f'{a}跟{b}确认，自己{v}。'][j%4]
            both=[f'{a}和{b}两人都{v}。',f'{b}{v}，{a}也{v}。'][j%2]
            unknown=[f'{a}和{b}中有一个人{v}，没有写明是哪位。',f'{b}跟{a}在一起。那个人{v}，但看不出指的是谁。',f'说话的人是{a}。消息里只说{q}',f'{a}替{b}捎了句话。具体情况没有说明。'][j%4]
        else:
            ways=['{a} told me that {q}','According to {a}, {q}','{a} mentioned that {q}','{a} sent word that {q}','I heard from {a} that {q}','The note signed by {a} reads as follows: {q}']
            second=['{a} wrote: “{q}”','In a message from {a}, {q}','{a} said {q}','{a} informed everyone that {q}','{a} was the source of this update: {q}','A voice note from {a} had these words: {q}']
            def say(x,y,mode=0):
                return (ways if not mode else second)[j%6].format(a=x,q=y)
            self_text=v.replace('has ','have ',1)
            own=[f'{a} told {b}, “I {self_text}.”',f'{a} called {b} to say, “I {self_text}.”',f'{a} said to {b}, “I {self_text}.”',f'In a note for {b}, {a} wrote, “I {self_text}.”'][j%4]
            both=[f'Both {a} and {b} {self_text}.',f'{b} {v}, and {a} {v} too.'][j%2]
            unknown=[f'Either {a} or {b} {v}. Nobody knows which one.',f'{a} and {b} were both there. Someone {v}, but no one was named.',f'{a} is our contact person. The note only says that {q}',f'{a} was speaking for {b}. No further details were given.'][j%4]
        variants=[('relay_other','ASK',[say(a,q)]),('relay_self','WRITE',[say(b,p)]),
                  ('self_to_listener','WRITE',[own]),('denial','CANCEL',[f(a,no),say(a,q,1)]),
                  ('precondition','ASK',[pre,say(a,q,1)]),('direct_and_relay','WRITE',[say(a,q,1),p]),
                  ('unsure','ASK',[unknown]),('joint','WRITE',[both])]
        for i,(tag,y,ss) in enumerate(variants,1):
            uid='S%02d-%d'%(j+1,i)
            if j%2:ss.reverse()
            data.append(dict(id=uid,q=dict(lang='zh' if zh else 'en',target=a,other=b,claim=p[:-1],sentences=ss)))
            gold[uid]=dict(kind=tag,group=uid.split('-')[0],gold=y)
    data.sort(key=lambda x:hashlib.sha256(('speaker/'+x['id']).encode()).digest())
    assert len(data)==192
    stable(ROOT/'special_manifest.json',dict(source=sha(ROOT/'reports_topics.txt'),program=sha(ROOT/'special_lock.json'),
           driver=sha(__file__),input=stable(ROOT/'special_input.json',data),gold=stable(ROOT/'special_gold.json',gold)))
if __name__=='__main__':main()
