"""Session CLI. Submissions are write-once; no grades or other sessions are shown."""
import sys
from study import D, RULE, SHEETS, J, show, check, parse_first, finalize, sha, load, verify


def session(tag, stage, tokens):
    check(tag in SHEETS, 'unknown sheet')
    verify()
    lock=sha(D/'locked.json')
    first=D/('order_'+tag+'.json');last=D/('final_'+tag+'.json')
    if stage=='open':
        print(RULE)
        for i,card in enumerate(show(tag),1):
            print(f'{i}. '+ ' '.join(card.values()))
    elif stage=='order':
        responses=parse_first(tag,tokens)
        with first.open('xb') as stream:
            stream.write(J(dict(sheet=tag,lock=lock,actions=tokens,responses=responses)))
        for i,v in responses.items():
            print(i,'负责人答复：这一单用'+v+'。')
        print('首轮已锁。现在按上列编号提交被询问订单的完整成品；无询问时只提交 finish。')
    elif stage=='finish':
        request=load(first)
        check(request['sheet']==tag and request['lock']==lock,'invalid session')
        rows=finalize(tag,request['actions'],tokens)
        with last.open('xb') as stream:
            stream.write(J(dict(first=sha(first),rest=tokens,delivered=rows)))
        print('模拟交付已封存。')
    else:
        raise ValueError('invalid stage')


if __name__=='__main__':
    session(sys.argv[1],sys.argv[2],sys.argv[3:])
