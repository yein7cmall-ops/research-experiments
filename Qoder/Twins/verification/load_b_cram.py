"""Replay only the specific Fabric Configuration CRAM SVF for twin_b. No generic SVF interpreter."""
from pathlib import Path
from contextlib import contextmanager
import ctypes as c
import hashlib,sys,json,time,re
from datetime import datetime

BASE=Path(__file__).resolve().parents[1]
SVF=Path('C:/temp/spark_200h_2319/sramB_o4zzizgc/twin_b.svf')
BIT=BASE/'Agent-B'/'board'/'twin_b.sbit'
BIT_SHA='feae52a74579381fae4552cb437240dabf969eaf395ca0a9771c2c78e3725bfd'
SVF_SHA='e4e1028a20bbb5ae1dceb0d22a1b7f6bc6e598e3f76d5b87070eed90e350752a'
DRIVE=0x121
ID=0x00603899
U=c.c_uint32
ref=c.byref

def need(cond,reason):
    if not cond: raise RuntimeError(reason)

def image():
    bit=BIT.read_bytes(); text=SVF.read_bytes()
    need(hashlib.sha256(bit).hexdigest()==BIT_SHA and hashlib.sha256(text).hexdigest()==SVF_SHA,'changed file')
    need(b'Logos2-PG2L200H--6-FBB484\0' in bit[:100] and b'twin_b\0' in bit[:100],'part or top')
    items=re.sub(rb'//[^\n]*',b'',text).split(b';')
    dr=items[19].strip();prefix=b'SDR 73508416 TDI ('
    need(dr.startswith(prefix) and dr.endswith(b')'),'bad SDR')
    data=bytes.fromhex(dr[len(prefix):-1].decode('ascii'))[::-1]
    need(len(data)*8==73508416 and data==bit.translate(bytes(int(f'{i:08b}'[::-1],2) for i in range(256))),'payload differs from B')
    items[19]=b'BITSTREAM'
    actual=[' '.join(t.decode('ascii').split()) for t in items]
    expected=['TRST OFF','ENDIR IDLE','ENDDR IDLE','STATE RESET','STATE IDLE','FREQUENCY 1E6 HZ','TIR 0','HIR 0','TDR 0','HDR 0','RUNTEST IDLE 2000000 TCK','SIR 10 TDI (283)','SDR 32 TDI (00000000) TDO (00603899) MASK (0FFFFFFF)','STATE RESET','STATE IDLE','SIR 10 TDI (28A)','RUNTEST IDLE 100 TCK','SIR 10 TDI (28B)','RUNTEST IDLE 500000 TCK','BITSTREAM','RUNTEST RESET 100 TCK','RUNTEST IDLE 10000 TCK','SIR 10 TDI (28D)','RUNTEST IDLE 10000 TCK','SIR 10 TDI (3FF)','SIR 10 TDI (159)','SDR 32 TDI (00000000) TDO (00001000) MASK (00001000)','STATE RESET','']
    need(actual==expected,'unexpected vendor sequence');return data


def check(status):need(status==0,'FTDI status '+str(status))

class Link:
    def __init__(self,d,h):self.d=d;self.h=h
    def write(self,b):
        count=U();check(self.d.FT_Write(self.h,c.create_string_buffer(b),len(b),ref(count)));need(count.value==len(b),'short FTDI write')
    def exchange(self,b,n):
        self.write(b+b'\x87');buf=c.create_string_buffer(n);count=U();check(self.d.FT_Read(self.h,buf,n,ref(count)));need(count.value==n,'short FTDI read');return buf.raw
    def flush(self):
        pins=self.exchange(b'\x81',1)[0];need(pins&1==0,'unexpected TCK')
    def tms(self,n,bits,last=0):
        need(1<=n<=7 and 0<=bits<1<<n,'TMS');self.write(bytes([0x4b,n-1,bits|(last<<7)]))
    def reset(self):self.tms(6,63)
    def idle(self):self.tms(1,0)
    def shift(self,data):
        for offset in range(0,len(data),32768):
            chunk=data[offset:offset+32768];self.write(b'\x19'+(len(chunk)-1).to_bytes(2,'little')+chunk)
    def wait_idle(self,n):
        self.shift(bytes(n//8))
        if n%8:self.write(bytes([0x1b,n%8-1,0]))
        self.flush()
    def ir(self,v):
        need(v in (0x283,0x28a,0x28b,0x28d,0x3ff,0x159),'IR')
        self.tms(4,3) # Idle -> Select DR -> Select IR -> Capture IR -> Shift IR
        self.write(bytes([0x19,0,0,v&255,0x1b,0,(v>>8)&1]));self.tms(3,3,v>>9)
    def read32(self):
        self.tms(3,1) # idle to shift DR
        raw=self.exchange(bytes.fromhex('39 02 00 00 00 00 3b 06 00 6b 00 01 4b 01 01'),5)
        return int.from_bytes(raw[:3],'little')|((raw[3]>>1)<<24)|((raw[4]>>7)<<31)
    def status(self):
        self.ir(0x159);value=self.read32();self.reset();self.flush();return value
    def identify(self):
        self.reset();self.idle();self.ir(0x283);v=self.read32();need(v==ID,'wrong JTAG ID '+hex(v));return v

@contextmanager
def cable():
    d=c.WinDLL('ftd2xx.dll');cnt=U();check(d.FT_CreateDeviceInfoList(ref(cnt)));found=[]
    for i in range(cnt.value):
        flags,typ,usb,loc=[U() for k in range(4)];desc=c.create_string_buffer(128);ser=c.create_string_buffer(64);dummy=c.c_void_p()
        check(d.FT_GetDeviceInfoDetail(i,ref(flags),ref(typ),ref(usb),ref(loc),ser,desc,ref(dummy)))
        if usb.value==0x04036014 and typ.value==8:continue
        need(usb.value==0x04036010 and typ.value==6 and not flags.value&1,'unexpected adapter or in use');found.append((loc.value,desc.value))
    need(sorted(found)==[(DRIVE,b'Dual RS232-HS A'),(0x122,b'Dual RS232-HS B')],'adapter changed')
    h=c.c_void_p();check(d.FT_OpenEx(c.c_void_p(DRIVE),4,ref(h)));switched=False
    try:
        port=c.c_int32();check(d.FT_GetComPortNumber(h,ref(port)));need(port.value==7,'wrong channel')
        check(d.FT_SetTimeouts(h,6000,6000));check(d.FT_SetBitMode(h,0,2));switched=True;time.sleep(.05);check(d.FT_Purge(h,3));s=Link(d,h)
        need(s.exchange(b'\xaa',2)==b'\xfa\xaa','MPSSE synchronization failed')
        s.write(bytes.fromhex('8b 97 8d 86 05 00 80 08 0b'));s.flush() # 12 MHz / (2*(5+1)), outputs TCK,TDI,TMS only
        yield s
    finally:
        if switched:d.FT_SetBitMode(h,0,0)
        d.FT_Close(h)


def main():
    need(sys.argv[1:] in [['probe'],['load-twin-b-cram']],'explicit mode required')
    data=image();load=sys.argv[1]=='load-twin-b-cram';stamp=datetime.now().astimezone();log={'time':stamp.isoformat(),'sbit':BIT_SHA,'svf':SVF_SHA,'tck_hz':1000000,'mode':sys.argv[1]}
    with cable() as s:
        log['id']=[hex(s.identify()) for _ in range(3)];s.reset();s.idle();log['before']=hex(s.status());print(log,flush=True)
        if not load:return
        need(log['before'] not in ('0xffffffff','0x0'),'bad initial status')
        s.reset();s.idle();s.wait_idle(2000000);s.ir(0x283);need(s.read32()==ID,'device changed')
        s.reset();s.idle();s.ir(0x28a);s.wait_idle(100);s.ir(0x28b);s.wait_idle(500000)
        s.tms(3,1);s.shift(data[:-1]);s.write(bytes([0x1b,6,data[-1]&127]));s.tms(3,3,data[-1]>>7)
        s.reset()
        for _ in range(14):s.tms(7,127)
        s.tms(2,3);s.idle();s.wait_idle(10000);s.ir(0x28d);s.wait_idle(10000);s.ir(0x3ff);v=s.status()
        log.update(status=hex(v),done=bool(v&4096) and v!=0xffffffff,bytes=len(data),finish=datetime.now().astimezone().isoformat())
    path=BASE/'verification'/('cram_'+stamp.strftime('%Y%m%d_%H%M%S')+'.json')
    with path.open('x',encoding='utf8') as f:json.dump(log,f,indent=2)
    print(log,flush=True);need(log['done'],'no DONE indication; do not start UART')

if __name__=='__main__':main()
