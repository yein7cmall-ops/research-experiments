# memory2b · 本地外置记忆

## 命令行接入

在本目录执行 `py -3.12 -X utf8 -B -m memory2b`，或从任意目录调用这里的 `启动记忆程序.cmd`。默认通过标准输入和标准输出收发 UTF-8 JSONL，每行一个请求和一个结果。读到输入结束后退出。无需浏览器、HTTP 服务或常驻后台进程。

以下 PowerShell 示例只使用进程内临时库，退出即清空。正式使用时可通过 `--db` 指定持久化文件。

~~~powershell
@(
  '{"op":"health"}'
  '{"op":"permission","scope":"示例","enabled":true}'
  '{"op":"remember","scope":"示例","key":"输出格式","value":"JSONL"}'
  '{"op":"context","scope":"示例","keys":["输出格式"]}'
) | & .\启动记忆程序.cmd --db :memory:
~~~

新空间默认只读。只有得到授权的宿主才能开启写入并用 `remember` 保存确认过的事实。模型推测通过 `propose` 提交。读取指定字段用 `context`，查版本和来源用 `explain`。本机模型按需加载，读取已保存字段不需要推理。原有浏览器预览保留为显式参数 `--web`。

**运行自检.cmd** 用临时数据库、固定的测试分数检查程序，不需要显卡。**运行真实2B演示.cmd** 会实际加载权重，测试误写拦截、授权失效、保存、重启、撤回与问答，演示结束后清理临时库。

## 本机文件与环境

- 手动指定 `--web` 时页面只监听 127.0.0.1 的临时端口。在程序目录运行时，数据库默认为 `data/memory.sqlite3`。通过安装包运行时，默认为当前目录下的 `data/memory.sqlite3`。用 `--db` 或 `MEMORY2B_DB` 指定其他路径。迁移数据库前先退出程序。
- 数据文件是未加密的普通 SQLite。空间用于逻辑分区，不提供多用户身份认证。只在可信的当前用户环境中使用。撤回与清除针对程序可用数据，不保证底层磁盘、日志、历史副本不可恢复。请勿把创建后的 data 目录当作程序文件转发。
- 随包带有本项目的 `contrast_1214.npz` 和本机校准参数。数 GB 的原始 2B 权重不重复打包。先找 `MINICPM2B_DIR`，再找程序旁边的 `models/MiniCPM5-2B`，或用户 WorkBuddy 的既有模型目录。使用 `--model-dir` 可明确指定。模型、分词器和适配器均会检查指纹，加载时不联网。
- 已验收环境为 Windows、Python 3.12、PyTorch 2.12.0.dev20260408+cu128、Transformers 5.6.2、NumPy 2.4.4、Accelerate 1.16.0、safetensors 0.7.0。程序调用已有环境，不会自动安装包。可用 `MEMORY2B_PYTHON` 指向 Python 可执行文件。纯存储与接收外部三分类分数仅需 Python 标准库。
- 通过 `python -X utf8 -m memory2b --device cpu` 可以指定 CPU。实测数据来自 CUDA / BF16。CPU 路径使用 FP32，速度和临界分数可能不同。没有在本机 CPU 上做全量验证。

## 集成方式一 · 让程序直接加载 2B

```python
from memory2b import Memory, MiniCPM

reader = MiniCPM()    # 首次推理时加载，整个进程复用
with Memory("my_project.sqlite3", reader) as db:
    space = "account-7/project-A"
    # 这一行只放在受信任的授权操作中。日常请求不要反复授予权限。
    db.set_permission(space, True)

    decision = db.propose(
        space, "outing.bag", "带笔记本电脑",
        {"target": "橙色背包", "other": "灰色背包",
         "claim": "橙色背包能放下这台笔记本电脑。",
         "sentences": ["我试了试，橙色背包能装下我的平板电脑。",
                       "灰色背包放不下这台笔记本电脑。"]},
        request_id="trip-2026-01", auto_commit=False
    )
    print(decision)
```

`WRITE` 是通过复核的预览。宿主确认后用 `db.commit(space, ticket)` 写入。只有宿主事先指定 `auto_commit=True` 时，通过的候选才直接进入该本地库，成功返回 `COMMITTED`。显式取消用 `db.cancel(space, ticket)`。没有授权则返回 `DEFER`。来源标记为示例、文档或模型输出时返回 `IGNORE`。已过期、被替换、已执行或跨空间的请求不能再次提交。

`ASK` 表示需要追问。宿主将用户明确回复映射为 `db.answer(space, ticket, "T")`、`"F"` 或 `"U"`，分别表示条件成立、不成立或仍未知。如果需要覆盖已有值，须同时提供 `confirm_replace=True`。答复默认只产生预览，若要保存，再提交或明确传入 `auto_commit=True`。若返回 `requires_resubmit`，请补充证据并使用新的请求编号。不要把模型自己的回答当成用户确认。

条件成立才写入是默认行为。若原业务规定条件不成立才写入，显式传入 `write_when="F"`。目标字段和要写的值来自宿主，界面中的“候选值”是条件满足后要执行的指定内容。若是从原文抽出来的新事实，使用 `origin="extract"`。此时仅支持原文可定位的文本值，它还必须出现在命题及包含目标的事实句中。值匹配不保证语义正确。

## 集成方式二 · 复用已加载的项目模型

```python
from memory2b import Memory, from_readout
from memory2b.existing import propose_schedule

# old_reader 是原研究项目已有的 Readout(arm="contrast_1214") 实例
# parse 使用旧项目的 value.parse，lines 是按时间顺序排列的用户消息
db = Memory("my_project.sqlite3", from_readout(old_reader))
# 宿主先确认该空间有实际写权限。双语别名目录由宿主提供。
out = propose_schedule(db, space, lines, aliases, parse, request_id=event_id)
```

若已有自己的推理封装，可构造 `Memory(path, reader=callable)`。回调只接收 `target, other, claim, sentences, lang`，返回 `{"scores":[支持分, 反驳分, 证据不足分], "tokens":输入量}`。分数是未归一化 logits。支持判定、置信差和额外校准均按本项目三分类头验证过。其他模型的分数需要重新校准。若一个调用只返回生成文本，不能直接把文本当作这三个分数。

只需要写入前的复核时，用 `assess(q, reader)`。如果上游已经拿到首轮分数，使用 `assess(q, reader, initial=result)`，只有在需要第二次核对时才调用 reader。`decide(q, result)` 只做单次分数上的本地检查，不包含第二次读目标句。存储层和历史接口不依赖全局 Python 路径。

## 从旧记忆得出新结论

```python
db.remember(space, "notice.west", "西馆明确接受预约。")
db.remember(space, "notice.east", "东馆不接受预约。")
out = db.from_memory(
    space, "booking.status", "可以预约",
    sources=["notice.west", "notice.east"],
    target="西馆", other="东馆", claim="西馆接受预约",
    separate_records=True, request_id="booking-01", auto_commit=True
)
print(db.context(space, ["booking.status"], max_bytes=1024))
db.remember(space, "notice.west", "西馆的规定还未公布。")
assert db.get(space, "booking.status") is None
```

上面使用 `remember` 保存受信任的直接事实。不要把网页、模型生成内容或尚未核实的摘要传给这个直写接口。应用必须明确区分当前指令、引用内容和历史记录。

只有当证据原本就是相互独立的事实记录时，才能启用 `separate_records=True`。程序尝试保留唯一目标的事实，遇到主体不清、代称或跨句关系时回到完整上下文。该模式会把缺资料的情况先转成追问。双语别名可用 `aliases=[["西馆", "West Hall"], ["东馆", "East Hall"]]` 提供，第一组属于目标，第二组属于另一对象。别名冲突时要重新提交。来源记录发生变化时，只让依赖的候选和派生版本失效。普通 `propose` 接收原文快照，后续原文改变时宿主须先调用 `invalidate(scope, key)` 或提交新请求。

`context` 只返回指定字段的有效版本，按顺序计入 UTF-8 字节预算，超限的整项跳过，列在 skipped 中。`db.chat(space, keys, message)` 仅调用内置本机原版 2B 作答，临时停用针对判别任务的 LoRA，回答结束后恢复。生成文本不会自行写入。通过外部回调接入时，可自行把 `context` 结果传给宿主生成器。

## 权限、更正和并发

- 校验和写入之间用数据库事务核对权限版本、字段版本、证据版本和有效期。单次请求默认 15 分钟有效。同一编号不能绑定另一份内容。再次发送完全相同的请求不会重复写入。权限撤销后，即使再次开启，旧候选也不能复活。
- `remember` 和 `propose` 支持 `expected_version`。传入当前记录版本保护并发更新，传空字符串要求该字段尚不存在。若不传版本，普通候选覆盖冲突会先转为追问。直接 `remember` 属于明确更正，仍建议携带版本。
- `withdraw(scope, key, version)` 只撤回指定版本。若撤回的是当前版本，恢复前一有效版本。`forget` 清空该字段的版本。若某项是从已失效证据推导出来的，它会失效而不会擅自恢复更早结论。
- `history` 显示操作类型和原因，不会自动加入问答。宿主应负责用户身份鉴别和项目隔离。绝不能把生成的 JSON 或引用的脚本原样送入有授权能力的命令入口。

## 通过标准输入接入其他语言

执行 `python -X utf8 -B -m memory2b --db memory.sqlite3`，一行发送一个 JSON 请求，一行读取一个返回值。整个进程复用同一模型。样例在 `examples.jsonl`，演示时可把数据库换成 `:memory:`。界面和 JSONL 是同一套引擎。Windows 下可运行以下示例。

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Get-Content -Encoding utf8 examples.jsonl | py -3.12 -X utf8 -B -m memory2b --db :memory:
```

常用操作包括 permission、remember、get、propose、from_memory、status、answer、commit、cancel、invalidate、withdraw、forget、context、chat、snapshot、history、explain。仅对宿主提供结构化指令入口，程序不会自动监听其他应用或聊天窗口。

## 适用范围

本机验收报告在程序目录旁的“外置记忆验收与错题回查.html”。Python 安装包和源码包可独立使用。没有在真实用户的长期自由对话上做外部评测。接口需要宿主提供可信的写入目标与请求来源。模型读到的谐音、代词、否定、相邻属性仍可能判错。建议继续以预览为默认值，特别是涉及覆盖已有记忆时。
