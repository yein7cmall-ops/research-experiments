from extract import ROOT,sha,get,stable
import hashlib
def main():
    for name,d in get(ROOT/'v2_lock.json').items():assert sha(ROOT/name)==d
    raw=(ROOT/'v2_topics.txt').read_text('utf8').strip().splitlines()
    assert len(raw)==30
    inputs=[];gold={}
    for j,line in enumerate(raw):
        a,b,p,syn,neg=line.split('|');zh=j<15
        def fact(name,pred):return name+pred+'。' if zh else name+' '+pred+'.'
        def report(x,y,pred):
            modes=['{x}来信说，{y}','{x}刚刚发来消息说，{y}','{x}在群里留言：“{y}”','{x}转告我们，{y}','{x}回信称，{y}','{x}向我通报，{y}','{x}亲口证实，{y}','{x}的原话是这样的：“{y}”','消息来自{x}，内容为“{y}”','刚收到{x}的一段语音，说的是{y}','{x}刚才补充说，{y}','{x}向大家说明，{y}','{x}向我透露，{y}','{x}今天发来消息，{y}','我在电话里听{x}提到，{y}'] if zh else [
            '{x} just confirmed that {y}','{x} noted that {y}','In an email, {x} wrote that {y}','{x} informed me that {y}','{x} explained that {y}','{x} texted us that {y}','{x} called to let us know that {y}','The minutes quote {x} as saying that {y}','A letter from {x} states that {y}','{x} put the news this way: {y}','{x} privately reported that {y}','{x} shared the news that {y}','{x} later stated that {y}','{x} sent a note saying {y}','I learned through {x} that {y}']
            return modes[j%15].format(x=x,y=fact(y,pred))
        if zh:
            selfmsg=[a+'告诉'+b+'，我'+p+'。',a+'向'+b+'透露，自己'+p+'。',a+'给'+b+'发了一条消息：“我'+p+'。”',a+'通知'+b+'，自己'+p+'。',a+'对'+b+'说：“我'+p+'。”'][j%5]
        else:
            me='I '+p.replace('has ','have ',1)+'.'
            selfmsg=[a+' informed '+b+': “'+me+'”',a+' texted '+b+', “'+me+'”',a+' emailed '+b+' to say, “'+me+'”',a+' notified '+b+' in writing: “'+me+'”',a+' told '+b+', “'+me+'”'][j%5]
        examples=[('other_exact','ASK',[report(a,b,p)]),('other_paraphrase','ASK',[report(a,b,syn)]),
                  ('speaker_self','WRITE',[selfmsg]),('target_reported','WRITE',[report(b,a,p)]),('target_denied','CANCEL',[fact(a,neg)]),
                  ('both','WRITE',[fact(a,p),report(a,b,p)])]
        for i,(kind,y,ss) in enumerate(examples,1):
            if j%2:ss.reverse()
            uid='V%02d-%d'%(j+1,i)
            q=dict(lang='zh' if zh else 'en',target=a,other=b,claim=fact(a,p)[:-1],sentences=ss)
            inputs.append(dict(id=uid,q=q));gold[uid]=dict(kind=kind,gold=y,group=uid.split('-')[0])
    inputs.sort(key=lambda x:hashlib.sha256(('V2/'+x['id']).encode()).digest())
    assert len(gold)==len(inputs)==180
    stable(ROOT/'v2_manifest.json',dict(source=sha(ROOT/'v2_topics.txt'),code=sha(__file__),program=sha(ROOT/'v2_lock.json'),
          input=stable(ROOT/'v2_input.json',inputs),gold=stable(ROOT/'v2_gold.json',gold)))
if __name__=='__main__':main()
