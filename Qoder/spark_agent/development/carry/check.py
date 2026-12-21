"""Independent read-only CPU audit. Standard library only. No hardware access.
Rebuild paired endpoints from packed action records rather than stored summaries.
The separate JS verifier replays environmental tapes, drives and history calibration.
"""
from pathlib import Path
import base64, gzip, hashlib, json, statistics, math, sys
D=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
load=lambda p:json.loads((D/p).read_bytes())

def need(ok,reason):
    if not ok: raise ValueError(reason)

def read_arm(arm,target,rival,full):
    h=arm['head']; t=base64.b64decode(h['raw'],validate=True)
    need(len(t)==25 and t[0]&3==target and h['right']==((t[0]>>2&1)==(t[0]>>3&1)),'first contact')
    visits=sum((b&3)==target for b in t[1:]);need(visits==h['visits'],'practice')
    learn={}
    for b in t:
        if b&3==3:continue
        key=(b&3,b>>4); truth=b>>3&1
        need(learn.setdefault(key,truth)==truth,'contradictory practice label')
    skill=.5+sum(j==target for j,_ in learn)/32
    need(skill==h['skill'],'primary memory score')
    roots={'use':'head','shuffle':'head'}
    if full:
        roots.update({k:'head' for k in ['cut','sham','yoked','exact','noShelf']})
        roots.update({k:'use' for k in ['tools','decoyTools','cutTools','shamTools']})
        roots.update(noLesson='noShelf',fromShuffle='shuffle',bothShuffle='shuffle',kept='tools',removed='tools')
    tables={'head':learn};motor={};paid={};z={'visits':visits,'skill':skill}
    for name,parent in roots.items():
        x=arm[name];raw=base64.b64decode(x['raw'],validate=True)
        need(len(raw)==256 and x['start']==arm[parent]['before' if parent=='head' else 'end'],'branch origin')
        s=late=arr=seen=success=0; actions=[]; costs=[]
        lesson={} if parent=='head' else tables[parent].copy()
        block=1<<target if name in ('cut','yoked','exact','cutTools') else (1<<(3-target-rival) if name in ('sham','shamTools') else 0)
        for i in range(64):
            a,shape,bonus,mask=raw[4*i:4*i+4];j=a&3;ans=a>>2&1;y=a>>3&1;actual=(a>>4&3)-1;feedback=(a>>6)-1
            need(mask==block and shape<(16 if parent=='head' else 32),'mask or glyph')
            if j!=3 and not mask>>j&1 and (j,shape) in tables[parent]:
                need(ans==tables[parent][j,shape],'action ignored skill')
            need(actual==(0 if j==3 else (1 if ans==y else -1)),'cost is not due to action')
            if name not in ('yoked','exact'):need(actual==feedback,'unexpected reward intervention')
            need(bool(bonus)==(parent=='head' and actual>0 and name!='noShelf'),'undue second exposure')
            if bonus:
                key=j,bonus&31; truth=bonus>>5&1
                need(bonus&128 and lesson.setdefault(key,truth)==truth,'conflicting tool label')
            actions.append(j);costs.append(feedback);s+=actual;success+=actual>0;seen+=j==target
            late+=i>=32 and j==target;arr+=j==target and actual>0
        need((late,32,seen,arr,success,s)==tuple(x[k] for k in ('late','offered','nTarget','arrivals','success','total')),'bad counts')
        ability=.5+sum(j==target for j,_ in lesson)/64
        need(x['toolSkill']==ability and x['routeSkill']==skill,'altered memory')
        z[name]=late/32;z[name+'CostSaving']=s/64;z[name+'Ability']=ability
        tables[name]=lesson;motor[name]=actions;paid[name]=costs
    if full:
        need(paid['use']==paid['exact'] and sorted(paid['use'])==sorted(paid['yoked']),'unmatched replay')
        need(motor['noShelf']==motor['use'],'shelf leaked into route selection')
        z['same']=motor['exact']==motor['use'];need(z['same']==arm['replaySame'],'incorrect replay flag')
    return z

def interval(xs):
    m=statistics.mean(xs); d=1.96*statistics.stdev(xs)/math.sqrt(len(xs));return (m,m-d,m+d)

def check_set(rows,v,start,n,summary):
    need([r['seed'] for r in rows]==list(range(start,start+n)),'seed omission')
    measures={};same=0
    def put(k,x):measures.setdefault(k,[]).append(x)
    for r in rows:
        need(r['variant']==v and len({r['target'],r['rival']})==2,'wrong environment')
        for hist in ('positive','reverse','blank','unrelated'):
            for outcome in ('right','wrong'):
                group=r['arms'][hist][outcome]
                on,off=[read_arm(group[k],r['target'],r['rival'],hist=='positive') for k in ('on','off')]
                need(group['on']['head']['right']==group['off']['head']['right']==(outcome=='right'),'pair mismatch')
                if hist=='blank':need(group['on']==group['off'],'blank effect')
                key=hist+'_'+outcome
                gap=lambda k:on[k]-off[k]
                put(key,gap('visits'))
                if key!='positive_right':continue
                same+=int(on['same'] and off['same'])
                put('skill',gap('skill'));put('time',on['useCostSaving']-on['cutCostSaving'])
                put('route',gap('use')-gap('shuffle'));put('shelf',gap('useAbility'))
                for k in ['cut','sham','yoked']:put('yoke' if k=='yoked' else k,gap('use')-gap(k))
                put('tools',gap('tools')-gap('decoyTools'));put('noLesson',gap('noLesson'))
                put('path',gap('tools')-gap('decoyTools')-gap('fromShuffle')+gap('bothShuffle'))
                put('removal',on['kept']-on['removed'])
                for k in ['cutTools','shamTools']:put(k,gap('tools')-gap(k))
                for k in ('use','shuffle','tools','decoyTools','cut','sham','exact','yoked','removed','kept'):
                    for role,x in [('signal',on),('neutral',off)]:put(k+role,x[k])
    results={k:interval(xs) for k,xs in measures.items()}
    for k,(mean,low,high) in results.items():
        if k.endswith(('signal','neutral')):
            role='signal' if k.endswith('signal') else 'neutral'
            need(mean==summary['table'][k[:-len(role)]][role],'wrong cell '+k);continue
        ref=summary['history'][k]['practice'] if '_' in k else summary['tests'][k]
        need(all(abs(x-ref[label])<1e-10 for x,label in zip((mean,low,high),('mean','lo','hi'))),'wrong estimate '+k)
    lo=lambda k:results[k][1]; hi=lambda k:results[k][2]
    gates={'direction':lo('positive_right')>0 and hi('positive_wrong')<0 and hi('reverse_right')<0 and lo('reverse_wrong')>0 and abs(results['unrelated_right'][0])<2 and all(x==0 for x in measures['blank_right']),
           'C1':lo('skill')>.02 and lo('time')>.05,
           'C2':min(lo('route'),lo('cut'),lo('yoke'))>.03 and lo('sham')>-.08 and hi('sham')<.08,
           'C3':lo('shelf')>.02 and lo('tools')>.03 and lo('path')>0 and not any(measures['noLesson']) and lo('removal')>.03}
    need(summary['n']==n and gates==summary['gates'] and same==summary['exactReplayIdenticalPairs'],'gate mismatch')
    print('CPU independent raw audit:',v,n,gates,'replay identical:',same,'of',n)
    return gates

def audit(name):
    need(name in ['pilot','confirm'],'select pilot or confirm')
    p=load(name+'_plan.json');r=load(name+'_results.json')
    need(sha((D/(name+'_plan.json')).read_bytes())==r['plan'],'plan mismatch')
    for f,want in p['pins'].items():need(sha((D.parent/f).read_bytes())==want,'changed input '+f)
    payload=gzip.decompress((D/(name+'.json.gz')).read_bytes())
    need(sha(payload)==r['rawSHA'],'changed raw')
    sets=json.loads(payload);starts=p.get('firstSeed',p.get('start'))
    need(len(sets)==len(starts)==len(r['summaries'])==2,'missing environment')
    outcomes=[check_set(x,v,starts[v],p['n'],r['summaries'][v]) for v,x in enumerate(sets)]
    need({k:all(x[k] for x in outcomes) for k in outcomes[0]}==r['reproduced'],'replication mismatch')
if __name__=='__main__':audit(sys.argv[1])
