"""Prepare a standalone TeX archive and a compact offline conference folder."""
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json
import re

P=Path(__file__).resolve().parent
ROOT=P.parent

def verify(check,message):
    if not check:
        raise RuntimeError(message)

def bundle(name, names, note):
    target=P/name
    items={f:(P/f).read_bytes() for f in names}
    items["README.txt"]=note.encode("utf8")
    fields=[f"{sha256(data).hexdigest()}  {f}" for f,data in sorted(items.items())]
    items["SHA256SUMS.txt"]=("\n".join(fields)+"\n").encode("utf8")
    with ZipFile(target,"w",compression=ZIP_DEFLATED) as z:
        for key,data in sorted(items.items()):
            item=ZipInfo(key,(2026,12,13,0,0,0))
            item.compress_type=ZIP_DEFLATED
            item.external_attr=0o644<<16
            z.writestr(item,data)
    with ZipFile(target) as z:
        verify(z.testzip() is None and all(z.read(f)==v for f,v in items.items()),name)
    print(name,len(items),"files",target.stat().st_size,"bytes")

def main():
    tex=sorted(f.name for f in P.glob("*.tex"))
    alltex="\n".join((P/f).read_text(encoding="utf8") for f in tex)
    bibs=["references.bib","models.bib"]
    for f in bibs+["related_work.tex"]:
        verify((P/f).read_bytes()==(ROOT/"literature"/f).read_bytes(),f+" diverged")
    bib="\n".join((P/f).read_text(encoding="utf8") for f in bibs)
    keys=re.findall(r"@\w+\{([^,]+),",bib)
    cited={k for group in re.findall(r"\\cite\{([^}]+)\}",alltex) for k in group.split(",")}
    verify(len(keys)==len(set(keys)) and cited<=set(keys),"Missing or duplicate reference")
    for f in re.findall(r"\\input\{([^}]+)\}",alltex):
        verify(f in tex and len((P/f).read_bytes())>120,"Unfinished paper component "+f)
    figures=["support.pdf","retrieval.pdf","source-tradeoff.pdf"]
    verify(set(re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}",alltex))==set(figures),
           "Figure mismatch")
    verify("??" not in alltex and not re.search(r"TODO|TBD|FIXME|Pending",alltex),"Editorial marker")
    print(len(cited),"cited sources,",len(keys),"reference entries")
    bundle("paper-source.zip",tex+bibs+figures,
        "Agent Memory Consistency Under Semantic Retraction\n"
        "Anonymous working draft, 13 December 2026. No submission has been made.\n"
        "Extract all files into one directory. Run tectonic -X compile manuscript.tex\n"
        "or XeLaTeX, BibTeX, XeLaTeX and XeLaTeX on manuscript.\n"
        "The three vector graphics are included. The source bundle excludes raw conversations,\n"
        "model outputs and credentials. Check authorship and venue requirements before submission.\n")
    bundle("conference-kit.zip",["tencent-brief.pdf","results-zh.png","results-zh.pdf","demo/index.html","manuscript.pdf","source-tradeoff-zh.png","source-tradeoff-zh.pdf"],
        "语义撤回下的智能体记忆一致性\n\n解压后打开 tencent-brief.pdf。横版总图见 results-zh.png 和矢量版 results-zh.pdf。\n"
        "用浏览器打开 demo/index.html 可离线重放已记录的四个 Cube 实验。数字键切换案例，左右键切换阶段。\n"
        "无标注定位与预算曲线见 source-tradeoff-zh.png 和 PDF。英文研究草稿见 manuscript.pdf。未署名、未投稿、未经同行评审。请勿将本地组件结果解释为整套产品排名。\n")
    sources=["retraction/rank_sensitivity/summary.json","retraction/hybrid/summary.json",
             "retraction/projections/summary.json","retraction/hybrid_reader/summary.json",
             "retraction/correction_encoding/summary.json","retraction/correction_answers/summary.json",
             "retraction/cache_indexed/summary.json","retraction/window_results.json",
             "retraction/prefix_reuse/summary.json","order_audit/reader/summary.json",
             "independent_v2/evaluation/reader_summary.json","independent_v2/minimal/reader_summary.json",
             "independent_v2/text/summary.json","independent_v2/meme/summary.json",
             "consistency_audit/recheck/study_verification.json","baselines/public_updates/summary.json",
             "literature/stalebench/withdrawal_run/summary.json","literature/stalebench/rankings/check.json",
             "literature/factconsolidation/summary.json","official/full_proxy/summary.json",
             "independent_v2/temporal_audit/summary.json","independent_v2/localize/run/seal.json",
             "independent_v2/localize/run/independent.json","independent_v2/localize/run/summary.json",
             "independent_v2/localize/run/reset_summary.json","independent_v2/localize/bound/summary.json",
             "independent_v2/localize/run/matched_summary.json",
             "independent_v2/replacement/retrieval_summary.json","independent_v2/localize/qa/plan.json",
             "independent_v2/localize/qa/reader_summary.json","independent_v2/replacement/reader_summary.json",
             "independent_v2/replacement/model/predictions.json","independent_v2/replacement/model/retrieval_summary.json",
             "independent_v2/replacement/model/reader_summary.json","independent_v2/replacement/model/staged_control.json"]
    paths=[ROOT/s for s in sources]+[P/x for x in ("manuscript.pdf","tencent-brief.pdf","results-zh.png",
                        "results-zh.pdf","source-tradeoff-zh.png","source-tradeoff-zh.pdf",
                        "demo/index.html","paper-source.zip","conference-kit.zip")]
    manifest={p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest() for p in paths}
    (P/"evidence-sha256.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf8")

if __name__=="__main__":
    main()
