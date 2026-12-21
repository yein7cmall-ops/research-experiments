from live import here,get,stable,sha,MiniCPM,generate,ask,SYS,product,time,json
from further import revise,transfer,actual_gate
import os
# Frozen before these generations. One generic chat prompt, no model answer to imitate.
CONV='请像正在跟对方聊天一样，用中文直接接他最后那句话。先听明白他在做什么，再决定回应方式。旧记录只是背景，可能不完整，最新消息和明确纠正优先。分清谁说了什么。能接着说的就直接说；只有确实影响理解时再问一个具体问题。不要编造经历、动机或他人的心意。'
def run():
    inputs=get(here/'other.json');rows=get(here/'moments.json');prev=get(here/'further_out.json')
    lock=stable(here/'counter_lock.json',dict(driver=sha(__file__),raw=sha(here/'other.json'),m=sha(here/'moments.json'),
         live=sha(here/'live.py'),more=sha(here/'further.py'),before=sha(here/'further_out.json'),
         description='Exploratory, after noticing an old assumption persisted. Same revise code, empty old guess or alternative speculative old guess, same subsequent turn. Also one common conversational system message in the original 2B. No edited answers or learning from model scores.'))
    alt={'learn':'他愿意搞懂底层原理，可能希望每一步都由自己先研究。',
         'care':'他可能已经完全不再关心价格，也不需要任何购物建议。',
         'project':'用户或许希望从此取消所有考试和测试，把记忆项目停掉。'}
    out=dict(lock=lock,shift={},conversation={},system=CONV)
    cache=here/'counter';cache.mkdir(exist_ok=True);n=MiniCPM().start()
    def call(key,fn):
        file=cache/(key+'.json')
        if not file.exists():
            result=fn();stable(file,dict(name=key,plan=lock,response=result));time.sleep(.18)
        z=get(file);assert z['name']==key and z['plan']==lock
        return z['response']
    for c in inputs['corrections']:
        uid=c['id'];d={}
        for key,prior in [('blank',''),('opp',alt[uid])]:
            temp=call(uid+'_note_'+key,lambda:revise(n,dict(c,prior=prior)))
            msg=call(uid+'_reply_'+key,lambda:transfer(n,c,temp['text']))
            d[key]=dict(prior=prior,note=temp,reply=msg)
        out['shift'][uid]=d
        print(uid,flush=True)
    # Supplying the same user prompt as the two earlier conversational arms.
    for r in rows:
        m=ask(r,True)
        m[0]['content']=CONV
        out['conversation'][r['id']]=call('chat_'+r['id'],lambda:generate(n,m,False,240))
        print(r['id'],flush=True)
    stable(here/'counter_out.json',out)
if __name__=='__main__':run()
