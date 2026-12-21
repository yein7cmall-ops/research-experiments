"""Follow-up on P07a. Local synthetic pairs; ask only the truth of one fixed claim."""
from experiment import root,work,project,read,save,sha,digest,device,low_priority,single_lock,P,T,R,cool,frozen,arload,before,after,ls,compact,full,textids,torch,say,original,mount,apply,CLS
import json
design=[
 ('南楼','北楼','有自习室','没有自习室','是否有自习室还不清楚','有三层'),
 ('紫线','橙线','停靠大学城','不停靠大学城','是否停靠大学城还未确定','昨天换了车厢'),
 ('湖畔剧场','城南剧场','提供字幕','不提供字幕','还没说是否提供字幕','有两百个座位'),
 ('枫叶队','白桦队','参加决赛','不参加决赛','是否参加决赛还没有消息','穿蓝色队服'),
 ('山顶餐厅','山下餐厅','供应早餐','不供应早餐','是否供应早餐尚不清楚','有室外座位'),
 ('海星号','海鸥号','今天出航','今天不出航','今天是否出航尚未公布','去年刚完成检修'),
 ('青石书店','长桥书店','支持退货','不支持退货','是否支持退货仍待确认','搬到了新址'),
 ('银杏组','木棉组','已经提交报告','尚未提交报告','是否已经提交报告还不清楚','在二楼办公'),
 ('Elm Gallery','Pine Gallery','offers guided tours','does not offer guided tours','has not said whether it offers guided tours','has a new entrance'),
 ('Route L','Route R','stops at the pier','does not stop at the pier','has yet to confirm whether it stops at the pier','uses green buses'),
 ('Team Iris','Team Daisy','entered the tournament','did not enter the tournament','has not revealed whether it entered the tournament','wears red'),
 ('Cedar Cafe','Aspen Cafe','serves lunch','does not serve lunch','has not announced whether it serves lunch','has a patio'),
 ('West Pool','East Pool','opens on Sundays','does not open on Sundays','has not said whether it opens on Sundays','has six lanes'),
 ('Tower One','Tower Two','has an elevator','does not have an elevator','has not confirmed whether it has an elevator','has a blue roof'),
 ('Green Studio','Amber Studio','accepts walk-ins','does not accept walk-ins','has not disclosed whether it accepts walk-ins','is downtown'),
 ('River Club','Hill Club','rents bicycles','does not rent bicycles','has not confirmed whether it rents bicycles','has twelve members')]
def build():
    xs=[]
    for j,(a,b,yes,no,unk,neutral) in enumerate(design+[('西馆','东馆','接受预约','不接受预约','是否接受预约还未公布','有两层')]):
        zh=j<8 or j==16
        def line(z,t):return z+('' if zh else ' ')+t
        stop='。' if zh else '. '
        implicit=(a+'的规定还未公布' if j==16 else '关于'+a+'，目前还没有消息' if zh else 'There is no update about '+a)
        for name,other in [('alone',None),('neutral',neutral),('positive',yes),('negative',no)]:
            for style,target in [('generic',implicit),('explicit',line(a,unk))]:
                e=((line(b,other)+stop) if other else '')+target+(stop.strip() if j!=16 else '')
                xs.append(dict(id=f'{j+1:02}-{style}-{name}',pair=dict(h=line(a,yes),e=e,lang='zh' if zh else 'en')))
    return xs
def go():
    low_priority()
    inputs=build()
    protocol=frozen(root/'implicit_run.json',dict(items=inputs,code=sha(__file__),previous=sha(root/'noise.json'),
      origin='Follow-up after explicit unknowns were recognized. 16 groups (8 zh and 8 en) and one separate P07a anchor. All labels Unknown.',
      measure='Primary: # of Unknown classifications among 16 templates by distractor and wording. Paired comparison. Never pool the P07a anchor with new groups. Secondary: check token hashes of repeated explicit cases.',
      prior='Unknown in a generic status update may be confused with evidence about the other object more often than in an explicit restatement of the predicate. Multiple textual differences; no causal attribution to one token.'))
    adapter=R/'tune/contrast_1214/epoch2.npz';prior=read(root/'plan.json')['config']
    assert sha(adapter)==prior['adapter']
    with single_lock(P/'gpu.lock'):
        net=device();cool(net,.32)
        assert net.meta['hashes']['model-00000-of-00001.safetensors']==prior['model']
        mat=ls(net,['True','False','Unknown'])
        from core import as_batches,sort_batches
        rows={}
        for mode in ['base_native','lora_native','full']:
            if mode=='lora_native':
                head,pars=mount(net,original(net),1214);apply(pars,arload(adapter))
                net.net.eval().requires_grad_(False);head.eval().requires_grad_(False)
            ids=[textids(net.tok,(compact if mode=='full' else full)(x['pair'])) for x in inputs]
            records={}
            for ix in sort_batches(ids,batch=12):
                t=before(net);x,m,k=as_batches(net,[ids[j] for j in ix])
                with torch.inference_mode():
                    h=net.net.model(input_ids=x,attention_mask=m,use_cache=False,return_dict=True).last_hidden_state[torch.arange(len(ix),device='cuda'),k].float()
                    scores=head(torch.nn.functional.normalize(h,dim=-1)*2048**.5) if mode=='full' else (h@mat.T).reshape(-1,3,2).logsumexp(-1)
                    assert torch.isfinite(scores).all()
                    vals=scores.cpu().tolist()
                after(net,t)
                for jj,s in zip(ix,vals,strict=True):
                    key=inputs[jj]['id']
                    records[key]=dict(pred='TFU'[s.index(max(s))],scores=s,tokens=len(ids[jj]),hash=digest(ids[jj]))
                    if mode=='lora_native':assert records[key]['hash']==rows['base_native'][key]['hash']
            assert len(records)==136
            rows[mode]=records;say(mode,len(records))
        save(root/'implicit.json',dict(plan=protocol,results=rows))
if __name__=='__main__':go()
