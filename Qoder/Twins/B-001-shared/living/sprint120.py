"""One L01 speed trial, temporary CRAM only. First reproduce the original checkpoint.
Store complete timestamped UART traffic in independently compressed chunks. No host pacing.
"""
import sys, time, os, struct, signal, shutil, secrets, hashlib, io, binascii
from collections import Counter
import zstandard as zstd
import run_board as R
from run_board import S, need, sha, base

BUILD='7213ea7ac369a4bb9e32f95880ac6f29457e12e31427b4cb954fbfeca2fb7a18'
ANCHOR='53433057ac822a52a25554a0134ed14233d3229e0dcfe7fc310d4b82306668ec'
BACKUP='107fe27e436814b94934a95e6a05c256ec7cb2138a01bfbfa6ca499eb1aea22e'
OUT=S.ROOT/'speed120_01'
MAX=4608
LOW=20*1024**3
CAP=16*1024**2

def prior_run(q,bundle,L):
    old=R.D/'physical'
    rec=q.read(old/'receipt.json')
    need(rec['ok'] and rec['restored'] and rec['verified']==2151 and rec['build']==BUILD,'previous run incomplete')
    need(all(sha(old/f)==h for f,h in rec['files'].items()),'old evidence mismatch')
    history=[q.read(p) for p in L.V.glob('cram_*.json')]
    latest=max(history,key=lambda v:v['finish'])
    need(latest['done'] and latest['id']==['0x603899']*3 and (latest['sbit'],latest['svf'])==L.orig[2:],'original not last')
    need(latest==q.read(old/'recovered.json')['receipt'],'unreviewed intervening load')
    need([v for v in history if v['sbit']==bundle[2]]==[q.read(old/'load.json')],'unexpected L01 history')
    anchor=S.resume(S.ROOT/'archive','main-640');need(S.digest(anchor)==ANCHOR,'bad anchor')
    return anchor

def preflight():
    q=R.qtools();bundle,sim=R.check(q,BUILD)
    import physical as L, guard as G
    need(sha(G.BASE)==BACKUP and shutil.disk_usage(S.ROOT).free>LOW+CAP,'backup/disk')
    G.pending();L.image(bundle);L.image(L.orig)
    s=prior_run(q,bundle,L)
    # Exercise the exact step function past the old endpoint before touching hardware.
    for _ in range(MAX):S.step(s,'main',lambda *_:None)
    print('Offline OK: original verified, L01 and checkpoint intact, validated step range',s['t'],flush=True)
    return q,bundle,sim,L,G

def prefix(exchange,sim):
    s=S.origin();n=0
    def send(op,p=b'',pol=0):
        nonlocal n
        reply=exchange(S.S.base.tx(op,p));need(reply==sim[n*768:(n+1)*768],('baseline mismatch',n));n+=1
        return reply
    send(S.NEW,struct.pack('<H',S.SEED))
    for i in range(640):
        S.step(s,'main',send)
        if i==319:send(S.SAVE)
    need(n==1282 and S.digest(s)==ANCHOR,'checkpoint mismatch')
    return s

def session(q,L,sim,a):
    with L.uart() as port,(OUT/'wire.zst').open('xb',buffering=0) as stream:
        seq=secrets.randbelow(40000);chunk=bytearray();codec=zstd.ZstdCompressor(level=3,write_checksum=True)
        def flush():
            if chunk:
                block=codec.compress(chunk);need(stream.tell()+len(block)<=CAP,'wire cap')
                need(stream.write(block)==len(block),'disk short write');chunk.clear()
        def exchange(data=b''):
            nonlocal seq
            tag=(b'3' if data else b'?')+struct.pack('<H',seq);seq+=1
            tx=L.frame(b'CX'+tag+data);stamp=time.time_ns();size=775 if data else 7
            need(port.write(tx)==len(tx),'short tx');rx=port.read(size)
            chunk.extend(struct.pack('<QQHH',stamp,time.time_ns(),len(tx),len(rx))+tx+rx)
            need(len(rx)==size and rx[:5]==b'CY'+tag and L.frame(rx[:-2])==rx,'CRC or sequence mismatch')
            if len(chunk)>=128*1363:flush()
            return rx[5:-2]
        def stop():return (OUT/'STOP').exists()
        def send(op,p,pol):return exchange(S.S.base.tx(op,p))
        try:
            for _ in range(3):exchange()
            with q.measure('rebuild640'):
                def start_frame(data):
                    need(not stop(),'stopped while reconstructing');return exchange(data)
                s=prefix(start_frame,sim);flush();a['prefixBytes']=stream.tell()
            print('640 verified, 120 second test begins',flush=True)
            counter=Counter();a['steps']=0;a['startNs']=time.time_ns();start=time.monotonic_ns();deadline=start+120000000000;milestone=30
            while time.monotonic_ns()<deadline:
                need(not stop() and a['steps']<MAX,'cancel or limit')
                e=S.step(s,'main',send);a['steps']+=1
                counter[e['act']]+=1;counter['updates']+=int(e['edits']>0);counter['supplies']+=int(e['gain']==4)
                if e['y'] is not None:counter['correct']+=int(e['prediction']==e['y'])
                if a['steps']%256==0:
                    need(shutil.disk_usage(OUT).free>LOW,'disk low');os.fsync(stream.fileno())
                elapsed=(time.monotonic_ns()-start)/1e9
                if elapsed>=milestone:
                    print('FPGA',round(elapsed,3),'seconds',a['steps'],'steps',stream.tell()-a['prefixBytes'],'compressed bytes flushed',flush=True);milestone+=30
            a.update(elapsed=elapsed,endNs=time.time_ns(),rate=a['steps']/elapsed,counts=dict(counter),lastStep=s['t'],stateHash=S.digest(s))
            flush();a['timedBytes']=stream.tell()-a['prefixBytes'];exchange();flush();os.fsync(stream.fileno())
            q.write(OUT/'end.json',s);a['totalWireBytes']=stream.tell()
        finally:flush()

def audit():
    a=S.read(OUT/'receipt.json');need(a['ok'] and a['restored'] and a['verified']==2151,'incomplete')
    need(all(sha(OUT/f)==h for f,h in a['files'].items()),'receipt mismatch')
    with zstd.ZstdDecompressor().stream_reader((OUT/'wire.zst').open('rb'),read_across_frames=True) as reader:
        data=reader.read(CAP+1)
        need(len(data)==(1282+2*a['steps'])*1363+4*34 and len(data)<=CAP,'incomplete or oversized stream')
    buf=io.BytesIO(data);seq=None;last=0
    def exchange(body=b''):
        nonlocal seq,last
        begin,end,nt,nr=struct.unpack('<QQHH',buf.read(20));tx=buf.read(nt);rx=buf.read(nr)
        n=int.from_bytes(tx[3:5],'little');tag=(b'3' if body else b'?')+tx[3:5]
        need((seq is None or n==seq+1) and end>=begin>=last and tx[:-2]==b'CX'+tag+body and rx[:5]==b'CY'+tag,'bad wire')
        for frame in (tx,rx):need(binascii.crc_hqx(frame[:-2],65535)==int.from_bytes(frame[-2:],'little'),'CRC')
        last=end;seq=n;return rx[5:-2]
    for _ in range(3):exchange()
    s=prefix(exchange,R.build.full_sim());need(last<=a['startNs'],'prefix clock')
    for _ in range(a['steps']):S.step(s,'main',lambda op,p,pol:exchange(S.S.base.tx(op,p)))
    need(last<=a['endNs'] and a['elapsed']>=120 and a['lastStep']==s['t'],'time/steps')
    exchange();need(not buf.read() and S.digest(s)==a['stateHash'] and s==S.read(OUT/'end.json'),'recovery mismatch')
    print('VERIFIED',a['steps'],a['elapsed'],a['rate'],a['counts'],'last',s['t'],'wire timed',a['timedBytes'],'including prefix',a['totalWireBytes'],'all folder bytes',sum(p.stat().st_size for p in OUT.iterdir()),'wall',a['wall'])

def main():
    q,bundle,sim,L,G=preflight()
    with base.exclusive():
        prior_run(q,bundle,L);OUT.mkdir();q.D=OUT;start=time.monotonic()
        a=q.report=dict(ok=False,restored=False,seconds={},build=BUILD,anchor=ANCHOR,runner=sha(S.ROOT/'sprint120.py'),scope='L01 volatile CRAM, 120s continuation, UART 1 Mbps')
        try:
            state,target,blank,replies=base.original(q,G,L,bundle,OUT)
            need(a['id']==['0x603899']*3 and a['originalChecks']==2151 and a['backup']==BACKUP,'guard')
            need(R.check(q,BUILD)==(bundle,sim),'build drift');prior_run(q,bundle,L);G.pending()
            prior=set(L.V.glob('cram_*.json'));loaded=False
            prev=signal.signal(signal.SIGINT,lambda *_:(OUT/'STOP').touch());t=time.monotonic()
            try:
                need(not (OUT/'STOP').exists(),'cancelled before load')
                with q.measure('temporaryLoad'):
                    try:receipt=L.load(bundle)
                    except BaseException:
                        a['loadUncertain']=True;created=set(L.V.glob('cram_*.json'))-prior
                        if len(created)==1:
                            v=q.read(created.pop());loaded=(v['sbit'],v['svf'])==bundle[2:] and v['id']==a['id'] and v['bytes']==9188552
                        raise
                    loaded=True;q.write(OUT/'load.json',q.read(receipt))
                session(q,L,sim,a)
            finally:
                try:
                    if loaded:
                        with q.measure('reloadOriginal'):receipt=L.load(L.orig)
                        with q.measure('restoreAndCheck'):
                            target+=int((time.monotonic()-t)/30);log=G.restore(state,target,blank,replies,fresh_receipt=receipt)
                            q.write(OUT/'recovered.json',dict(receipt=q.read(receipt),target=target,verified=len(G.SCAN),frames=log))
                            a.update(restored=True,verified=len(G.SCAN))
                finally:signal.signal(signal.SIGINT,prev)
            need(a['restored'] and a['elapsed']>=120 and a['steps']>0,'incomplete');a['ok']=True
        except BaseException as exc:a['failure']=repr(exc);raise
        finally:
            a['wall']=time.monotonic()-start;a['files']={f.name:sha(f) for f in OUT.iterdir() if f.is_file()};q.write(OUT/'receipt.json',a)
    audit()

if __name__=='__main__':
    need(__debug__,'checks required')
    if sys.argv[1:]==['preflight']:preflight()
    elif sys.argv[1:]==['audit']:audit()
    elif sys.argv[1:]==['temporary-120s']:main()
    else:raise SystemExit('preflight | temporary-120s | audit')
