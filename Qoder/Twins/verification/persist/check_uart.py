from pathlib import Path
import sys,struct
from types import SimpleNamespace
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parents[1]/'Agent-B'))
from nvlink import Channel,need
from functools import reduce
from operator import xor
class Mock:
    def write(self,v):
        need(len(v)==7 and v[:2]==b'\xd7\x3c' and reduce(xor,v)==0,'request');self.req=v[2:6];return 7
    def read(self,n):
        body=b'TWP2'+self.req+struct.pack('<IBB',7,9,12)+bytes(10)
        r=b'\xa5\x5a'+body+bytes([reduce(xor,body)])
        return self.change(r)
for transform in [lambda x: x[:-1],lambda x:x.replace(b'TWP2',b'TWB1'),lambda x:bytes(27),lambda x:b'',lambda x:x[:7]+bytes([x[7]^1])+x[8:10]+bytes([x[10]^1])+x[11:]]:
    f=Mock();f.change=transform
    try:Channel(f).status()
    except RuntimeError:continue
    raise ValueError('unexpectedly accepted mock')
f=Mock();f.change=lambda x:x
need(Channel(f).status()==dict(generation=7,valid=True,locked=False,active=1,blank=0,good=3),'status parsing')
print('PASS transport parser, status, truncated, wrong signature/echo, bad checksum, no answer')
