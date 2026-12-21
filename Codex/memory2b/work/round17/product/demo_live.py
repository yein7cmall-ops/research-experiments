"""End-to-end on the user's own checkpoint and an isolated temporary SQLite file."""
from pathlib import Path
from tempfile import TemporaryDirectory
from memory2b import Memory,MiniCPM,Rejected
import json,sys,argparse,time
def run(reader):
    began=time.monotonic()
    with TemporaryDirectory(prefix='memory2b-') as tmp:
        path=Path(tmp)/'demo.sqlite3'
        with Memory(path,reader) as store:
            s='local-demo'
            store.set_permission(s,True)
            story=dict(target='橙色背包',other='灰色背包',claim='橙色背包能放下这台笔记本电脑。',
                       sentences=['我试了试，橙色背包能装下我的平板电脑。','灰色背包放不下这台笔记本电脑。'])
            refused=store.propose(s,'packing.laptop','可以携带',story,request_id='probe-1',auto_commit=True)
            assert refused['action']=='ASK' and store.get(s,'packing.laptop') is None,refused
            approved=store.answer(s,refused['ticket'],'F',auto_commit=True)
            assert approved['action']=='CANCEL' and store.get(s,'packing.laptop') is None
            store.remember(s,'project.name','候鸟')
            store.remember(s,'meeting.room','星河厅')
            store.remember(s,'project.note','这条记录不会被选入本次问答。')
            first=store.chat(s,['project.name'],'项目的名称是什么？只回答名称。',max_new_tokens=32)
            assert first['sources']==['project.name'] and first['text']
            change=store.remember(s,'project.name','月光')
            second=store.chat(s,['project.name'],'项目的名称是什么？只回答名称。',max_new_tokens=32)
            assert second['sources']==['project.name'] and second['text']
            store.withdraw(s,'project.name',change['version'])
            src1=store.remember(s,'notice.west','西馆明确接受预约。')
            src2=store.remember(s,'notice.east','东馆不接受预约。')
            yes=store.from_memory(s,'booking.status','可以预约',sources=['notice.west','notice.east'],target='西馆',other='东馆',
                 claim='西馆接受预约',separate_records=True,auto_commit=True,request_id='probe-2')
            assert yes['action']=='COMMITTED',yes
            store.remember(s,'notice.east','东馆也接受预约。')
            assert store.get(s,'booking.status')['value']=='可以预约'
            store.remember(s,'notice.west','西馆的规定还未公布。')
            assert store.get(s,'booking.status') is None
            same=store.propose(s,'packing.laptop','可以携带',story,request_id='probe-3')
            assert same['action']=='ASK'
            store.set_permission(s,False);store.set_permission(s,True)
            try:store.answer(s,same['ticket'],'T',auto_commit=True)
            except Rejected:pass
            else:raise AssertionError('失效请求被意外接受')
        with Memory(path,reader) as store:
            assert store.get(s,'project.name')['value']=='候鸟'
            assert store.get(s,'meeting.room')['value']=='星河厅'
            assert store.get(s,'booking.status') is None
            third=store.chat(s,['project.name'],'项目的名称是什么？只回答名称。',max_new_tokens=32)
            trace={k:a for k,a in [('before',first),('corrected',second),('after_undo',third)]}
            found=[w in v['text'] for w,v in zip(('候鸟','月光','候鸟'),trace.values())]
            return dict(engine=reader.version,stage='real-local-2b',temporary_database=True,
                blocked=refused['detail'],refused_reply=approved['action'],confirmed=yes['detail'],
                untouched_preserved=True,derived_invalidated=True,expired_reply_rejected=True,restored_after_restart=True,
                response=trace,matches=found,elapsed=round(time.monotonic()-began,2))
def main():
    arg=argparse.ArgumentParser();arg.add_argument('--model-dir');arg.add_argument('--report')
    args=arg.parse_args();result=run(MiniCPM(args.model_dir))
    doc=json.dumps(result,indent=2,ensure_ascii=False);print(doc)
    if args.report:Path(args.report).write_text(doc,encoding='utf8')
    if not all(result['matches']):raise RuntimeError('检查记录正确，但至少一次模型生成未复述已存名称，详见输出。')
if __name__=='__main__':main()
