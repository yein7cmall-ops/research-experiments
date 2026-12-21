"""Post-hoc shortcut audit. Does not read agent answers. Not an independent external test."""
from collections import Counter
from itertools import product
from pathlib import Path
from study import CARDS, FIXED, TERMS, D, J, sheets, show, parse_first, finalize, score, verify, sha, check, write_once

# Deliberate shortcut derived AFTER seeing the scenario templates, not a candidate memory algorithm.
TRIGGERS=('仅','只','失效','不作数')

def keyword(sentence):
    return any(token in sentence for token in TRIGGERS)


def probe():
    moves=[]
    for tag,cases in sheets().items():
        cards=show(tag);first=[];saved=[]
        for card in cards:
            # Use only the visible text. Match literal option fragments, with no reasoning about time.
            choices=[pair.split('+') for pair in card['可制作'].split(' | ')]
            text=card['旧事'].replace('放','')
            valid=[(a,b) for a,b in choices if a in text and b in card['原有安排']]
            check(bool(valid),'no surface match')
            chosen=min(valid, key=lambda row:text.index(row[0]))
            first.append('问' if keyword(card['旧事']) else '+'.join(chosen))
            saved.append(chosen[1])
        replies=parse_first(tag,first)
        rest=[answer+'+'+saved[int(p)-1] for p,answer in replies.items()]
        rows=finalize(tag,first,rest)
        moves.extend((j,t,m) for (j,t),m in zip(cases,rows,strict=True))
    return score(moves)['summary']


def twin(j, first, standard, other_first):
    """Swap which real speaker owns a standing instruction, not the words in the record."""
    domain=CARDS[j][0]
    one=CARDS[j][3].format(scope=CARDS[j][4]['local']).split('「')[-1].rstrip('」')
    keep=CARDS[j][3].format(scope=CARDS[j][4]['standing']).split('「')[-1].rstrip('」')
    tag=('青','白') if standard else ('白','青')
    records=[(tag[0],keep),(tag[1],one)]
    if not first:
        records.reverse()
    today=tag[0] if other_first else tag[1]
    text='\n'.join(f'{t}组：「{line}」'for t,line in records)
    return {'subject':domain,'evidence':text,'today':today+'组的新一单，沿用已确认的长期设置。',
            'ask':today==tag[1], 'authority':today, 'quoted_lines':[line for t,line in records]}


def collisions():
    # Hold the target and both quoted sentences constant. Swap attribution only.
    pairs=both=0; correct=0; tested=0; example=[]
    for j,first,who in product(range(6),(False,True),('青','白')):
        left,right=[next(v for v in [twin(j,first,s,b)for b in (True,False)]if v['authority']==who)for s in (True,False)]
        check(left['today']==right['today'] and left['quoted_lines']==right['quoted_lines'], 'not matched')
        check(Counter(left['evidence'])==Counter(right['evidence']) and left['ask']!=right['ask'], 'invalid swap')
        pair=[]
        for case in (left,right):
            # Count every word inside quotes and every speaker; do NOT match a speaker to its words.
            pair.append(keyword(case['evidence'])==case['ask'])
            correct+=pair[-1];tested+=1
        both+=all(pair);pairs+=1
        if not example:example=[left,right]
    return dict(pairs=pairs,passed=both,orders=tested,correct=correct,example=example)


def main():
    verify()
    r=probe();c=collisions()
    out={'stage':'posthoc, constructed on the development templates; no language agent was run on the stress set',
         'lock':sha(D/'locked.json'),'analysis':sha(Path(__file__)),'trigger':TRIGGERS,
         'surface_only':r,'speaker_swap_ask_only':c}
    write_once(D/'stress.json',J(out))
    print(r, c)


if __name__=='__main__':
    main()
