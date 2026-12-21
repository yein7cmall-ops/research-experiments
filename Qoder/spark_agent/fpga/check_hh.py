"""只读核对 hh_latency.v 与独立 HH 公式，不生成硬件运行时文件。"""

import re
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROM = HERE / 'hh_latency.v'
REFERENCE = HERE.parent / 'neuro' / 'check_soma.py'
CURRENTS = range(41)
NO_SPIKE = 241


def check(source: str) -> None:
    # 只接受本 ROM 的组合结构，避免忽略未识别的分支或额外赋值。
    lines = [line.partition('//')[0].strip() for line in source.splitlines()]
    lines = [line for line in lines if line]
    if lines[:3] != [
        'module hh_latency(input wire [5:0] drive, output reg [7:0] latency);',
        'always @* begin',
        'case (drive)',
    ] or lines[-3:] != ['endcase', 'end', 'endmodule']:
        raise ValueError('ROM 接口或组合逻辑结构不符')

    table = {}
    for line in lines[3:-3]:
        match = re.fullmatch(r"(?:6'd([0-9]+)|default)\s*:\s*latency\s*=\s*8'd([0-9]+)\s*;", line)
        if not match:
            raise ValueError(f'无法识别的 case 项: {line}')
        address, value = match.groups()
        key = int(address) if address is not None else 'default'
        if key in table:
            raise ValueError(f'重复项: {key}')
        table[key] = int(value)

    if 'default' not in table:
        raise ValueError('缺少 default')
    default = table.pop('default')
    missing = set(CURRENTS) - table.keys()
    extra = table.keys() - set(CURRENTS)
    if missing or extra:
        raise ValueError(f'缺漏: {sorted(missing)}, 多余: {sorted(extra)}')

    hh_first = runpy.run_path(str(REFERENCE))['hh_first']
    for i in range(64):
        expected = hh_first(i) if i in CURRENTS else NO_SPIKE
        actual = table.get(i, default)
        if actual != expected:
            raise ValueError(f'I={i}: ROM={actual}, 期望={expected}')


if __name__ == '__main__':
    try:
        check(ROM.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise SystemExit(f'FAIL: {exc}') from exc
    print('PASS: 41/41 HH entries, no missing or duplicate keys; 23/23 invalid inputs return 241.')
