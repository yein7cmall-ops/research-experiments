"""Embed the validated tensor recording, not a separate browser simulation."""
import json,gzip,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent

def render(source):
    raw=gzip.decompress(source)
    data=json.loads(raw);m=data['summary'];cells=m['width']*m['height']
    assert m['version']=='S-001/2D' and m['steps']==len(data['log'])==len(data['board'])
    for rows,boards in zip(data['log'],data['board']):
        assert len(rows)==len(boards)==len(data['arms'])
        assert all(len(b)==2+7*cells for b in boards)
        assert all(len(row)==len(data['fields']) for branch in rows for row in branch)
    page=(R/'screen.html').read_text(encoding='utf8')
    return page.replace('__DATA__',raw.decode().replace('<','\\u003c')).replace('__DIGEST__',hashlib.sha256(source).hexdigest()).encode()

if __name__=='__main__':
    html=render((R/'episode.json.gz').read_bytes())
    (R/'S-001.html').write_bytes(html)
    print('S-001 2D',len(html))
