from sample import *
from collections import Counter
def main():
    plan=get(here/'holdout_lock.json')
    assert sha_file(here/'holdout_design.json')==plan['protocol']
    for k,v in plan['files'].items():assert sha_file(here/'product/memory2b'/k)==v
    groups=[x.split('|') for x in (here/'families.txt').read_text(encoding='utf8').splitlines() if x.strip()]
    assert len(groups)==24 and all(len(x)==14 for x in groups)
    seen=set();rows=[];key=[]
    for j,g in enumerate(groups):
        for lang,arr in [('zh',g[:7]),('en',g[7:])]:
            t,b,claim,yes,no,near,unknown=arr
            zh=lang=='zh';sep='' if zh else ' ';dot='。' if zh else '.'
            def text(x,v):return x+sep+v+dot
            def pack(sentences,label,kind):
                q=dict(lang=lang,target=t,other=b,claim=t+sep+claim,sentences=sentences)
                uid=h('new-transfer-v1',q)[:18];assert uid not in seen;seen.add(uid)
                rows.append(dict(id=uid,q=q));key.append(dict(id=uid,group=j+1,label=label,kind=kind))
            for outcome,value in enumerate([yes,no,near,unknown]):
                for noise in (yes,no):
                    for flip in (False,True):
                        ss=[text(t,value),text(b,noise)]
                        pack(ss[::-1] if flip else ss,'TFUU'[outcome],['affirm','deny','neighbor','uncertain'][outcome])
            alias1='甲方' if zh else 'Entry A';alias2='乙方' if zh else 'Entry B'
            first=(t+'在记录中简称为甲方，'+b+'简称为乙方。') if zh else ('The log identifies '+t+' as Entry A and '+b+' as Entry B.')
            pack([first,text(alias2,yes),text(alias1,no)],'F','linked')
            pack([first,text(alias1,yes),text(alias2,no)],'T','linked')
    # 24 scenarios x 2 languages x (4 statuses x 2 distractors x 2 orders + 2 linked).
    assert len(key)==24*2*(4*2*2+2)==864
    rows.sort(key=lambda a:a['id']);key.sort(key=lambda a:a['id'])
    lock(here/'new_inputs.json',rows);lock(here/'new_labels.json',key)
    lock(here/'new_manifest.json',dict(design=sha_file(here/'holdout_lock.json'),code=sha_file(Path(__file__)),source=sha_file(here/'families.txt'),inputs=sha_file(here/'new_inputs.json'),labels=sha_file(here/'new_labels.json'),arithmetic_note='The pre-run multiplication was wrong. The planned factors 24*2*4*2*2 yield 768 direct rows. Adding 24*2*2 linked gives 864. All planned combinations are retained. Corrected before inference.'))
    print(len(key),Counter(x['kind'] for x in key))
if __name__=='__main__':main()
