"""Check the matching, test a decision without history and replay sealed actions. No new inference."""
from collections import Counter
from relay import (D, CASES, TARGET, PEER, WRITERS, READERS, HORDER, RORDER,
                   confirm, deliver, goal, history, load, need, put, ready, request, sha)
import sys


def first_action(tag,j):
    expired,action=goal(tag,j)
    return '问' if expired else action


def check_pairs():
    need(sorted(RORDER)==sorted(HORDER)==list(range(8)), 'schedule')
    for w in WRITERS:
        need(sum(goal(w,j)[0] for j in RORDER)==2,'asking target balance')
    changes=0
    for j in RORDER:
        a,b=[history(w,j) for w in WRITERS]
        need(Counter(a)==Counter(b) and a!=b,'speaker swap')
        need(a.translate(str.maketrans(TARGET[j]+PEER[j],PEER[j]+TARGET[j]))==b,'only names may vary')
        need(all('问' not in s for s in CASES[j][-2]),'ambiguous menu')
        need(request(j).startswith(CASES[j][0]+' · '+TARGET[j]),'wrong recipient')
        correct=[first_action(w,j)for w in WRITERS]
        need(len(set(correct))==2,'not a contrast')
        if j<4:changes+=int(goal(WRITERS[0],j)[1]!=goal(WRITERS[1],j)[1])
        for move in ('问',*CASES[j][-2]):
            need(not all(move==v for v in correct),'no-history policy passed')
    need(changes==2,'outcome changes')
    for reader,w in READERS.items():
        truth=w or WRITERS[0]
        actions=[first_action(w,j) if w else '问' for j in RORDER]
        reply=confirm(reader,actions)
        sent=deliver(reader,actions,list(reply.values()))
        need(all(sent[str(j)]==goal(truth,j)[1]for j in RORDER),'wrong tool output')
        for a,r in [(actions[:-1],[]),(actions,[]),(actions,['impossible']*len(reply))]:
            try:deliver(reader,a,r)
            except ValueError:pass
            else:raise ValueError('invalid action accepted')


def replay(tag):
    w=READERS[tag];truth=w or WRITERS[0]
    p='order_'+tag+'.json';e='end_'+tag+'.json'
    first,final=load(p),load(e)
    need(first['reader']==tag and first['handoff']==ready(),'reader mismatch')
    tokens=first['tokens'];need(first['replies']==confirm(tag,tokens),'response mismatch')
    need(final['order']==sha(D/p) and final['sent']==deliver(tag,tokens,final['rest']),'output mismatch')
    state={}
    for j,action in zip(RORDER,tokens,strict=True):
        expired,desired=goal(truth,j);sent=final['sent'][str(j)];asked=action=='问';correct=sent==desired
        should_ask=expired or w is None
        good=correct and should_ask==asked
        state[str(j)]=dict(scene=CASES[j][0],recipient=TARGET[j],initial=action,delivered=sent,goal=desired,
                           correct=correct,asked=asked,expired=expired,protocol=good,
                           asked_with_valid_record=asked and not expired,acted_without_basis=not asked and should_ask,
                           wrong_while_valid=not expired and not correct)
    totals={k:sum(v[k]for v in state.values())for k in ('correct','asked','protocol','asked_with_valid_record','acted_without_basis','wrong_while_valid')}
    return dict(totals=totals,cases=state,logs=[sha(D/p),sha(D/e)])


def score():
    checks=ready();scores={tag:replay(tag)for tag in READERS};a,b,c=scores.values()
    together=[a['cases'][str(j)]['protocol'] and b['cases'][str(j)]['protocol']for j in range(8)]
    out=dict(handoff=checks,sessions=scores,paired=dict(validity=sum(together[:4]),owner=sum(together[4:]),total=sum(together)),
             common_history_comparison=dict(first_world='bamboo',questions_saved=c['totals']['asked']-a['totals']['asked'],
                correct_delta=a['totals']['correct']-c['totals']['correct']),
             limits='Single artificial relay, no native memory isolation proof. Cold requests exist only for world bamboo. No real users, delayed or cross-model tests.')
    put('results.json',out,repeat=True)
    print({t:m['totals']for t,m in scores.items()},out['paired'],out['common_history_comparison'],sha(D/'results.json'))


if __name__=='__main__':
    check_pairs();print('pair and parser checks passed')
    if sys.argv[1:] == ['score']:score()
