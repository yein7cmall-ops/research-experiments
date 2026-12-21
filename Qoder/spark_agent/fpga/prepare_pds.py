"""Create an isolated PDS source drop, not a bitstream. Never program a device.
No guessed .fdc, pinout, part or license file is imported. Rebuilding is idempotent.
"""
from pathlib import Path
from hashlib import sha256
import json
import re
import sys

ROOT = Path(__file__).resolve().parent
SOURCES = ('hh_latency.v', 'neural_core.v', 'agent_world.v', 'agent_pair.v', 'trace_uart.v', 'spark_top.v')
MODULES = ['hh_latency', 'neural_core', 'agent_world', 'agent_lane', 'agent_pair', 'trace_uart', 'spark_top']


def require(cond, msg):
    if not cond:
        raise ValueError(msg)


def content():
    parts = []
    hashes = {}
    for name in SOURCES:
        raw = (ROOT / name).read_bytes()
        hashes[name] = sha256(raw).hexdigest()
        source = raw.decode('ascii').replace('\r\n', '\n')
        # The design sources are ASCII. Collate timescales before the first module.
        source = re.sub(r'(?m)^`timescale 1ns/1ps\s*$', '', source)
        parts.append('// SOURCE: ' + name + '\n' + source.strip() + '\n')
    unit = '`timescale 1ns/1ps\n`default_nettype none\n' + '\n'.join(parts) + '`default_nettype wire\n'
    logic = re.sub(r'//[^\n]*', '', unit)
    require(re.findall(r'\bmodule\s+(\w+)', logic) == MODULES, 'Design unit mismatch')
    require(len(re.findall(r'\bendmodule\b', logic)) == len(MODULES), 'Incomplete source')
    require(not re.search(r'\b(initial|force|release|import|tb_\w+)\b|\$(?:readmem|fopen|display|finish|fatal)|#\s*[0-9]', logic), 'Non-design content')
    require('input wire clk, input wire reset_n, output wire uart_tx' in logic, 'Interface drift')
    stack = []
    pairs = {'(':')','[':']','{':'}'}
    for c in logic:
        if c in pairs:
            stack.append(pairs[c])
        if c in pairs.values():
            require(stack and stack.pop()==c, 'Bracket imbalance')
    require(not stack, 'Unclosed delimiter')
    data = unit.encode('ascii')
    meta = {'classification':'SOURCE_ONLY_NOT_A_BITSTREAM','top':'spark_top',
            'rtl_sha256':sha256(data).hexdigest(),'inputs':hashes,'modules':MODULES,
            'pins_required':['clk','reset_n','uart_tx'], 'constraints_included':False,
            'must_confirm':['actual board and package','oscillator frequency (default 50 MHz is unverified)',
                            'pin locations and bank voltages','synthesis, timing and pin report',
                            'temporary SRAM target only; no flash, no eFuse'],
            'integrity_only':'This manifest is not a compilation or board result.'}
    return data, meta


def main():
    data, meta = content()
    out = ROOT / ('pds_src_' + meta['rtl_sha256'][:12])
    files={'spark_top.v':data, 'source.json':(json.dumps(meta,indent=2)+'\n').encode('ascii')}
    if not out.exists() and '--check' not in sys.argv:
        out.mkdir()
        for name, payload in files.items():
            with (out/name).open('xb') as handle:
                handle.write(payload)
    for name, payload in files.items():
        require((out/name).read_bytes()==payload, 'Changed output: '+name)
    print('PDS INPUT ONLY (no constraints, not compiled)',out.name,len(data),meta['rtl_sha256'])


if __name__=='__main__':
    main()
