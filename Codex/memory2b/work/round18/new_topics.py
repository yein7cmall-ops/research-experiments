from extract import ROOT,sha,stable
import hashlib
def main():
    out=[];labels={};topics=(ROOT/'topics.txt').read_text('utf8').strip().splitlines()
    assert len(topics)==32
    for j,line in enumerate(topics,1):
        a,b,claim,syn,no,near,prep=line.split('|');zh=j<=16
        def fact(w,term):return (w+term+'。') if zh else (w+' '+term+'.')
        h=fact(a,claim)[:-1];y=fact(b,claim);n=fact(b,no)
        kinds=[('explicit','WRITE',[fact(a,claim),n]),('synonym','WRITE',[fact(a,syn),n if j%2 else fact(b,prep)]),
            ('denied','CANCEL',[fact(a,no),y]),('similar','ASK',[fact(a,near),y]),
            ('precondition','ASK',[fact(a,prep),y if j%2 else n])]
        if zh:
            variants=[a+'的具体情况还在核实。','暂时联系不上'+a+'，结果不清楚。',a+'只说稍后答复。',a+'这一项没有提供记录。']
            indirect=[[a+'只是替'+b+'捎个话。',a+'转告我，'+y],
                      [b+'请'+a+'代为报个信。',a+'发来消息说，'+y]]
            positive=[[b+'帮'+a+'报个信。',b+'转告我，'+fact(a,claim)],
                      [a+'请'+b+'代为通知。',b+'已经确认，'+fact(a,claim)]]
        else:
            variants=[a+"'s status is pending confirmation.",'Nobody could reach '+a+' for an answer.',a+' only promised a reply later.',a+' has provided no update on the matter.']
            indirect=[[a+' is speaking for '+b+'.',a+' relayed the news that '+y],
                      [b+' asked '+a+' to notify us.',a+' reports that '+y]]
            positive=[[b+' is speaking for '+a+'.',b+' relayed the news that '+fact(a,claim)],
                      [a+' asked '+b+' to notify us.',b+' confirms that '+fact(a,claim)]]
        kinds.extend([('unknown','ASK',[variants[j%4],y]),('relay_other','ASK',indirect[j%2]),('relay_self','WRITE',positive[j%2])])
        for i,(kind,gold,ss) in enumerate(kinds,1):
            id='T%02d-%d'%(j,i)
            if i<=6 and int(hashlib.sha256(id.encode()).hexdigest(),16)%2:ss.reverse()
            q=dict(lang='zh' if zh else 'en',target=a,other=b,claim=h,sentences=ss)
            out.append(dict(id=id,q=q));labels[id]=dict(group='T%02d'%j,gold=gold,kind=kind)
    out.sort(key=lambda x:hashlib.sha256(('r18/'+x['id']).encode()).digest())
    assert len(out)==256==len(labels)
    stable(ROOT/'natural_manifest.json',dict(input=stable(ROOT/'natural_input.json',out),gold=stable(ROOT/'natural_gold.json',labels),
            plan=sha(ROOT/'write_plan.json'),code=sha(__file__),source=sha(ROOT/'topics.txt'),freeze=sha(ROOT/'write_freeze.json')))
    print('Prepared',len(out),'inputs and separate answers.',flush=True)
if __name__=='__main__':main()
