import re
grid={s+'.'+x for s in 'GHJK' for x in 'XYZ'}
def parse(t):
 g=[];x=[]
 def number(m):
  n=m[1];names=g if n in 'GHJK' else x
  if n not in names:names.append(n)
  return '['+('SITE' if names is g else 'ITEM')+str(names.index(n)+1)+']'
 return re.sub(r'\[([GHJKXYZ])\]',number,t),g,x
def apply(t,k):
 s,g,x=parse(t)
 if k in ['ASK','CANCEL','DEFER']:return k,[]
 allowed={'one':(1,1),'group':(1,0),'item':(0,1),'outside':(1,1),'two_groups':(2,1),'two_items':(1,2),'paired':(2,2),'cross':(2,2),'exclude_two':(2,1),'all':(0,0),'group_except':(1,1),'all_but_group':(1,0),'all_but_item':(0,1),'other_pair':(2,2),'first':(2,1),'second':(2,1),'left':(1,2),'right':(1,2)}
 if k not in allowed or (len(g),len(x))!=allowed[k]:return 'INVALID',[]
 if k in ('one','two_groups','two_items','group','item','cross','all'):
  out={a+'.'+b for a in (g or 'GHJK') for b in (x or 'XYZ')}
 elif k in ('paired','other_pair'):out={a+'.'+b for a,b in zip(g,x if k=='paired' else x[::-1])}
 elif k in ('outside','exclude_two','all_but_group'):out={a+'.'+b for a in 'GHJK' if a not in g for b in (x or 'XYZ')}
 elif k in ('group_except','all_but_item'):out={a+'.'+b for a in (g or 'GHJK') for b in 'XYZ' if b not in x}
 elif k in ('first','second'):out={g[int(k=='second')]+'.'+x[0]}
 elif k in ('left','right'):out={g[0]+'.'+x[int(k=='right')]}
 assert out and out<=grid
 return 'WRITE',sorted(out)
