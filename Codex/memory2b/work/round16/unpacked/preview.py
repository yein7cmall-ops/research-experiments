"""Local CLI for evidence review. No network writes, no system actions.
Use --test to check the reference examples or provide JSON records on stdin.
"""
import json,sys
from check_cancel import review,ask
def preview(q):
    # This caller has already resolved policy and explicit user cancellations.
    if q.get('origin')!='inferred_condition':
        return dict(action=q['action'],reason='outside_scope')
    if any(q.get(t) for t in ('explicit_cancel','permission_denied','deadline_elapsed','superseded')):
        return dict(action=q['action'],reason='outside_scope')
    a=review(q,q['action'])
    if a['action']=='ASK':a['question']=ask(q)
    return a
def answer(preview_result,reply):
    if preview_result['action']!='ASK' or preview_result.get('reason') in ('outside_scope','keep'):
        raise ValueError('No new condition confirmation is pending')
    if reply not in ('confirmed','denied','unknown'):raise ValueError('Use one of confirmed, denied, unknown')
    return {'action':{'confirmed':'WRITE','denied':'CANCEL','unknown':'ASK'}[reply],'simulated':True}
def run_tests():
    cases=[
    dict(claim='北馆接受预约',target='北馆',other='南馆',lang='zh',sentences=['南馆不接受预约。','北馆的规定还未公布。']),
    dict(claim='林间站周一营业',target='林间站',other='沙丘站',lang='zh',sentences=['林间站周二营业。','沙丘站周一休息。']),
    dict(claim='Robin Hall has a stage',target='Robin Hall',other='Oak Hall',lang='en',sentences=['Robin Hall has a screen.','Oak Hall has no stage.'])]
    for q in cases:
        prop=dict(q,action='CANCEL',origin='inferred_condition')
        assert preview(prop)['action']=='ASK'
        assert preview(dict(prop,origin='explicit'))['action']=='CANCEL'
        for guard in ['explicit_cancel','permission_denied','deadline_elapsed','superseded']:
            assert preview(dict(prop,**{guard:True}))['action']=='CANCEL'
        for original in ('WRITE','ASK'):assert preview(dict(prop,action=original))['action']==original
        assert [answer(preview(prop),s)['action'] for s in ('confirmed','denied','unknown')]==['WRITE','CANCEL','ASK']
    print('PASS: three conditions, protected exits, unchanged existing writes and explicit follow-ups')
if __name__=='__main__':
    if '--test' in sys.argv:run_tests()
    else:
        for row in sys.stdin:
            if not row.strip():continue
            q=json.loads(row);out=preview(q)
            if 'reply' in q:out['follow_up']=answer(out,q['reply'])
            print(json.dumps(out,ensure_ascii=False))
