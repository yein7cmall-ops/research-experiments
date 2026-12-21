import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'product');
for(const [file,args,mode]of [['启动记忆程序.cmd','-m memory2b','cli'],['运行自检.cmd','test_memory.py','demo'],['运行真实2B演示.cmd','demo_live.py','demo']]){
 const code=['@echo off','setlocal','cd /d "%~dp0"','set "PYTHONUTF8=1"','set "PYTHONIOENCODING=utf-8"','set "PYTHONDONTWRITEBYTECODE=1"','set "TRANSFORMERS_OFFLINE=1"','set "HF_HUB_OFFLINE=1"','chcp 65001 >nul','if defined MEMORY2B_PYTHON goto configured','if exist "%LocalAppData%\\Programs\\Python\\Python312\\python.exe" goto local312',
 'py -3.12 -X utf8 -B '+args+' %*','goto done',':local312','"%LocalAppData%\\Programs\\Python\\Python312\\python.exe" -X utf8 -B '+args+' %*','goto done',':configured','"%MEMORY2B_PYTHON%" -X utf8 -B '+args+' %*',':done','set "RESULT=%ERRORLEVEL%"',...(mode==='cli'?[]:['if defined MEMORY2B_NO_PAUSE goto quit','pause',':quit']),'exit /b %RESULT%',''];
 fs.writeFileSync(path.join(root,file),code.join('\r\n'),'ascii');
}
