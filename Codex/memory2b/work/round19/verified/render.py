from pathlib import Path
from extract import get
import json
root=Path(__file__).resolve().parent
def render(out):
    x=get(root/'result.json');g={}
    for row in get(root/'v2_results.json')['rows']:
        g.setdefault(row['group'],{})[row['kind']]=row
    a=dict(groups=g,writes={k:v['counts'] for k,v in x['writing'].items()},repeats=[x['counts'] for x in x['repeat']],
           folds=[{k:v['summary'] for k,v in get(root/f'repeat{i}.json')['folds'].items()} for i in range(5)])
    src=(root/'report.html').read_text('utf8')
    text=json.dumps(a,separators=(',',':'),ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e')
    out.write_text(src.replace('__DATA__',text),'utf8')
if __name__=='__main__':render(root/'泛化复核.html')
