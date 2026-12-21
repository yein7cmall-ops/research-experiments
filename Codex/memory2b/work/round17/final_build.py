from sample import *
def main():
    lockdata=get(here/'release_lock.json')
    for path,code in lockdata['files'].items():assert sha_file(here/'product/memory2b'/path)==code
    assert sha_file(here/'release_plan.json')==lockdata['protocol']
    rows=[];truth=[];seen=set()
    topics=(here/'final_topics.txt').read_text(encoding='utf8').strip().splitlines();assert len(topics)==24
    for i,line in enumerate(topics):
        x=line.split('|');assert len(x)==11,(i,len(x))
        a,b,hyp,pos,paraphrase,neg,near,near2,c1,c2,linked=x
        zh=i<12;lang='zh' if zh else 'en';dot='。' if zh else '.';space='' if zh else ' '
        claim=a+space+hyp
        for j,(desc,answer) in enumerate(zip([pos,paraphrase,neg,near,near2,None],['T','T','F','U','U',linked],strict=True)):
            if desc is not None:
                target=desc+dot if j==1 else a+space+desc+dot
                other=b+space+(hyp if (i+j)%2 else neg)+dot
                parts=[target,other] if (i*31+j*7)%3==0 else [other,target]
            else:parts=[c1,c2]
            q=dict(target=a,other=b,claim=claim,lang=lang,sentences=parts)
            uid=h('release',q)[:20];assert uid not in seen;seen.add(uid)
            rows.append(dict(q=q,id=uid))
            truth.append(dict(id=uid,group=i+1,lang=lang,truth=answer,kind=['positive','paraphrase','negative','neighbor','neighbor','linked'][j],display=f'R{i+1:02d}-{j+1}'))
    assert len(rows)==144 and len(seen)==144
    lock(here/'release_input.json',sorted(rows,key=lambda a:a['id']));lock(here/'release_truth.json',sorted(truth,key=lambda a:a['id']))
    out=lock(here/'release_manifest.json',dict(source=sha_file(here/'final_topics.txt'),design=sha_file(here/'release_lock.json'),input=sha_file(here/'release_input.json'),truth=sha_file(here/'release_truth.json'),code=sha_file(Path(__file__))))
    print('frozen',len(rows),out)
if __name__=='__main__':main()
