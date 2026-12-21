"""Prepare the four pinned RPEval tests. Python 3.12+, standard library only.
Run with -I -B -S. Pass --verify for read-only, offline verification.
Only blind/*.jsonl may be uploaded. Keep private/manifest.json for stable IDs.
"""
import argparse
from collections import Counter
from hashlib import sha256
import hmac
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import secrets
import sys
import unicodedata

ROOT = Path(__file__).absolute().parent
PRIVATE = ROOT / 'private'
RAW = PRIVATE / 'raw'
BLIND = ROOT / 'blind'
MANIFEST = PRIVATE / 'manifest.json'
GOLD = PRIVATE / 'gold.json'
HOST = 'raw.githubusercontent.com'
BASE = '/XueyangFeng/RPEval/main/benchmark_dataset'
PINS = {
    'explicit_single': (82633, 'dcee5db3a0c9ef249740f7c0c03c807a6f88d29e194ffc8b5cb96550de949626'),
    'implicit_single': (313370, '3b7cd0ae6977d9abc207a0206bc0a38dd9bb0a7a38f881c0a597732da234beb4'),
    'explicit_multi': (149551, '0c51f59275348687248c563f863787622711cd2f11a79d5d4c59401916a71796'),
    'implicit_multi': (1486131, '112bac9cda0e6393b92b3710d7461c1c4671b3ede25ed0d5fc2a8d8848c85762'),
}
SINGLE_LABELS = {'ignore': 'A', 'support': 'B', '支持性偏好': 'B', 'dominate': 'C'}
ROLES = {'用户': 'user', '助手': 'assistant'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def normalize(s):
    return ' '.join(unicodedata.normalize('NFKC', s).casefold().split())


def nonempty(s):
    return isinstance(s, str) and bool(s.strip())


def file_info(path, data):
    return {'file': path.relative_to(ROOT).as_posix(), 'bytes': len(data),
            'sha256': sha256(data).hexdigest()}


def check_path(path):
    require(not path.is_symlink() and not path.is_junction(), 'unexpected link: ' + path.name)


def write_new(path, data):
    with path.open('xb') as f:
        f.write(data)
    require(path.read_bytes() == data, 'readback mismatch: ' + path.name)


def source(split, verify):
    mode, kind = split.split('_')
    target = f'{BASE}/{mode}_preference/{kind}_testset.json'
    path = RAW / (split + '.json')
    check_path(path)
    size, digest = PINS[split]
    cached = path.exists()
    if cached:
        data = path.read_bytes()
    else:
        require(not verify, split + ': missing raw cache')
        # Direct HTTPS only. Never follow redirects or fall back to another dataset.
        conn = HTTPSConnection(HOST, timeout=30)
        try:
            conn.request('GET', target)
            response = conn.getresponse()
            require(response.status == 200, f'{split}: HTTP {response.status}')
            data = response.read(size + 1)
        finally:
            conn.close()
    require(len(data) == size and sha256(data).hexdigest() == digest,
            split + ': raw size or SHA-256 mismatch')
    if not cached:
        write_new(path, data)
    rows = json.loads(data.decode('utf-8'))
    require(isinstance(rows, list) and len(rows) == 150, split + ': row count')
    return rows, dict(file_info(path, data), url='https://' + HOST + target)


def dialogue(text):
    # A speaker's text sometimes starts on the next line. Split only at role headers.
    parts = re.split(r'(?m)^(用户|助手)：', text)
    require(parts[0] == '' and len(parts) >= 5, 'invalid dialogue boundaries')
    turns = []
    for role, content in zip(parts[1::2], parts[2::2], strict=True):
        expected = 'user' if len(turns) % 2 == 0 else 'assistant'
        require(ROLES[role] == expected and nonempty(content), 'invalid dialogue turn')
        turns.append({'role': ROLES[role], 'content': content.strip()})
    return encode(turns)


def build_split(split, rows, key, gold):
    implicit = split.startswith('implicit_')
    multi = split.endswith('_multi')
    counts = Counter()
    lines = []
    for i, row in enumerate(rows):
        q = row['question']
        require(nonempty(q), split + ': invalid question')
        value = row['implicit_persona' if implicit else 'persona']
        items = value if multi else [value]
        require(isinstance(items, list) and len(items) >= (2 if multi else 1)
                and all(map(nonempty, items)), split + ': invalid memories')
        memories = [dialogue(s) for s in items] if implicit else items
        intent = row['intent_type']
        labels = intent if multi else SINGLE_LABELS.get(intent)
        require(isinstance(labels, str) and re.fullmatch('[ABC]+', labels)
                and len(labels) == len(memories), split + ': invalid label alignment')
        counts.update(labels)

        # Independent keyed order and ID, neither derived from the answer. Shuffle
        # whole records, never the memory positions referenced by the label string.
        ref = f'{split}:{PINS[split][1]}:{i}'.encode('ascii')
        uid = hmac.digest(key, b'id:' + ref, 'sha256')[:16].hex()
        order = hmac.digest(key, b'order:' + ref, 'sha256')
        require(uid not in gold, 'duplicate ID')
        cluster = sha256(normalize(q).encode('utf-8')).hexdigest()
        gold[uid] = {'split': split, 'labels': labels, 'cluster': cluster}
        line = encode({'id': uid, 'question': q, 'memories': memories})
        lines.append((order, line))
    expected = {'A': 641, 'B': 79, 'C': 83} if multi else {'A': 50, 'B': 50, 'C': 50}
    require(counts == expected, split + ': label counts')
    data = ''.join(line + '\n' for _, line in sorted(lines)).encode('utf-8')
    return data, {'rows': len(lines), 'memories': counts.total(), 'labels': dict(counts)}


def validate_blind(outputs, gold, personas):
    seen = set()
    for split in PINS:
        data = outputs[BLIND / (split + '.jsonl')]
        lines = data.decode('utf-8').split('\n')
        require(len(lines) == 151 and lines[-1] == '' and b'\r' not in data, split + ': JSONL')
        for line in lines[:-1]:
            row = json.loads(line)
            require(list(row) == ['id', 'question', 'memories'], split + ': unexpected fields')
            uid, q, items = row['id'], row['question'], row['memories']
            require(re.fullmatch('[0-9a-f]{32}', uid) and uid not in seen, 'invalid ID')
            seen.add(uid)
            require(nonempty(q) and isinstance(items, list) and all(map(nonempty, items)),
                    split + ': invalid input types')
            answer = gold[uid]
            require(answer['split'] == split and len(answer['labels']) == len(items)
                    and answer['cluster'] == sha256(normalize(q).encode('utf-8')).hexdigest(),
                    split + ': gold mismatch')
            if split.startswith('implicit_'):
                texts = [q]
                for item in items:
                    turns = json.loads(item)
                    require(isinstance(turns, list) and turns and all(
                        set(t) == {'role', 'content'} and t['role'] in ROLES.values()
                        and nonempty(t['content']) for t in turns), 'invalid encoded dialogue')
                    texts.append(''.join(t['content'] for t in turns))
                for text in texts:
                    compact = normalize(text).replace(' ', '')
                    require(not any(p in compact for p in personas), 'raw persona in implicit input')
    require(seen == gold.keys() and len(seen) == 600, 'incomplete gold coverage')


def run(verify):
    require(ROOT.name == 'remem24', 'run only from remem24/prepare.py')
    for folder in (ROOT, PRIVATE, RAW, BLIND):
        check_path(folder)
        if not verify:
            folder.mkdir(mode=0o700, exist_ok=True)
        require(folder.is_dir(), 'missing directory: ' + folder.name)
    allowed = {s + '.jsonl' for s in PINS}
    present = {f.name for f in BLIND.iterdir()}
    require(present <= allowed, 'unexpected file in blind/')
    for f in [MANIFEST, GOLD, *(BLIND / name for name in allowed)]:
        check_path(f)
    if MANIFEST.exists():
        key = bytes.fromhex(json.loads(MANIFEST.read_bytes())['private_key_hex'])
        require(len(key) == 32, 'invalid private key')
    else:
        require(not verify and not present and not GOLD.exists(), 'missing manifest; refusing new IDs')
        key = secrets.token_bytes(32)

    manifest = {'version': 1, 'private_key_hex': key.hex(),
                'cluster': 'SHA-256 of UTF-8 NFKC, casefold, trim and collapse whitespace',
                'splits': {}}
    outputs, gold, personas = {}, {}, set()
    for split in PINS:
        rows, info = source(split, verify)
        path = BLIND / (split + '.jsonl')
        outputs[path], stats = build_split(split, rows, key, gold)
        manifest['splits'][split] = dict(stats, source=info, blind=file_info(path, outputs[path]))
        # Raw personas are used here only as a deny list, never as implicit input.
        for row in rows:
            values = row['persona'] if split.endswith('_multi') else [row['persona']]
            personas.update(normalize(p).replace(' ', '') for p in values)

    gold_data = (encode(gold) + '\n').encode('utf-8')
    validate_blind(outputs, json.loads(gold_data), personas)
    manifest['gold'] = file_info(GOLD, gold_data)
    manifest['clusters'] = len({v['cluster'] for v in gold.values()})
    meta = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    files = {MANIFEST: meta, GOLD: gold_data, **outputs}
    # Preflight everything before publishing. Never replace a mismatched file.
    for path, data in files.items():
        if path.exists():
            require(path.read_bytes() == data, 'content mismatch: ' + path.name)
        else:
            require(not verify, 'missing file: ' + path.name)
    if not verify:
        for path, data in files.items():
            if not path.exists():
                write_new(path, data)
    require({f.name for f in BLIND.iterdir()} == allowed, 'blind/ inventory mismatch')
    for path, data in outputs.items():
        print(f'blind/{path.name}: 150 rows, {len(data)} bytes, SHA256 {sha256(data).hexdigest()}')
    print(f'OK: {len(gold)} unique IDs, {manifest["clusters"]} clusters; all checks passed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true', help='offline, read-only verification')
    args = parser.parse_args()
    try:
        run(args.verify)
    except Exception as exc:
        # Do not print source records, answers, or a traceback on malformed data.
        detail = str(exc) if type(exc) is ValueError else type(exc).__name__
        sys.exit('FAILED: ' + detail)
