"""Build the extension against the sealed K01S1 computation without touching the running job."""
from pathlib import Path
import hashlib
root=Path(__file__).resolve().parent
src=(root/'social.py').read_bytes(); assert hashlib.sha256(src).hexdigest()=='c64d6383c8c9f2ce3ffb4abd03fe3a2cb2d175b0c2c6de71a928a2d16ce0d068'
text=src.decode();block=text[text.index('@t.inference_mode()'):text.index('def main():')]
def replace(a,b):
    global block
    assert block.count(a)==1,a
    block=block.replace(a,b)
replace('u=nums(pairs,k,12,2) if not fixed else fixedmask.expand(-1,k,-1,-1)','fresh=nums(pairs,k,12,2)\n        u=fixedmask.expand(-1,k,-1,-1) if fixed else fresh')
replace('qg.manual_seed(seed+500000000)','qg.manual_seed(seed+500000000+cycle*1000003)')
replace('dlt=by[0]-by[1:];mom=t.cat((by,dlt),0).double()/qnum','byaction=good.reshape(3,pairs,qnum).sum(-1)\n        dlt=by[0]-by[1:]\n        mom=t.cat((by,byaction,dlt,byaction[0]-byaction[1:]),0).double()/qnum')
replace('return dict(n=pairs*qnum,strict=by.sum(1).tolist(),act=act.tolist(),unknown=unknown.tolist(),allCorrect=(by==qnum).sum(1).tolist(),avg=mean.tolist(),se=se.tolist(),example=[Q[0,0].tolist(),v[:,0,0,0].tolist(),m[:,0,0,0].tolist()])','''assert bool((by<=byaction).all()) and bool((byaction[2]==qnum//2).all())
        return dict(n=pairs*qnum,strict=by.sum(1).tolist(),act=act.tolist(),unknown=unknown.tolist(),allCorrect=(by==qnum).sum(1).tolist(),gap=mean[6:].tolist(),se=se[6:].tolist(),kept=bool((mean[6:]>3*se[6:]).all()),example=[Q[0,0].tolist(),v[:,0,0,0].tolist(),m[:,0,0,0].tolist()])''')
replace('if cycle in (1,2,4,8,16,32,64,horizon)','if cycle in (1,4,8,16,horizon)')
# The queue must not initialize PyTorch until the first GPU owner releases its lock.
# The main loop enters inference mode at the call site, after the gate.
replace('@t.inference_mode()\n','')
code=(root/'follow.in').read_text(encoding='utf8').replace('# INSERT_K01_FUNCTION',block)
compile(code,'follow.py','exec');(root/'follow.py').write_bytes(code.encode());print(len(code),hashlib.sha256(code.encode()).hexdigest())
