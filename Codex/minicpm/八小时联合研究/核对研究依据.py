"""在项目目录内运行。核对新报告的证据版本，发生变化时输出需要复核的材料。无网络调用或外部写入。"""
import sys
from pathlib import Path
PROJECT=Path(__file__).resolve().parents[2]
sys.dont_write_bytecode=True
sys.path.insert(0,str(PROJECT/'work/day8'))
from current_claims import main
if __name__=='__main__':
    if not __debug__:raise RuntimeError('请使用正常 Python 模式，保留核验断言。')
    if len(sys.argv)>1:raise SystemExit('本入口只读核验，不接受额外参数。')
    main()

