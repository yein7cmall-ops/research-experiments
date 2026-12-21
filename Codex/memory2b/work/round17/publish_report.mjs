import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';import assert from 'node:assert/strict';
const dir=path.dirname(fileURLToPath(import.meta.url)),read=k=>fs.readFileSync(path.join(dir,k),'utf8'),data={stats:JSON.parse(read('final_stats.json')),rows:JSON.parse(read('view_records.json'))};
const out=read('audit_view.html').replace('__DATA__',()=>JSON.stringify(data).replaceAll('<','\\u003c')).replace('__SCRIPT__',()=>read('audit_view.js'));
assert(!out.includes('__DATA__'));fs.writeFileSync(path.resolve(dir,'../../outputs/外置记忆验收与错题回查.html'),out);console.log('report',out.length);
