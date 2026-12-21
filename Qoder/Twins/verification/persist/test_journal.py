import tempfile,sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'Agent-B'))
from journal import learn,resume,expected
class Mock:
    def __init__(self):self.g=1;self.w=[[0]*16 for i in range(16)];self.stop=False
    def status(self):return dict(generation=self.g,locked=False,valid=True,active=0,good=1)
    def weights(self):return self.w
    def request(self,op,bits):
        self.g+=1;self.w=expected(self.w,op,bits)
        if self.stop:raise IOError('interrupted response')
with tempfile.TemporaryDirectory() as z:
    p=Path(z);h=Mock();s=learn(h,p,{},[(2,3)]);assert h.g==2;h.stop=True
    try:learn(h,p,s,[(3,3),(2,6)])
    except IOError:pass
    else:raise ValueError('fault missing')
    assert h.g==3;h.stop=False;new=resume(h,p);assert h.g==4 and h.w[0][1]==0 and h.w[1][2]==1 and not (p/'pending.json').exists()
    learn(h,p,new,[(2,1)]);assert h.g==4
    h.g+=1
    try:learn(h,p,new,[(2,7)])
    except RuntimeError:pass
    else:raise ValueError('missed drift')
    print('PASS mock: lost ACK, no duplicate update, two-phase correction, no-op, external drift')
