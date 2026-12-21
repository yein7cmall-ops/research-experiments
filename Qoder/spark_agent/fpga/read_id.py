"""Windows D2XX, this board's labeled JTAG port only. No IR shift or configuration.
The FTDI mode is temporary. Test-Logic-Reset here is the IEEE 1149.1 TAP state,
not the board reset. Refuse any other adapter/port or a busy channel.
"""
import argparse
import ctypes as c
import json
import time
from datetime import datetime
from pathlib import Path


def check(status):
    if status:
        raise OSError(f'D2XX status {status}')


def check_link(exchange):
    # Only shift the reset-selected IDCODE DR. Do not enter Shift-IR or touch any configuration path.
    # With one 32-bit shift register, each marker must appear exactly 32 TCKs after TDI.
    from secrets import token_bytes
    out = []
    for _ in range(3):
        marker = token_bytes(8)
        cmd = bytes.fromhex('4b 05 3f 4b 03 02 39 0b 00') + marker + bytes(4) + bytes.fromhex('4b 02 03 87')
        rx = exchange(cmd, 12)
        out.append(dict(tdi=marker.hex(), tdo=rx.hex(),
                        id_matches=rx[:4] == bytes.fromhex('99 38 60 00'),
                        delayed_32_bits=rx[4:] == marker))
    return out


def identify(link_test=False):
    d = c.WinDLL('ftd2xx.dll')
    u32, ref = c.c_uint32, c.byref
    count = u32()
    check(d.FT_CreateDeviceInfoList(ref(count)))
    # FT232H (PID 6014) may also be plugged in. Enumerate only; do not open it.
    targets = []
    for i in range(count.value):
        flags, typ, usb, loc = [u32() for _ in range(4)]
        desc, serial, dummy = c.create_string_buffer(128), c.create_string_buffer(64), c.c_void_p()
        check(d.FT_GetDeviceInfoDetail(i, ref(flags), ref(typ), ref(usb), ref(loc), serial, desc, ref(dummy)))
        if usb.value == 0x04036014 and typ.value == 8:
            continue
        if usb.value != 0x04036010 or typ.value != 6 or flags.value & 1:
            raise RuntimeError('Unexpected or busy FT2232H')
        targets.append((desc.value, loc.value))
    if sorted(targets) != [(b'Dual RS232-HS A', 0x121), (b'Dual RS232-HS B', 0x122)]:
        raise RuntimeError('Adapter layout changed; check wiring first')
    h = c.c_void_p()
    check(d.FT_OpenEx(c.c_void_p(0x121), 4, ref(h)))  # FT_OPEN_BY_LOCATION
    switched = False
    try:
        port = c.c_int32()
        check(d.FT_GetComPortNumber(h, ref(port)))
        if port.value != 7:
            raise RuntimeError('Expected the verified COM7 A interface')
        check(d.FT_SetTimeouts(h, 750, 750))
        def exchange(cmd, n):
            sent, received = u32(), u32()
            check(d.FT_Write(h, c.create_string_buffer(cmd), len(cmd), ref(sent)))
            if sent.value != len(cmd):
                raise RuntimeError('Incomplete MPSSE command')
            buf = c.create_string_buffer(n)
            check(d.FT_Read(h, buf, n, ref(received)))
            if received.value != n:
                raise RuntimeError('Incomplete response')
            return buf.raw
        check(d.FT_SetBitMode(h, 0, 2))
        switched = True
        time.sleep(0.05)  # allow FTDI mode transition before the sync token
        check(d.FT_Purge(h, 3))
        if exchange(bytes.fromhex('aa 87'), 2) != b'\xfa\xaa':
            raise RuntimeError('No MPSSE sync')
        # Divisor 59 with 12MHz base: 100kHz. TCK,TDI,TMS driven; TDO and all auxiliary pins are inputs.
        init = bytes.fromhex('8b 97 8d 86 3b 00 80 08 0b')
        # TMS 111111 -> TAP reset; 0100 -> Shift-DR, LSB first capture; 110 -> Idle.
        scan = bytes.fromhex('4b 05 3f 4b 03 02 28 07 00 4b 02 03 87')
        raw = [exchange(init+scan, 8), exchange(scan, 8), exchange(scan, 8)]
        if link_test:
            if raw != [bytes.fromhex('99 38 60 00 00 00 00 00')] * 3:
                raise RuntimeError('Default DR changed, refusing marker test')
            markers = check_link(exchange)
    finally:
        try:
            if switched:
                check(d.FT_SetBitMode(h, 0, 0))
        finally:
            check(d.FT_Close(h))
    code = int.from_bytes(raw[0][:4], 'little')
    ok = len(set(raw)) == 1 and code not in (0, 0xffffffff) and (code & 1) and ((code >> 1) & 2047) not in (0, 2047)
    result = dict(time=datetime.now().astimezone().isoformat(),channel='FT2232H A / COM7',tck_hz=100000,
                  capture_lsb=[v.hex() for v in raw], plausible=bool(ok), first_word=f'0x{code:08X}',
                  part=f'0x{(code>>12)&65535:04X}',manufacturer=f'0x{(code>>1)&2047:03X}')
    if link_test:
        result.update(markers=markers, matched=sum(x['id_matches'] and x['delayed_32_bits'] for x in markers),
                      scope='JTAG reset-selected DR only, no FPGA configuration or user-logic test')
    print(json.dumps(result, indent=2))
    if not ok:
        raise RuntimeError('No stable plausible IDCODE. Not a device identification.')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirmed-jtag-a', action='store_true', required=True)
    parser.add_argument('--record', type=Path)
    parser.add_argument('--link-test', action='store_true', help='Verify TDI -> IDCODE shift register -> TDO with three markers')
    args = parser.parse_args()
    if args.record and args.record.exists():
        parser.error('Record already exists')
    data = identify(args.link_test)
    if args.record:
        with args.record.open('x', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
    if args.link_test and data['matched'] != 3:
        raise SystemExit('No confirmation of a single 32-bit data shift path')
