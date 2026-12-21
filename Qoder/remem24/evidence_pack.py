"""Create a portable offline score-verification kit, no histories, gold or keys."""
import io,json,subprocess,sys,zipfile
from pathlib import Path
import recheck_public as audit
from worker import stable,dump,sha
from audit_direct import codes
from review import read


def main():
    base=Path('runs');out=base/'R08verify';out.mkdir(exist_ok=True)
    rows=[];sources={};control_example=None
    for ch,name in [('E','explicit'),('I','implicit')]:
        d=base/('R08formal'+ch);r=base/('R08raw'+ch);inputs=list(map(json.loads,(d/'input.jsonl').read_bytes().splitlines()))
        a=codes(d/'types.txt','SFNODTVIG');b=codes(r/'types.txt','ABC');assert len(inputs)==len(a)==len(b)==150
        raw=read(r/'frozen.json');assert sha((r/'input.jsonl').read_bytes())==raw['input'];assert raw['source']==sha((d/'input.jsonl').read_bytes())
        sources[name]={'reader_output_sha256':sha((d/'types.txt').read_bytes()),'control_output_sha256':sha((r/'types.txt').read_bytes()),'decision_input_sha256':raw['source']}
        for it in inputs:
            i=it['n'];rows.append(dict(split=name,stimulus=audit.fingerprint(it['request'],it['evidence']),code=a[i],raw=b[i]))
    rows.sort(key=lambda r:r['stimulus']);body=b''.join(map(dump,rows))
    from methods import render
    info=dict(experiment='R08, 2026-12-18. One semantic decision per item, explicit and implicit splits in separate fresh Qoder general-purpose sessions (batch context). No voting or cross-arm correction.',
              limitations='Unpinned backend / seed. Prior aggregate benchmark results existed. Direct control run retrospectively after candidate locked. This kit verifies the archived predictions and scores only, not model regeneration.',
              instructions='解压后执行 python -I -S recheck_public.py --download；只读取两份 SHA-256 锁定的公开原始数据。如已有同版本原文件，可将 --download 换成存放 explicit_single.json 和 implicit_single.json 的目录路径。',
              reference='https://arxiv.org/html/2601.16621v1#A4.T11',corrections='https://github.com/XueyangFeng/RPEval',
              fields='stimulus=SHA256(compact UTF-8 JSON array [question, normalized full evidence]); code=one of SFNODTVIG; raw=the independent direct decision',
              mapping=audit.MAP,raw_template=render('{request}','{evidence}','direct',[0,1,2]),sources=sources,
              protocol='accuracy by split, macro-F1 over A/B/C, paired percentile bootstrap 10000 draws by normalized question, seed=42; main score.py report uses 2000 draws',
              observations=sha(body),policy=sha((base/'R08formalE/policy.txt').read_bytes()))
    files={'policy.txt':(base/'R08formalE/policy.txt').read_bytes(),'observations.jsonl':body,'experiment.json':(json.dumps(info,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode(),
           'recheck_public.py':Path('recheck_public.py').read_bytes()}
    for name,content in files.items():stable(out/name,content)
    run=subprocess.check_output([sys.executable,'-I','-B','-S',str(out/'recheck_public.py'),'private/raw']);data=json.loads(run)
    agree=read(base/'R08/with_control.json')
    for mode in ['explicit','implicit']:
        for k in ['correct','accuracy','macro_f1','recall','invalid']:assert data[mode][k]==agree[mode]['candidate'][k]
        assert data[mode]['raw_correct']==agree[mode]['control']['correct'] and data[mode]['delta_ci95']==agree[mode]['delta_cluster_ci95']
    files['verified.json']=run;stable(out/'verified.json',run)
    z=io.BytesIO()
    with zipfile.ZipFile(z,'w') as archive:
        for name,v in sorted(files.items()):
            assert all(k not in v for k in (b'private_key_hex',b'AppData',b'WorkBuddy'))
            archive.writestr(zipfile.ZipInfo(name,date_time=(2026,12,18,0,0,0)),v,compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(z) as archive:assert archive.testzip() is None and set(archive.namelist())==set(files)
    stable(base/'R08-scorekit.zip',z.getvalue());print('confirmed',[(k,v['correct'],v['raw_correct']) for k,v in data.items()]);print('kit',len(z.getvalue()),sha(z.getvalue()))
if __name__=='__main__':main()
