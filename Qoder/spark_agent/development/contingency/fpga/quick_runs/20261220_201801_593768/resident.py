"""CX3 resident sessions. No board access here: quick.py owns the guarded UART.

new 811001 4 gain=1        Start from birth and present 4 x 128 observations.
more 4 gain=0              Same life, next 512 observations; change only gain.
more 8 gain=1              Finish this life (16 pages). No automatic rewind.
new 821001 1 attempts=1    New life, defaults except the named settings.
stop                       Close the session and restore the original board.

Settings: gain=0/1/2 (off/normal/double, after truncation), confidence=1..8
(minimum distance from 8), attempts=1..3, cooldown=0..3 visits. Reducing the
limit does not erase pending goals; it applies at the next outcome. A running
cooldown is unchanged until the next goal ends. Never sends a target or reward.
"""
import json
import queue
import struct
import sys
import threading
import time
from dataclasses import dataclass

SEEDS = (811001, 821001)
PAGE, RESPONSE = 561, 768
FIELDS = {'gain': (0, 2), 'confidence': (1, 8), 'attempts': (1, 3), 'cooldown': (0, 3)}
DEFAULT = bytes([1, 2, 3, 3])
READ = (b'\x18CFG1').ljust(PAGE, b'\0')
MAX_GROUPS, MAX_PAGES = 32, 128


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


@dataclass(frozen=True)
class Group:
    seed: int
    start: int
    count: int
    settings: bytes

    @property
    def params(self):
        return dict(zip(FIELDS, self.settings, strict=True))

    def packets(self, tapes, revision):
        write = b'\x98CFG1' + self.settings + struct.pack('<H', revision)
        yield READ
        yield write.ljust(PAGE, b'\0')
        tape = tapes[SEEDS.index(self.seed)]
        for page in range(self.start, self.start + self.count):
            body = tape[page*PAGE:(page+1)*PAGE]
            require(len(body) == PAGE and body[0] & 0xe7 == int(page == 0), 'not a main-history page')
            yield body
        yield READ


def parse(line, groups):
    tokens = line.split()
    require(len(tokens) >= 2 and len(line) <= 180, 'use new SEED PAGES [key=val] or more PAGES [key=val]')
    if tokens[0] == 'new':
        require(len(tokens) >= 3 and tokens[1] in ('811001', '821001'), 'choose 811001 or 821001')
        seed, start, params = int(tokens[1]), 0, dict(zip(FIELDS, DEFAULT))
        tokens = tokens[2:]
    else:
        require(tokens[0] == 'more' and groups, 'start with new')
        last = groups[-1]
        seed, start, params = last.seed, last.start + last.count, last.params
        tokens = tokens[1:]
    count = int(tokens[0])
    require(1 <= count <= 16 - start, f'{16-start} remaining pages; use new to restart explicitly')
    require(len(groups) < MAX_GROUPS and sum(g.count for g in groups) + count <= MAX_PAGES, 'session limit')
    changed = set()
    for setting in tokens[1:]:
        name, _, val = setting.partition('=')
        require(name in FIELDS and name not in changed and val.isascii() and val.isdecimal(), 'invalid parameter: '+setting)
        lo, hi = FIELDS[name]
        require(lo <= int(val) <= hi, f'{name} must be {lo}..{hi}')
        params[name] = int(val)
        changed.add(name)
    return Group(seed, start, count, bytes(params.values()))


def plan(lines=None):
    # Paired intervention, single-parameter changes, and A/B/A within one life.
    if lines is None:
        lines = [cmd.format(s) for s in SEEDS for cmd in (
            'new {} 4', 'new {} 4 gain=0', 'new {} 1 attempts=1',
            'new {} 1 confidence=8', 'new {} 1 cooldown=0',
            'new {} 4', 'more 4 gain=0', 'more 4 gain=1', 'new {} 4')]
    groups = []
    for line in lines:
        line = line.partition('#')[0].strip()
        if line:
            groups.append(parse(line, groups))
    require(groups, 'empty resident plan')
    return groups


def packets(groups, tapes):
    for i, group in enumerate(groups):
        yield from group.packets(tapes, i)


def state(reply, command, params, revision, births, steps):
    require(len(reply) == RESPONSE and reply[:6] == b'CFG1'+bytes([command, 1]), 'config rejected / wrong firmware')
    require(reply[6:10] == params and struct.unpack_from('<HIH', reply, 10) == (revision, steps, births),
            'settings, revision, step or birth counter mismatch')
    require(not any(reply[36:]), 'unexpected CFG1 padding')
    return reply[12:36]


def stats(group, pages, output):
    attempts = hits = retries = controlled = 0
    steps = 0
    for p, request in enumerate(pages):
        live = request[0] >> 3 & 3
        for j in range(128):
            k = p*RESPONSE + j*6
            x, y, mask, bits, gain, alt = output[k:k+6]
            port, attempt = x & 3, x >> 6
            require(port < 3 and gain <= 112 and alt <= 15 and bits & ~mask == 0 and
                    mask.bit_count() == (2 if attempt else 0), 'invalid step')
            # Environment cross-check only; the host does not choose the action.
            random = struct.unpack_from('<I', request, 33 + j*4)[0]
            flicker = request[545+j//8] >> (j%8) & 1
            motor = (x >> 2 & 15) if port == live else random >> 28
            require(y == request[1+2*motor+flicker], 'environment mismatch')
            if group.start == 0:
                require(attempt <= group.settings[2], 'retry limit not enforced')
            steps += 1
            retries += attempt > 1
            if port == live:
                controlled += 1
                if attempt == 1:
                    attempts += 1
                    hits += (y & mask) == bits
    return dict(steps=steps, controlled=controlled, controlledGoals=attempts,
                controlledFirstHits=hits, retriesAllPorts=retries)


def run_group(groups, i, tapes, call, baseline, previous=None):
    """Same validation for simulation, live serial and offline receipt replay."""
    group = groups[i]
    before, write, *pages, after = group.packets(tapes, i)
    # Both full reference tapes are always run first; their last branch has 6 pages.
    prior = groups[i-1] if i else None
    old = prior.settings if prior else DEFAULT
    births = 20 + sum(g.start == 0 for g in groups[:i])
    age = (prior.start + prior.count)*128 if prior else 768
    t = time.perf_counter()
    first = state(call(before), 0x18, old, i, births, age)
    require(previous is None or previous == first, 'state changed between blocks')
    ts = time.perf_counter()
    ack = state(call(write), 0x98, group.settings, i+1, births, age)
    tw = time.perf_counter()
    require(first == ack, 'configuration mutated life state')
    output = b''.join(call(p) for p in pages)
    td = time.perf_counter()
    age = (group.start+group.count)*128
    births += int(group.start == 0)
    last = state(call(after), 0x18, group.settings, i+1, births, age)
    end = time.perf_counter()
    metrics = stats(group, pages, output)
    reference = None
    if not group.start and group.settings in (DEFAULT, b'\0'+DEFAULT[1:]):
        offset = SEEDS.index(group.seed)*72192 + (0 if group.settings == DEFAULT else 16*RESPONSE)
        # The flat arm masks the drive, not the estimate being learned.
        if group.settings == DEFAULT or all(tapes[SEEDS.index(group.seed)][(p+16)*PAGE+1:(p+17)*PAGE] == data[1:] and
                                            tapes[SEEDS.index(group.seed)][(p+16)*PAGE] == data[0] | 2
                                            for p, data in enumerate(pages)):
            require(output == baseline[offset:offset+len(output)], 'default or no-gain reference differs')
            reference = 'main' if group.settings == DEFAULT else 'flat'
    row = dict(seed=group.seed, mode='new' if not group.start else 'more', params=group.params,
               revision=i+1, life=births, start=group.start*128, end=age,
               unchangedOnWrite=True, referenceMatch=reference, **metrics)
    timing = dict(setMs=round(1000*(tw-ts),3), runMs=round(1000*(td-tw),3), blockMs=round(1000*(end-t),3))
    return row, timing, last


def verify(groups, tapes, raw, baseline):
    responses = iter(raw[i:i+RESPONSE] for i in range(0,len(raw),RESPONSE))
    previous, rows = None, []
    for i in range(len(groups)):
        row, _, previous = run_group(groups, i, tapes, lambda _:next(responses), baseline, previous)
        rows.append(row)
    require(next(responses, None) is None, 'extra responses')
    return rows


def commands(stop):
    """A bounded local stdin prompt; EOF, STOP, idle or deadline restores the board."""
    incoming = queue.Queue(maxsize=1)
    def reader():
        for line in sys.stdin:
            incoming.put(line.strip())
            if line.strip() == 'stop':
                return
        incoming.put('stop')
    threading.Thread(target=reader, daemon=True).start()
    print(__doc__, 'LIVE: first command must be new. 120 s idle / 600 s total limit.', flush=True)
    deadline = time.monotonic()+600
    while time.monotonic() < deadline:
        idle = min(deadline, time.monotonic()+120)
        while time.monotonic() < idle and not stop.exists():
            try:
                line = incoming.get(timeout=0.25)
            except queue.Empty:
                continue
            if line == 'stop':
                return
            yield line
            break
        else:
            return
