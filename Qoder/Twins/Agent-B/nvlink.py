"""TWP2 hardware client. No simulation fallback. No erase or default automatic provisioning."""
from functools import reduce
from operator import xor
from contextlib import contextmanager
import secrets,struct

def need(ok,reason):
    if not ok:raise RuntimeError(reason)

class Channel:
    def __init__(self,serial):self.io=serial;self.n=secrets.randbelow(256)
    def request(self,op,bits):
        need(0<=bits<=65535 and op in (0,1,2,3,5,6,7,8,9,10),'invalid request')
        self.n=(self.n+1)&255
        data=struct.pack('<BBH',op,self.n,bits);req=b'\xd7\x3c'+data
        need(self.io.write(req+bytes([reduce(xor,req)]))==7,'short write')
        r=self.io.read(27)
        need(len(r)==27 and r[:2]==b'\xa5\x5a' and r[6:10]==data and not reduce(xor,r[2:]),'板端无应答或帧错误，停止，不使用模拟')
        need(r[2:6]==b'TWP2','未检测到持久化固件或存储校验失败：'+r[2:6].hex())
        return r[10:26]
    def status(self,refresh=False):
        a=self.request(7,0xb207) if refresh else self.request(6,secrets.randbits(16))
        gen,flags,slots=struct.unpack('<IBB',a[:6]);need(not any(a[6:]) and not flags&0xf2 and not slots&0xf0,'invalid status')
        return dict(generation=gen,valid=bool(flags&1),locked=bool(flags&4),active=(flags>>3)&1,blank=slots&3,good=(slots>>2)&3)
    def weights(self):
        data=b''.join(self.request(5,i) for i in range(8));a=[(x>>shift)&15 for x in data for shift in (0,4)];m=[a[k:k+16] for k in range(0,256,16)]
        need(all(m[i][i]==0 and all(m[i][j]==m[j][i] for j in range(16)) for i in range(16)),'bad weight dump');return m

@contextmanager
def connect(port):
    import serial
    from serial.tools.list_ports import comports
    need(port=='COM13' and [(p.device,p.location) for p in comports() if (p.vid,p.pid)==(0x1a86,0x7523)]==[('COM13','1-4')],'串口或物理位置不符')
    with serial.Serial(port=None,baudrate=115200,timeout=1.5,write_timeout=.7) as link:
        link.dtr=False;link.rts=False;link.port=port;link.open();link.reset_input_buffer()
        h=Channel(link);h.request(0,secrets.randbits(16));yield h
