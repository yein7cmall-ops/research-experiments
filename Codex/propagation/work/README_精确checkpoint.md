# Qwen3.5 4B 无损 checkpoint 审计

代码与 arXiv:2609.06872 v3 原始审计代码配合运行。把压缩包解开至本项目的 `work`，使源码与 `delta-attention-record-omission/` 同级。作者代码固定在提交 `fda16ca584af3b86f1a10be881fc0a085f1d6e4d`，Qwen 权重固定在 revision `57370f0ea82c3cca33558a95212e032c344e5fd5`。本项目中的模型位于 `work/qwen35-4b-v3`。 [v3 实验仓库](https://github.com/vishrmsh/delta-attention-record-omission/tree/fda16ca584af3b86f1a10be881fc0a085f1d6e4d)

环境为 CUDA PyTorch、Transformers 5.12.1、Triton 与 LZ4。本机使用 Python 3.12、`triton-windows==3.7.1.post27`，Transformers、Accelerate 与 LZ4 的本地依赖位于 `work/qwen_deps`。复现实测时从项目根目录运行，按环境设置 Python 命令。

```powershell
$env:PYTHONPATH = (Resolve-Path work/qwen_deps).Path
$env:HF_HUB_OFFLINE = '1'
python work/astra_qwen_audit.py --model work/qwen35-4b-v3 --repeat 1 --phase-repeat 3 --output work/qwen_gpu_repro.json
python work/summarize_qwen_exact_audit.py work/qwen_gpu_repro.json
python work/audit_qwen_maintenance.py --model work/qwen35-4b-v3 --output work/qwen_maintenance_repro.json
```

GPU 编码路径适用于已初始化的同一缓存链上、布局匹配的 BF16 recurrent 和卷积字段。每次恢复使用同一条历史的 attention KV 前缀，并按 v3 的原始分段和算术执行幸存后缀。在同一缓存上串行执行时，检查点的生命周期与该缓存的存活历史一致。

原始作者仓库、模型权重和数据仍由原来源提供。压缩包只包含本次实验的新增代码。
