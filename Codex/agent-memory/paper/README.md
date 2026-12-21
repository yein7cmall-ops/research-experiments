# 论文材料与复现范围

[英文工作论文](manuscript.pdf) · [腾讯云中文交流简报](tencent-brief.pdf) · [可编辑 LaTeX 主文件](manuscript.tex) · [参考文献核查](../literature/README.md)

[启动 Cube 离线交互演示](demo/index.html)。网页可以单独复制。数字键 1 到 4 切换案例，左右键切换阶段。默认展示回滚后、宿主恢复前的窗口。事件时间来自实测，文字由案例重建并核对日志摘要。演示无需启动 Cube 或联网。

[会议资料包](conference-kit.zip) 包含两页简报、横版总图、[无标注定位与预算曲线](source-tradeoff-zh.png)、交互网页和英文论文。[论文源码包](paper-source.zip) 包含可独立编译的 LaTeX、参考文献和矢量图。两个压缩包内各有文件校验表。工作区另存 [结果与交付文件摘要](evidence-sha256.json)。

本稿保留未署名的研究草稿标识。未添加作者、单位、邮箱、基金信息或会议录用标识。没有上传论文、原始记录、模型输出或密钥。

12 月 13 日版增加两项附录。附录 A 对比九种无标注来源定位、逐请求相同删除数量的控制，以及在完整标注下可达到的上限。附录 B 比较用户替换命令的写回方式，分别记录旧值在活动历史、前五输入和最终回答中出现的次数。[来源实验](../independent_v2/localize/README.md) · [替换实验](../independent_v2/replacement/README.md)

## 结果可以怎样表述

- **检索一致性**。整段撤回时，直接依赖检查会遗漏由集合统计量触发的变化。以发生变化的输入为分母，混合检索在 470 条历史上为 374/2,724。以全部撤回为分母是 374/22,419。各检索策略单独和自身的全量重建对照。[四种阅读预算](../RANK_SENSITIVITY.md)
- **选择性遗忘**。Bemula 的最小损失方案在已有标注上切断目标的全部已知支持。文本匹配、依赖标注、回答是否泄露和存储介质擦除具有不同的证据要求。[划分、标注和对照](../independent_v2/README.md)
- **计算开销**。分别计量 CPU 检索耗时、编码器输入、解码器实际处理位置和完整生成用量。办公编辑的选择性修复与完整缓存消耗相同的模型 token。72 道补回题的逐 token 前缀复用比完整回答缓存少处理 65.23% 的位置，比 16 token 分块少 1.39%。[办公缓存对照](../retraction/cache_indexed/summary.json) · [模型前缀实验](../PREFIX_RESULTS.md)
- **组件与沙盒**。Graphiti 是实测的开源组件。Letta 采用有限的核心块策略，Mem0 使用显式写入和稠密检索。不能推断三款完整产品的总体排名。Cube 是回滚和恢复的执行环境，单列 21 次启动尝试及 4 个完成案例。[适用边界](../COMPONENT_UPDATES.md)
- **作者评分器**。本机实际运行了 [FactConsolidation 子串匹配](../literature/factconsolidation/README.md) 和 [StaleBench 检索评分](../literature/stalebench/README.md)。[LongMemEval](../official/README.md) 的 500 个已保存答案只有本机代理分数。确认正式评测配置之前，Zep 云服务和外部裁判均不发起请求。

## 复现和编译

主实验在项目的 [复现说明](../RETRACTION_RUN.md) 中。以下命令从包含 `work` 和 `outputs` 的项目根目录运行。编译英语论文只依赖本目录中的 TeX、BibTeX 和三张矢量图。使用 Tectonic，首次运行若缺少 TeX 宏包会补齐缓存。已有本地缓存可复用。

```powershell
$paper = (Resolve-Path outputs/agent_memory_experiment/paper).Path
$cache = (New-Item -ItemType Directory -Force -Path work/paper/tex-cache).FullName
$env:TECTONIC_CACHE_DIR = $cache
$env:LOCALAPPDATA = $cache
$env:TMP = $cache
$env:TEMP = $cache
tectonic -X compile "$paper/manuscript.tex"
```

图表的 PDF 文件已包含在目录中。若要从数据重绘，使用安装 ReportLab 4.4.9 的 Python 3.12 运行 [figures.py](figures.py)。中文简报的生成脚本为 [brief.py](brief.py)，需本机 Windows 微软雅黑字体文件。二者从上一级实验目录读取结果。重绘后重新编译英文论文。

重绘中文总图使用 [summary_figure.py](summary_figure.py)。以 Poppler 的 `pdftoppm -png -scale-to 2000 -singlefile results-zh.pdf results-zh` 命令导出便于投影的图片。用 [package.py](package.py) 从当前目录重新生成两份压缩包，用 [check_release.py](check_release.py) 复核相对链接、各组汇总、压缩包内容和 PDF 文本，后者依赖 pypdf。重新打包会更新校验表。只核对原有交付时，仅运行检查脚本。

## 数据与发布

[研究报告](../research_report.md) 链接逐项原始证据。本机记录包含可逆的输入 token、公开语料文本、原始生成与样例的历史状态。发布论文时需要按各数据集条款另选可分发内容。单独分享 PDF 或论文源文件不需要提供原始日志。本文使用内部冻结方案和事后探索，未做外部预注册，未按特定期刊或会议模板排版。
