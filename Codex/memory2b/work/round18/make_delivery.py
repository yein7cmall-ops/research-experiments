from extract import ROOT,get,sha,stable
from pathlib import Path
import json,hashlib,os,zipfile,shutil,sys,tempfile,subprocess,time
from assemble_data import build
def run():
    root=ROOT;out=root.parent.parent/'outputs'
    build()
    excluded={'qa_raw.json','qa2_raw.json','qa2_prompts.json','semantic_blind.json','qa2_route.json','longmemeval_s_cleaned.json','feature_keys.json','source_listing.json','fetch.py','make_delivery.py','ui_test.mjs'}
    files={p.name:p for p in root.iterdir() if p.is_file() and p.name not in excluded and p.suffix in ('.py','.json','.gz','.txt','.md','.html','.js','.mjs')}
    files['examples.jsonl']=root/'examples.jsonl'
    for folder in ('memory2b','encoder'):
        files.update({p.relative_to(root).as_posix():p for p in (root/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts})
    orig=(out/'拾忆2B/运行自检.cmd').read_text('utf-8-sig')
    files['同卷盲测226题.txt']=out/'同卷盲测226题.txt'
    files['打开说明.txt']=('解压后请先阅读 README.md。\r\n双击 运行演示.cmd 可用本机保存的 2B 分数体验检索和写入预览。\r\n运行复核.cmd 会校验逐题记录、重算得分并执行 73 项测试，无需加载模型。\r\n运行真实模型.cmd 会查找已有的本机 MiniCPM5-2B，读取包内语义编码器，再用虚构数据检验回答和撤回。\r\n').encode('utf-8-sig')
    for name,cmd in [('运行演示','station.py demo'),('运行复核','verify.py --tests'),('运行真实模型','smoke_live.py')]:
        files[name+'.cmd']=orig.replace('test_memory.py %*',cmd).replace('\n','\r\n').encode('ascii')
    sums={n:sha(p) if isinstance(p,Path) else hashlib.sha256(p).hexdigest() for n,p in files.items()}
    files['SHA256SUMS.json']=json.dumps(sums,ensure_ascii=False,indent=2,sort_keys=True).encode()
    dest=out/'拾忆RSI程序与复核.zip'
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for n,p in sorted(files.items()):
            assert not n.startswith(('/','\\')) and '..' not in Path(n).parts
            name='拾忆RSI/'+n
            if isinstance(p,Path):z.write(p,name,compress_type=zipfile.ZIP_STORED if n.endswith(('.npz','.gz')) else zipfile.ZIP_DEFLATED)
            else:z.writestr(name,p)
    receipts={p.name:dict(size=p.stat().st_size,sha256=sha(p)) for p in [dest,out/'同卷盲测226题.txt',out/'拾忆记忆实验室.html']}
    print('delivery',len(files),receipts,flush=True)
    scratch=Path(tempfile.mkdtemp(dir=root.parent,prefix='release18-'))
    with zipfile.ZipFile(dest,'r') as z:
        assert len(z.infolist())==len(files) and z.testzip() is None
        z.extractall(scratch)
    target=scratch/'拾忆RSI';checks={}
    env=dict(os.environ,PYTHONUTF8='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',MEMORY2B_NO_PAUSE='1')
    for command in [['station.py','demo'],['station.py','sample'],['verify.py','--tests','--search']]:
        print('verify',command,flush=True)
        r=subprocess.run([sys.executable,'-X','utf8','-B','-u',*command],cwd=target,env=env,capture_output=True,encoding='utf8',timeout=480)
        log=r.stdout+r.stderr
        print(log[-1150:],flush=True);assert not r.returncode,log[-1100:]
        checks[command[0]+' '+command[1]]=log
    if os.name=='nt':
        for cmd in ['运行演示.cmd']:
            r=subprocess.run([str(target/cmd)],cwd=target,env=env,capture_output=True,encoding='utf8',timeout=40)
            assert not r.returncode and 'ASK' in r.stdout,(r.stdout,r.stderr)
            checks[cmd]='PASS'
    assert all(sha(target/n)==d for n,d in sums.items())
    (root/'published.log').write_text(json.dumps(dict(receipts=receipts,checks=checks,files=len(sums),verified_directory=str(target)),ensure_ascii=False,indent=2),'utf8')
    print('Verified extracted distribution',len(sums),'checksums',target)
if __name__=='__main__':run()
