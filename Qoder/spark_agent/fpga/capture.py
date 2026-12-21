"""单次被动接收 trace_uart；协议一致性不能证明来源或上板。"""

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath


START = bytes.fromhex('A5 5A B4 00 00 00')
SIZE = 1008 * 27
BAUD = 115200
TIMEOUT = 30
SCOPE = '来源未验证；即使审计通过也不证明上板。'
WARNING = ('打开或关闭串口时，驱动可能改变 DTR/RTS 电平、清空缓冲或导致复位。'
           '不能接受风险时请勿运行。')


def port_name(value):
    if not re.fullmatch(r'COM[1-9][0-9]{0,2}', value) or value == 'COM7':
        raise argparse.ArgumentTypeError('只允许规范大写 COMx；永久禁止 COM7 (JTAG A)')
    return value


def output_path(value):
    path = PureWindowsPath(value)
    if (not path.name or value.replace('/', '\\').startswith('\\\\')
            or (path.drive and not path.is_absolute())
            or any(part == '..' or part.endswith((' ', '.')) or ':' in part
                   or PureWindowsPath(part).is_reserved()
                   for part in path.parts[bool(path.anchor):])):
        raise argparse.ArgumentTypeError('只允许本地新目录，不接受网络、设备或上级路径')
    return Path(value)


def arguments():
    parser = argparse.ArgumentParser(
        allow_abbrev=False,
        description=f'只读接收 115200 8N1，限时 {TIMEOUT} 秒。{SCOPE}',
        epilog=f'{WARNING} 不枚举、不发命令、不主动复位。须在终端再次确认 UART。'
               '首个 A5 5A B4 00 00 00 前的字节另存；锁定后连续保留 1008 帧或截断数据。')
    parser.add_argument('--confirmed-port', type=port_name, required=True, action='append',
                        metavar='COMx', help='人工核实的 UART；严禁 COM7 (JTAG A)')
    parser.add_argument('--out', type=output_path, required=True, action='append',
                        metavar='DIR', help='不存在的本地目录，父目录必须已存在，禁止网络映射盘')
    args = parser.parse_args()
    if len(args.confirmed_port) != 1 or len(args.out) != 1:
        parser.error('每个参数必须且只能提供一次')
    port, out = args.confirmed_port[0], args.out[0]
    if sys.platform != 'win32':
        parser.error('仅支持 Windows 本地 COM 口')
    if out.exists() or out.is_symlink() or not out.parent.is_dir():
        parser.error('--out 必须是全新目录，且父目录已存在')
    if not sys.stdin.isatty():
        parser.error('必须在交互终端人工确认 UART')
    confirm = f'UART {port}'
    try:
        answer = input(f'{WARNING}\n仅当已人工核实 {port} 为目标 UART 而非 JTAG，'
                       f'且输出为本地目录时，输入 {confirm} 确认：')
    except (EOFError, KeyboardInterrupt):
        answer = None
    if answer != confirm:
        parser.error('未确认，未打开串口')
    return port, out


def utc():
    return datetime.now(timezone.utc).isoformat()


def receive(serial, port, data):
    """只在尚未锁定时搜索，跨块保留起始标记的可能重叠区。"""
    uart = serial.Serial(port=None, baudrate=BAUD, bytesize=8, parity='N', stopbits=1,
                         timeout=0.1, xonxoff=False, rtscts=False, dsrdtr=False)
    # 仅在未打开时配置初始非断言状态，不在已打开的端口上切换控制线。
    uart.dtr = False
    uart.rts = False
    uart.port = port
    deadline = time.monotonic() + TIMEOUT
    start = -1
    uart.open()
    try:
        while time.monotonic() < deadline:
            before = len(data)
            count = 1024 if start < 0 else min(1024, SIZE - (before - start))
            data.extend(uart.read(count))
            if start < 0:
                start = data.find(START, max(0, before - len(START) + 1))
            if start >= 0 and len(data) - start == SIZE:
                return 'length_reached'
        return 'timeout'
    finally:
        uart.close()


def save(file, data):
    if file.write(data) != len(data):
        raise OSError(f'写入不完整：{file.name}')
    file.flush()
    return {'file': Path(file.name).name, 'length': len(data),
            'sha256': hashlib.sha256(data).hexdigest()}


def capture(port, out):
    import serial
    import audit_frames

    out.mkdir(exist_ok=False)
    with ((out / 'unverified.raw').open('xb') as raw_file,
          (out / 'unverified-prefix.raw').open('xb') as prefix_file,
          (out / 'unverified-report.json').open('x', encoding='utf-8') as report_file):
        data = bytearray()
        report = {'scope': SCOPE, 'port': port, 'baud': BAUD, 'format': '8N1',
                  'timeout_seconds': TIMEOUT, 'expected_bytes': SIZE, 'started_utc': utc()}
        try:
            report['stop'] = receive(serial, port, data)
        except KeyboardInterrupt:
            report['stop'] = 'interrupted'
        except Exception as exc:
            report['stop'] = 'serial_error'
            report['error'] = f'{type(exc).__name__}: {exc}'
        report['ended_utc'] = utc()

        # 即使读或关闭失败也只取首次命中；未命中则全部属于未同步前缀。
        offset = data.find(START)
        split = len(data) if offset < 0 else offset
        raw = bytes(data[split:])
        report['start_found'] = offset >= 0
        report['raw'] = save(raw_file, raw)
        report['prefix'] = save(prefix_file, data[:split])
        try:
            result = audit_frames.audit(raw)
            report['audit'] = {'passed': True, 'result': result}
        except Exception as exc:
            report['audit'] = {'passed': False, 'error': f'{type(exc).__name__}: {exc}'}
        passed = (report['stop'] == 'length_reached' and len(raw) == SIZE
                  and raw.startswith(START) and report['audit']['passed'])
        report['accepted'] = passed
        json.dump(report, report_file, ensure_ascii=False, indent=2, allow_nan=False)
    print(f'{"PASS" if passed else "FAIL"}: {len(raw)}/{SIZE} 字节，{report_file.name}。{SCOPE}')
    return 0 if passed else 1


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    try:
        sys.exit(capture(*arguments()))
    except (OSError, ImportError) as exc:
        sys.exit(f'FAIL: {exc}')
