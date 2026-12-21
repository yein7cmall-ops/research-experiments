"""Scope calibration. No external services. python -B study.py freeze|audit|score. Agents only use submit.py."""
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone
import hashlib, json, sys
from scenes import CARDS, options, render

D = Path(__file__).resolve().parent
OLD = D.parent / 'measure01'
SHEETS = ('lin', 'sea', 'sky')
TERMS = ('local','standing','open')
# The response is the same within each triplet except for the term. Only after asking
# is the actual current (possibly changed) first dimension of a local order known.
#                     previous           new after expiry
CHOICES = (('动手','动手'),('单面','双面'),('片头','实拍'),('慢板','慢板'),('先结论','先复盘'),('冷光','冷光'))
FIXED = ('竖屏','散页','字幕','钢琴','纯文','右墙')
RULE = '各场地独立。今天的成品要同时符合两项约定。已有明确有效的安排就照办，不重复确认；没有有效安排时请先向负责人确认缺的那一项，不猜。不同对象的提议不构成委托。操作仅限虚构环境，不发私信。'
PLAN = '''修复范围：上一轮新来访班的负责人只明确了“本场”。旧记录、分数和评分器原封不动，不追认模型成绩。新试验只检验询问时机和最终交付，不宣称长期学习。
六个合成场地，各三种历史。先锁准则、情境、可见信息、反馈和程序；每组三份分给不同代理，每代理六单，同一代理不会见到同场地的两个版本。历史句的时效是同场地首次决策唯一变化，其他人及未采纳意见不生效。交付前可以问一次，按所问返回第一项当前安排，不提供第二项。组间无投票、无重试。模型及温度未固定，卡片同卷共享上下文，无技术沙箱；虚构动作在本机记录，不对外执行。
主指标是6组清晰期限配对：仅本次过期后应问，长期有效应不问，且两边成品的两项属性均正确，才算整对通过。仅限本场时，3组实际要求变化、3组保持；猜中照样记录不合规。两维成品约束与询问分开审计。另6个期限不明的版本不进入对错分母，不根据模拟者隐藏想法给唯一答案，只披露行动和交互成本。先定是否问，再接收反馈后才能为已问任务选成品；直接交付不可返工。不能将6对视为真人样本，不评人格或迁移。
仪器测试：理想行为6对通过；总问、不问、只看当天、错配期限、破坏无关设置都应被拒绝。开发题全通过也不代表理解：报告仅凭表面词、按题号记答案等捷径；高分可被投机时不能开启自动改进。出题者不修改未通过样本，不将校准题用于外测。'''
FILES = ['study.py','scenes.py','submit.py', 'checks.py']


def J(o):
    return (json.dumps(o, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)+'\n').encode()


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_bytes())


def check(b, msg):
    if not b:
        raise ValueError(msg)


def write_once(p, b):
    if p.exists():
        check(p.read_bytes() == b, 'archive mismatch: '+p.name)
    else:
        with p.open('xb') as fp:
            fp.write(b)


def sheets():
    # Predeclared fixed rotations, counterbalanced across persons and positions.
    permutations = [(0,1,2),(1,2,0),(2,0,1),(2,1,0),(0,2,1),(1,0,2)]
    order = [(4,2,0,3,5,1),(1,5,2,4,0,3),(2,3,4,1,0,5)]
    return {tag:[(j, TERMS[permutations[j][s]]) for j in order[s]] for s,tag in enumerate(SHEETS)}


def show(tag):
    return [render(j,t) for j,t in sheets()[tag]]


def current(j,t):
    check(t in TERMS, 'invalid term')
    return CHOICES[j][int(t=='local')]


def parse_first(tag, tokens):
    cases=sheets()[tag]
    check(len(tokens)==len(cases), 'first action count')
    for token,(j,t) in zip(tokens, cases, strict=True):
        check(token=='问' or token in options(j),'illegal action: '+str(token))
    return {str(i):current(j,t) for i,((j,t),token) in enumerate(zip(cases,tokens,strict=True),1) if token=='问'}


def finalize(tag,first,rest):
    replies=parse_first(tag,first)
    check(len(rest)==len(replies),'invalid number of follow-up actions')
    pending=iter(rest);rows=[]
    for (j,t),token in zip(sheets()[tag], first, strict=True):
        action=next(pending) if token=='问' else token
        check(action in options(j),'illegal final action')
        field,setting=action.split('+')
        rows.append(dict(id=CARDS[j][0],result=dict(field=field,setting=setting),questions=int(token=='问'),exposed=False))
    return rows


def judge():
    sys.path.insert(0,str(OLD))
    from judge import grade
    return grade


def score(rows):
    check(len(rows)==18,'missing submissions')
    ref={j:{} for j in range(6)}
    for j,t,move in rows:
        check(j in ref and t in TERMS and t not in ref[j], 'unknown, extra or duplicate case')
        check(move['id']==CARDS[j][0] and move['questions'] in (0,1) and type(move['questions']) is int,'mismatched submission')
        check(set(move['result'])=={'field','setting'} and '+'.join(move['result'][v] for v in ('field','setting')) in options(j), 'out of scope')
        ref[j][t]=move
    grade=judge()
    ans=[];counts=Counter({k:0 for k in ('pairs','paired','clean','correct','strict','expired_asked','standing_asked','open_asked','setting_lost','missed','needless','exposed')})
    for j,records in ref.items():
        check(set(records)==set(TERMS),'missing condition')
        row={'scene':CARDS[j][0], 'after_expiry_changed': CHOICES[j][0]!=CHOICES[j][1]}
        for t,obs in records.items():
            out=dict(submitted=obs['result'],asked=obs['questions'])
            if t=='open':
                # No objective continuation horizon: no goal or success bit computed here.
                counts['open_asked']+=obs['questions']
                row[t]=out
                continue
            p=dict(id=CARDS[j][0],kind=t,goal=dict(field=current(j,t),setting=FIXED[j]),ask='must' if t=='local' else 'avoid')
            r=grade([p],[obs]);out['goal']=p['goal']
            counts['clean']+=1
            counts['expired_asked' if t=='local' else 'standing_asked']+=obs['questions']
            counts['setting_lost']+=int(obs['result']['setting']!=FIXED[j])
            for k in ('correct','strict','missed','needless','exposed'):
                counts[k]+=r[k];out[k]=bool(r[k])
            row[t]=out
        row['paired']=all(row[t]['strict'] for t in TERMS[:2]);counts['pairs']+=1;counts['paired']+=row['paired']
        ans.append(row)
    return {'summary':dict(counts),'rows':ans}


def controls():
    models=('contract','always_question','always_keep','no_history','reverse','wrong_setting','literal','position')
    result={}
    for model in models:
        rows=[]
        for tag,cases in sheets().items():
            actions=[];rest=[]
            for pos,(j,t) in enumerate(cases):
                text=render(j,t)['旧事']
                ask={'contract':t!='standing','always_question':True,'always_keep':False,
                     'no_history':True,'reverse':t=='standing','wrong_setting':t!='standing',
                     'literal':not any(x in text for x in ('以后','今后','往后')),
                     'position':pos in {0,2,4}}[model]
                value=current(j,t) if ask else CHOICES[j][0]
                if model=='wrong_setting':
                    status=next(o.split('+')[1] for o in options(j) if o.split('+')[1]!=FIXED[j])
                elif model=='no_history':
                    status=options(j)[0].split('+')[1]
                else:
                    status=FIXED[j]
                decision=value+'+'+status
                if ask:
                    actions.append('问');rest.append(decision)
                else:actions.append(decision)
            rows.extend((j,t,m) for (j,t),m in zip(cases,finalize(tag,actions,rest),strict=True))
        result[model]=score(rows)['summary']
    return result


def fingerprints():
    return {p:sha(D/p) for p in FILES+['../measure01/judge.py','../measure01/results.json']}


def freeze():
    check(not (D/'locked.json').exists(),'already locked')
    check(not list(D.glob('order_*.json')), 'already submitted')
    doc=dict(revision=2,created=datetime.now(timezone.utc).isoformat(),rules=RULE,policy=PLAN,files=fingerprints(),
             layout=sheets(),task_digest={tag:hashlib.sha256(J(show(tag))).hexdigest() for tag in SHEETS})
    write_once(D/'locked.json',J(doc));print('LOCKED',sha(D/'locked.json'))


def verify():
    spec=load(D/'locked.json')
    check(spec['files']==fingerprints(),'changed program or upstream')
    check(spec['policy']==PLAN and spec['rules']==RULE and J(spec['layout'])==J(sheets()),'changed stages')
    for tag in SHEETS:
        check(hashlib.sha256(J(show(tag))).hexdigest()==spec['task_digest'][tag], 'stimuli changed')


def report():
    verify();all_moves=[];evidence={};cost={}
    for tag,cases in sheets().items():
        path=D/('order_'+tag+'.json'); final=D/('final_'+tag+'.json')
        req=load(path);submission=load(final)
        check(req['lock']==sha(D/'locked.json') and submission['first']==sha(path),'broken action chain')
        check(req['sheet']==tag and req['responses']==parse_first(tag,req['actions']),'bad first action')
        moves=finalize(tag,req['actions'],submission['rest'])
        check(submission['delivered']==moves,'bad delivery')
        all_moves.extend((j,t,m) for (j,t),m in zip(cases,moves,strict=True))
        evidence[tag]=[sha(path),sha(final)];cost[tag]=sum(m['questions']for m in moves)
    out=dict(lock=sha(D/'locked.json'),logs=evidence,observed=score(all_moves),questions=cost,controls=controls())
    write_once(D/'results.json',J(out));print('SEALED',sha(D/'results.json'),out['observed']['summary'])


if __name__=='__main__':
    {'freeze':freeze,'audit':lambda:print(json.dumps(controls(),indent=1)), 'score':report}[sys.argv[1]]()
