from pathlib import Path
import tempfile,subprocess,sys,os,json,urllib.request,re,shutil
here=Path(__file__).resolve().parent
app=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else here/'product'
env={**os.environ,'MEMORY2B_NO_PAUSE':'1'}
def command(file,*args):
    return [os.environ.get('COMSPEC','cmd.exe'),'/d','/c',file,*args]
def script(file,timeout):
    r=subprocess.run(command(file),cwd=app,env=env,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=timeout)
    print(file, r.returncode, r.stderr[-350:],flush=True)
    if r.returncode:raise RuntimeError(r.stdout[-500:])
    return r.stdout,r.stderr
def verify():
    with tempfile.TemporaryDirectory(prefix='m2b-shipping-') as td:
        env['MEMORY2B_DB']=str(Path(td)/'profile.db')
        _,tests=script('运行自检.cmd',90)
        assert 'OK' in tests and 'skipped' not in tests
        (here/'tests.txt').write_text(tests,encoding='utf8')
        raw,_=script('运行真实2B演示.cmd',180)
        demo=json.loads(raw[raw.find('{'):]);assert demo['matches']==[True]*3 and demo['blocked']['action']=='ASK'
        (here/'demo_final.json').write_text(json.dumps(demo,indent=2,ensure_ascii=False),encoding='utf8')
        print('Live inference demo OK',demo['matches'],flush=True)
        with subprocess.Popen(command('启动记忆程序.cmd','--no-open'),cwd=app,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf8',errors='replace') as child:
            try:
                url=child.stdout.readline().strip();assert re.fullmatch(r'http://127\.0\.0\.1:\d+',url),url
                print('CMD live localhost',url,flush=True)
                with urllib.request.urlopen(url,timeout=8) as r:token=re.search(r'name="session" content="([^"]+)"',r.read().decode())[1]
                def invoke(v):
                    req=urllib.request.Request(url+'/api',headers={'X-Memory-Session':token,'Origin':url,'Content-Type':'application/json'},data=json.dumps(v).encode())
                    with urllib.request.urlopen(req,timeout=80) as r:
                        resp=json.load(r);assert resp['ok'],resp;return resp['result']
                assert invoke({'op':'health'})['available']
                log=here/'localrun.log'
                with log.open('w',encoding='utf8') as f:
                    import threading
                    def watch():
                        for line in child.stdout:f.write(line)
                    thread=threading.Thread(target=watch,daemon=True);thread.start()
                    try:subprocess.run([shutil.which('node'),str(here/'browser_qa.mjs'),url,str(here)],check=True,timeout=180)
                    finally:
                        invoke({'op':'shutdown'});child.wait(timeout=30);thread.join(timeout=3)
                assert child.returncode==0
            finally:
                if child.poll() is None:
                    try:child.wait(timeout=5)
                    except subprocess.TimeoutExpired:child.terminate()
        assert (Path(td)/'profile.db').exists()
        print('Launcher, model, SQLite, desktop and mobile end-to-end checks passed')
if __name__=='__main__':verify()
