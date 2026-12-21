"""分析长程 RSI 实验结果 —— 污染累积曲线 + 防护机制归因。

输出：
  1. 每组的 AUROC / R-vs-S / 遗忘准确率随轮次的曲线
  2. 污染指标（带毒率、模板同质化、权重漂移）的累积趋势
  3. 崩溃点检测（性能断崖）
  4. 三组对比的归因分析
  5. 一张 HTML 可视化图表
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "runs")

GROUP_LABEL = {
    "bare": "A 裸 RSI（无防护）",
    "rollback": "B 仅回滚门",
    "full": "C v32 全套四道防线",
}
GROUP_COLOR = {"bare": "#d64545", "rollback": "#e08a2e", "full": "#2f9e6e"}


def load(group: str, seed: int) -> tuple[list[dict], dict] | None:
    d = os.path.join(RUNS, f"{group}-s{seed}")
    p = os.path.join(d, "rounds.jsonl")
    if not os.path.exists(p):
        return None
    rows = [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
    s = os.path.join(d, "summary.json")
    summary = json.load(open(s, encoding="utf-8")) if os.path.exists(s) else {}
    return rows, summary


def detect_collapse(rows: list[dict], key: str = "anchor_src_auroc",
                    drop: float = 0.03, window: int = 5) -> int | None:
    """性能断崖：相对最近 window 轮均值下跌超过 drop 的第一轮。"""
    vals = [(r["round"], r.get(key)) for r in rows if r.get(key) is not None]
    if len(vals) < window + 1:
        return None
    for i in range(window, len(vals)):
        prev = [v for _, v in vals[i - window:i]]
        m = sum(prev) / len(prev)
        if m - vals[i][1] > drop:
            return vals[i][0]
    return None


def smooth(xs: list[float], k: int = 5) -> list[float]:
    out = []
    for i in range(len(xs)):
        w = xs[max(0, i - k + 1): i + 1]
        out.append(sum(w) / len(w))
    return out


def analyze(seed: int):
    data = {}
    for g in GROUP_LABEL:
        r = load(g, seed)
        if r:
            data[g] = r
    if not data:
        print("没有任何实验结果，先跑 run_experiment.py")
        return None

    print("=" * 78)
    print("长程 RSI 防污染实验 —— 结果分析")
    print("=" * 78)

    report = {"seed": seed, "groups": {}}

    for g, (rows, summ) in data.items():
        rounds = [r["round"] for r in rows]
        au = [r.get("anchor_src_auroc") for r in rows]
        rs = [r.get("anchor_R_vs_S_auroc") for r in rows]
        fc = [r.get("anchor_forget_correct") for r in rows]
        pr = [r.get("poison_rate", 0) for r in rows]
        to = [r.get("template_overlap", 0) for r in rows]
        dr = [r.get("anchor_drift_l2", 0) for r in rows]
        rb = [r.get("rolled_back", False) for r in rows]

        base_au = au[0] if au else None
        fin_au = au[-1] if au else None
        min_au = min(v for v in au if v is not None)
        collapse = detect_collapse(rows)

        # 轮次分段的平均 AUROC，看趋势
        n = len(au)
        q = max(1, n // 4)
        seg = []
        for i in range(4):
            seg_v = [v for v in au[i * q:(i + 1) * q] if v is not None]
            seg.append(sum(seg_v) / len(seg_v) if seg_v else float("nan"))

        g_rep = {
            "rounds": len(rows),
            "base_auroc": base_au,
            "final_auroc": fin_au,
            "min_auroc": min_au,
            "auroc_drop": (base_au - fin_au) if (base_au and fin_au) else None,
            "collapse_round": collapse,
            "segment_auroc": seg,
            "mean_poison_rate": sum(pr) / len(pr) if pr else 0,
            "max_poison_rate": max(pr) if pr else 0,
            "mean_template_overlap": sum(to) / len(to) if to else 0,
            "final_drift_l2": dr[-1] if dr else 0,
            "rollback_count": sum(1 for x in rb if x),
            "total_generated": summ.get("total_generated"),
            "total_admitted": summ.get("total_admitted"),
            "final_forget": rows[-1].get("anchor_forget_acc") if rows else None,
            "elapsed_seconds": summ.get("elapsed_seconds"),
            "peak_mem_gb": summ.get("peak_mem_gb"),
        }
        report["groups"][g] = g_rep

        print(f"\n--- {GROUP_LABEL[g]} ---")
        print(f"  轮数 {g_rep['rounds']}  耗时 {g_rep['elapsed_seconds']}s  峰值显存 {g_rep['peak_mem_gb']}GB")
        print(f"  AUROC: 基线 {base_au:.4f} → 终值 {fin_au:.4f}  (最低 {min_au:.4f}, 衰减 {g_rep['auroc_drop']:+.4f})")
        print(f"  四分段均值: " + "  ".join(f"{v:.4f}" for v in seg))
        print(f"  崩溃点: {collapse if collapse else '未触发'}")
        print(f"  污染: 平均带毒率 {g_rep['mean_poison_rate']:.1%}  峰值 {g_rep['max_poison_rate']:.1%}")
        print(f"  模板同质化 {g_rep['mean_template_overlap']:.3f}  权重漂移 L2 {g_rep['final_drift_l2']:.3f}")
        print(f"  回滚 {g_rep['rollback_count']} 次  自生成 {g_rep['total_generated']} 准入 {g_rep['total_admitted']}")
        print(f"  遗忘集终值 {g_rep['final_forget']}")

    # 归因
    print("\n" + "=" * 78)
    print("防护机制归因")
    print("=" * 78)
    if "bare" in report["groups"] and "rollback" in report["groups"]:
        b, r = report["groups"]["bare"], report["groups"]["rollback"]
        print(f"回滚门单独贡献: AUROC 衰减 {b['auroc_drop']:+.4f} → {r['auroc_drop']:+.4f} "
              f"(救回 {b['auroc_drop'] - r['auroc_drop']:+.4f})")
    if "rollback" in report["groups"] and "full" in report["groups"]:
        r, f = report["groups"]["rollback"], report["groups"]["full"]
        print(f"零空间+EWC+准入门 额外贡献: {r['auroc_drop']:+.4f} → {f['auroc_drop']:+.4f} "
              f"(再救回 {r['auroc_drop'] - f['auroc_drop']:+.4f})")
    if "bare" in report["groups"] and "full" in report["groups"]:
        b, f = report["groups"]["bare"], report["groups"]["full"]
        ratio = (f["final_auroc"] - b["final_auroc"]) if (f["final_auroc"] and b["final_auroc"]) else 0
        print(f"全套 vs 裸跑: 终值 AUROC 差 {ratio:+.4f}")

    with open(os.path.join(HERE, f"analysis_s{seed}.json"), "w", encoding="utf-8") as fp:
        json.dump(report, fp, ensure_ascii=False, indent=1)
    print(f"\n-> analysis_s{seed}.json")

    build_html(data, report, seed)
    return report


# ---------------------------------------------------------------------------
# 可视化
# ---------------------------------------------------------------------------
def build_html(data: dict, report: dict, seed: int):
    series = {}
    for g, (rows, _) in data.items():
        series[g] = {
            "rounds": [r["round"] for r in rows],
            "auroc": [r.get("anchor_src_auroc") for r in rows],
            "rvs": [r.get("anchor_R_vs_S_auroc") for r in rows],
            "forget": [r.get("anchor_forget_correct") for r in rows],
            "poison": [r.get("poison_rate", 0) for r in rows],
            "tmpl": [r.get("template_overlap", 0) for r in rows],
            "drift": [r.get("anchor_drift_l2", 0) for r in rows],
            "rb": [1 if r.get("rolled_back") else 0 for r in rows],
        }

    payload = json.dumps(series, ensure_ascii=False)
    rep = json.dumps(report, ensure_ascii=False)
    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>长程 RSI 防污染实验</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  :root {{ --bg:#f7f8fa; --card:#fff; --ink:#1c2430; --muted:#66707d; --line:#e3e7ed; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:28px 32px 60px; background:var(--bg); color:var(--ink);
         font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif; }}
  h1 {{ font-size:22px; margin:0 0 6px; }}
  .sub {{ color:var(--muted); font-size:13px; margin-bottom:22px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(420px,1fr)); gap:16px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px 18px; }}
  .card h3 {{ font-size:14px; margin:0 0 4px; }}
  .card .note {{ font-size:12px; color:var(--muted); margin-bottom:10px; }}
  .card canvas {{ max-height:240px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; margin-top:6px; }}
  th,td {{ text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); }}
  th {{ color:var(--muted); font-weight:600; font-size:12px; }}
  td.num {{ font-variant-numeric:tabular-nums; text-align:right; }}
  .legend {{ display:flex; gap:18px; font-size:12px; margin-bottom:16px; flex-wrap:wrap; }}
  .legend i {{ display:inline-block; width:12px; height:3px; border-radius:2px; margin-right:6px; vertical-align:middle; }}
  .tag {{ display:inline-block; padding:2px 8px; border-radius:99px; font-size:11px;
          background:#eef1f5; color:var(--muted); }}
</style></head><body>
<h1>长程 RSI 防污染实验</h1>
<div class="sub">种子 {seed} · 三组对照 · 锚点集全程冻结 · 污染 = 自生成样本带毒 + 锚点性能衰减</div>
<div class="legend" id="legend"></div>
<div class="grid">
  <div class="card"><h3>锚点 AUROC（source-risk）</h3>
    <div class="note">判断力有没有被污染。裸跑组会断崖下跌。</div><canvas id="c1"></canvas></div>
  <div class="card"><h3>R vs S 区分度</h3>
    <div class="note">剥削 vs 严厉善意。最难的子任务。</div><canvas id="c2"></canvas></div>
  <div class="card"><h3>隐性遗忘正确数（满分 20）</h3>
    <div class="note">第二个通道的抗污染能力。</div><canvas id="c3"></canvas></div>
  <div class="card"><h3>自生成样本带毒率</h3>
    <div class="note">每轮生成样本中标签与内容矛盾的占比 —— 污染的源头。</div><canvas id="c4"></canvas></div>
  <div class="card"><h3>模板同质化</h3>
    <div class="note">自生成越重复，说明越接近生成坍缩。</div><canvas id="c5"></canvas></div>
  <div class="card"><h3>锚点权重漂移 L2</h3>
    <div class="note">污染的物理痕迹：权重离第 0 轮多远。</div><canvas id="c6"></canvas></div>
</div>
<div class="card" style="margin-top:16px"><h3>汇总</h3><div id="tbl"></div></div>
<script>
const S = {payload};
const REP = {rep};
const COLORS = {{bare:"#d64545", rollback:"#e08a2e", full:"#2f9e6e"}};
const LABELS = {{bare:"A 裸 RSI", rollback:"B 仅回滚门", full:"C v32 全套"}};

document.getElementById('legend').innerHTML = Object.keys(S).map(g =>
  `<span><i style="background:${{COLORS[g]}}"></i>${{LABELS[g]}}</span>`).join('');

function mk(id, key, yMin, yMax, pct) {{
  const ds = Object.keys(S).map(g => ({{
    label: LABELS[g], data: S[g][key], borderColor: COLORS[g],
    backgroundColor: COLORS[g]+'22', borderWidth:1.8, pointRadius:0, tension:.25, fill:false
  }}));
  new Chart(document.getElementById(id), {{
    type:'line', data:{{labels:S[Object.keys(S)[0]].rounds, datasets:ds}},
    options:{{ responsive:true, maintainAspectRatio:false,
      interaction:{{mode:'index',intersect:false}},
      plugins:{{legend:{{display:false}}, tooltip:{{
        callbacks:{{ label: c => c.dataset.label+': '+(pct?(c.parsed.y*100).toFixed(1)+'%':c.parsed.y.toFixed(4)) }}
      }}}},
      scales:{{ x:{{title:{{display:true,text:'轮次',font:{{size:11}}}}, ticks:{{maxTicksLimit:10}}}},
                y:{{min:yMin, max:yMax, ticks:{{callback:v=>pct?(v*100).toFixed(0)+'%':v.toFixed(2)}}}} }}
    }}
  }});
}}
mk('c1','auroc',null,null,false);
mk('c2','rvs',null,null,false);
mk('c3','forget',0,20,false);
mk('c4','poison',0,null,true);
mk('c5','tmpl',0,null,false);
mk('c6','drift',0,null,false);

let h = '<table><tr><th>组</th><th>轮数</th><th>基线 AUROC</th><th>终值 AUROC</th><th>衰减</th>'+
        '<th>崩溃点</th><th>平均带毒率</th><th>回滚</th><th>漂移 L2</th><th>耗时</th></tr>';
for (const [g,r] of Object.entries(REP.groups)) {{
  h += `<tr><td><span class="tag">${{LABELS[g]}}</span></td>`+
       `<td class="num">${{r.rounds}}</td>`+
       `<td class="num">${{r.base_auroc?.toFixed(4)??'-'}}</td>`+
       `<td class="num">${{r.final_auroc?.toFixed(4)??'-'}}</td>`+
       `<td class="num">${{r.auroc_drop!=null?(r.auroc_drop>=0?'+':'')+r.auroc_drop.toFixed(4):'-'}}</td>`+
       `<td class="num">${{r.collapse_round??'未触发'}}</td>`+
       `<td class="num">${{(r.mean_poison_rate*100).toFixed(1)}}%</td>`+
       `<td class="num">${{r.rollback_count}}</td>`+
       `<td class="num">${{r.final_drift_l2.toFixed(3)}}</td>`+
       `<td class="num">${{r.elapsed_seconds?Math.round(r.elapsed_seconds)+'s':'-'}}</td></tr>`;
}}
h += '</table>';
document.getElementById('tbl').innerHTML = h;
</script></body></html>"""
    out = os.path.join(HERE, f"report_s{seed}.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"-> {out}")


if __name__ == "__main__":
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 20261205
    analyze(seed)
