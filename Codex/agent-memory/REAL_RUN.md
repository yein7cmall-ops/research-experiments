# 复现说明

本目录为实验根目录。PowerShell 中进入本目录运行以下命令。实测使用 Python 3.12.8、PyTorch 2.12.0.dev20260408+cu128、Transformers 5.6.2、bitsandbytes 0.49.2、CubeSandbox SDK 0.9.0、RTX 5070 Ti Laptop GPU。Qwen2.5-7B-Instruct 使用本地已有权重，NF4、BF16 计算、贪心解码。可用 `-Python` 和 `-Model` 指定其他本地路径。当前机器的工作目录包含量化库、SDK、数据和检索模型。迁移时需另备权重与依赖。

## 办公 Agent

```powershell
.\run_live.ps1 -Trials 8
```

每次生成唯一的新目录。先根据项目键检索，再调用模型，校验日期并写入临时草稿，读回确认。更正后重复一次。四种策略共用同一组输入，执行次序按种子打乱。`--strategies` 支持从 Python 入口选择子集。项目草稿只在该次试验中存在，日志保留动作。API 模式使用 `AGENT_MODEL_ENDPOINT`、`AGENT_MODEL_NAME` 和服务需要的 `AGENT_MODEL_API_KEY` 环境变量，执行 `.\run_live.ps1 -Mode api`。模型端点使用兼容 Chat Completions 的接口。

## Cube 实机

本机已通过 WSL2 完成实测。端口、模板和启动命令见 [本地 WSL2 实测记录](CUBE_WSL.md)。

在运行环境中配置 `CUBE_API_URL`、`CUBE_TEMPLATE_ID`，按部署需要配置 `CUBE_API_KEY`、`CUBE_PROXY_NODE_IP` 等 SDK 变量。模板需要能运行 Python `run_code`，并支持完整快照、暂停和恢复。

```powershell
.\run_live.ps1 -Runtime cube -Trials 1
```

一轮创建四个独立实例。每个实例写入状态、创建快照、暂停、重连、确认状态和文件，再追加无关信息。`snapshot_rebuild` 额外回滚并从沙箱文件恢复，其他策略在宿主机更新版本图后把结果写回沙箱并读回。模型在主机侧运行。每次退出均尝试销毁本次实例并删除自建快照。失败时检查 `*.failed` 和资源 ID。对外部系统的邮件补偿仍属于早期模拟。

可选参数 `-Audit <本机可读的日志路径> -PolicyMap <映射文件路径>` 在最后一个实例退出后读取宿主机 CubeEgress JSONL 和由部署侧提供的 JSON 对象 `{"策略ID":"沙箱ID"}`。需在导入前更新映射。匹配按策略、实例和秒级时间窗，去重键为实例、时间、请求 ID 和事件类型。应用只保留事件元数据、HTTP 方法和状态。日志缺席时为 null。导入数为零仅代表没有匹配记录。生命周期事件来自 SDK 调用与 `get_info()` 采样，沙箱外模型调用单独计量。

## 公开数据

```powershell
$p = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
$w = (Resolve-Path ..\..\work).Path
$env:PYTHONPATH = "$w\quant;$w\cube_sdk"
$data = "$w\longmemeval_s_cleaned.json"
$model = 'D:\models\Qwen2.5-7B-Instruct'
$out = Join-Path $w ([guid]::NewGuid().ToString('N'))
& $p -B src/check_integration.py
& $p -B src/retrieval.py --data $data --encoder "$w\bge" --output "$out\longmemeval_s"
& $p -B src/rerank.py --data $data --trace "$out\longmemeval_s\events.jsonl" --model "$w\reranker" --output "$out\rerank"
& $p -B src/read_public.py --data $data --trace "$out\longmemeval_s\events.jsonl" --model $model --output "$out\qwen_updates"
& $p -B src/read_public.py --data $data --trace "$out\longmemeval_s\events.jsonl" --model $model --reader user_history --batch 2 --output "$out\qwen_user_history"
& $p -B src/read_public.py --data $data --trace "$out\rerank\events.jsonl" --model $model --strategy rerank --reader user_history --batch 2 --output "$out\qwen_rerank"
.\run_live.ps1 -Trials 8 -Output "$out\office_qwen"
& $p -B src/audit_results.py --data $data --results $out
```

公开数据文件 SHA-256 为 `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442`。编码器和重排器使用下列固定版本的本地目录。Qwen 的原始本地快照缺少已确认的上游提交号。`src/plot_results.py` 从交付目录读取数据重绘两种格式。

- [LongMemEval 评测协议](https://github.com/xiaowu0162/LongMemEval)
- [LongMemEval-S cleaned 数据](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json)
- [BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a)
- [MiniLM 重排器](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2/tree/233902d25c440f23af6f7d6e94d2946bac0bee0a)
- [CubeSandbox SDK](https://pypi.org/project/cubesandbox/0.9.0/) · [CubeEgress 日志](https://github.com/TencentCloud/CubeSandbox/blob/master/docs/guide/security-proxy.md)
