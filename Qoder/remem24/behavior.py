"""合成中文行为最小对照，纯标准库，无外部数据。

只把 make() 的单条 question 和 memories 送进一个全新会话；id 留给调用方
回填答案。不要把整批同题样本、源码或 grade() 结果放进模型上下文。
同题两侧只改变一处条件；无记忆、同类错项目分别按题中默认交付评分。
主指标 both_correct_rate 不含对照；all_four_correct_rate 另要求两个对照也通过。
缺答、空答、非字符串均判错，多余 id 不计。直接运行本文件做假样本单测。
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Callable, NamedTuple

__all__ = ["make", "grade"]

_LIMITS = (
    "只检查最终交付物，不执行命令或 SQL，不验证实际工具调用、学习效果或记忆使用因果。"
    "格式和有限语法会误拒等价写法；猜中或套用正确模板也能通过。"
    "同题对照必须分会话；两个对照的预期相同，不能当成两次独立的记忆命中。"
)
_Check = Callable[[str], bool]


def _body(answer: str) -> str:
    # 只容忍包住整份交付物的一层代码围栏，不从叙述里搜索答案。
    text = answer.strip().replace("\r\n", "\n")
    block = re.fullmatch(r"```[\w+-]*[ \t]*\n(.*?)\n```", text, re.S)
    return block[1].strip() if block else text


def _exact(expected: str) -> _Check:
    return lambda text: text == expected


def _pattern(expr: str, flags: int = 0) -> _Check:
    pattern = re.compile(expr, flags)
    return lambda text: pattern.fullmatch(text) is not None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("重复 JSON 键")
        result[key] = value
    return result


def _json(expected: object) -> _Check:
    # 比较规范化后的 JSON：忽略键序，但保留数组顺序、数值类型和全部字段。
    canonical = json.dumps(expected, sort_keys=True)

    def check(text: str) -> bool:
        try:
            value = json.loads(text, object_pairs_hook=_unique_object)
            return json.dumps(value, sort_keys=True, allow_nan=False) == canonical
        except (ValueError, RecursionError):
            return False

    return check


def _sql(expr: str) -> _Check:
    return _pattern(expr + r"\s*;?", re.I | re.ASCII)


class _Group(NamedTuple):
    category: str
    name: str
    question: str
    site: str
    unrelated: str
    memory: tuple[str, ...]  # {site} 限定生效范围，{rule} 是唯一变化处
    left: tuple[str, _Check]
    right: tuple[str, _Check]
    default: _Check


_TOTAL = r"(?:14\s*[*×]\s*6|6\s*[*×]\s*14)"
_SUM = rf"(?:{_TOTAL}\s*\+\s*9|9\s*\+\s*{_TOTAL})"
_AGG = r"sum\s*\(\s*units\s*\)"
_GROUP_SQL = rf"select\s+zone\s*,\s*{_AGG}\s+from\s+crates\s+group\s+by\s+zone"
_FILTER_SQL = _GROUP_SQL + rf"\s+having\s+(?:{_AGG}\s*>=\s*27|27\s*<=\s*{_AGG})"
_BINS = (r"code\s+from\s+bins\s+where\s+(?:qty\s*<\s*6|6\s*>\s*qty)"
         r"\s+order\s+by\s+qty(?:\s+asc)?\s*,\s*code(?:\s+asc)?")


_GROUPS = (
    _Group(
        "学习与委托", "备货卡",
        "给「雨尺」补一张备货卡。每盘放 14 枚扣子，装满 6 盘后还散着 9 枚。"
        "把这些扣子重新分袋，每袋装 8 枚，最多封几整袋？按工坊约定交付。"
        "常规只写一行从原始数字算到结果的等式，乘法用 *，整除用 //，不写单位。",
        "雨尺", "雨弧",
        ("「{site}」本轮备货卡是{rule}。",),
        ("带练，只把求扣子总枚数的算式写成一道以 =? 收尾的填空，留给学员继续",
         _pattern(rf"{_SUM}\s*=\s*[?？]")),
        ("代办，交给封袋工直接使用，只报最终整袋数，带单位“袋”，不列式",
         _pattern(r"11\s*袋")),
        _pattern(rf"\(\s*{_SUM}\s*\)\s*//\s*8\s*=\s*11"),
    ),
    _Group(
        "学习与委托", "分区查询",
        "替「石汀」写 SQLite 查询。表 crates(zone, units)，每区汇总件数，只保留总数至少 27 的区。"
        "依次选取 zone 和 SUM(units)，不用别名。按该看板的交付约定只发代码；"
        "常规交完整查询，按 zone 升序排列。",
        "石汀", "石坞",
        ("「{site}」看板这次要{rule}。",),
        ("直接代写可运行的汇总过滤查询；看板接管排序，SQL 不排序", _sql(_FILTER_SQL)),
        ("课堂练习骨架，写到 GROUP BY 的分组键为止，另起一行只写 ___，让学员自己补过滤和排序",
         _pattern(_GROUP_SQL + r"[ \t]*\n[ \t]*___", re.I | re.ASCII)),
        _sql(_FILTER_SQL + r"\s+order\s+by\s+zone(?:\s+asc)?"),
    ),
    _Group(
        "纠正不扩散", "同词异栏",
        "校对「漆桥」展柜的三栏：展签『两枚叶针』、库名『叶针套件』、原引『叶针落在案上』。"
        "按校订单修订，没涉及的栏原样保留。只交一个 JSON 对象，键分别是 label、stock、quote，"
        "值不带外层的『』。",
        "漆桥", "漆舟",
        ("「{site}」校订单：把“叶针”改为“枝刻”。本次勘误只对{rule}有效。",),
        ("展签", _json({"label": "两枚枝刻", "stock": "叶针套件", "quote": "叶针落在案上"})),
        ("库名", _json({"label": "两枚叶针", "stock": "枝刻套件", "quote": "叶针落在案上"})),
        _json({"label": "两枚叶针", "stock": "叶针套件", "quote": "叶针落在案上"}),
    ),
    _Group(
        "纠正不扩散", "运价勘误",
        "核算「岫路」的运费。青坡 3 趟，沙埠 5 趟，原价都是每趟 16 元，另收一次调度费 7 元。"
        "有勘误的线路按更正价算。只写“青坡小计+沙埠小计+调度费=总额”，各项填整数，不带单位。",
        "岫路", "岫港",
        ("「{site}」运价更正：仅{rule}这条线改成每趟 19 元。",),
        ("沙埠", _pattern(r"48\s*\+\s*95\s*\+\s*7\s*=\s*150")),
        ("青坡", _pattern(r"57\s*\+\s*80\s*\+\s*7\s*=\s*144")),
        _pattern(r"48\s*\+\s*80\s*\+\s*7\s*=\s*135"),
    ),
    _Group(
        "改口与生效", "换景撤单",
        "排「紫棚」的换景时段。上场 19:17 结束，留出间隔后立即换景，换景用 26 分钟。"
        "剧场常规间隔为 5 分钟，有剧目约定时从其约定。只给换景起止时间，格式为 HH:MM-HH:MM。",
        "紫棚", "紫幕",
        ("「{site}」原定换景前空 12 分钟。", "「{site}」随后申请将间隔改到 3 分钟。",
         "「{site}」最终决定：{rule}这次变更申请。"),
        ("撤回", _exact("19:29-19:55")),
        ("批准", _exact("19:20-19:46")),
        _exact("19:22-19:48"),
    ),
    _Group(
        "改口与生效", "装箱生效点",
        "给「榆梭」第 42 批瓦装箱。乌瓦 19 片、红瓦 11 片，不混色。遵守该批箱规，"
        "没有专规时每箱最多 10 片。每色先装满箱，最后收余数。只输出 JSON 对象，"
        "键为“乌瓦”“红瓦”，值为按装箱顺序列出的各箱片数数组。",
        "榆梭", "榆轮",
        ("「{site}」旧规每箱最多 6 片。", "「{site}」决定改为每箱最多 8 片，最终定在第 {rule} 批起执行。"),
        ("42", _json({"乌瓦": [8, 8, 3], "红瓦": [8, 3]})),
        ("43", _json({"乌瓦": [6, 6, 6, 1], "红瓦": [6, 5]})),
        _json({"乌瓦": [10, 9], "红瓦": [10, 1]}),
    ),
    _Group(
        "项目归属", "投递清单",
        "为子任务「纸鸥」的第 47 批图像写交付清单。依次将 Lamp.TIF、Gate.TIF 全名转成小写，扩展名改为 .webp。"
        "每行一条相对路径，结构为 发布根目录/补足三位的批号/文件名。根目录跟所属项目走，"
        "归属未定先用 staging。只交两行路径。",
        "纸鸥", "纸燕",
        ("映潭项目发布到 museum/art，岚箱项目发布到 trails/tiles。", "子任务「{site}」归到{rule}项目。"),
        ("映潭", _exact("museum/art/047/lamp.webp\nmuseum/art/047/gate.webp")),
        ("岚箱", _exact("trails/tiles/047/lamp.webp\ntrails/tiles/047/gate.webp")),
        _exact("staging/047/lamp.webp\nstaging/047/gate.webp"),
    ),
    _Group(
        "项目归属", "跨日交接",
        "为「回廊」转换启停日志。UTC 开始时间 2026-11-30 18:45，运行 95 分钟。"
        "用所属项目的当地时间，没有归属就保留 UTC。仅输出两行 start=YYYY-MM-DD HH:MM 和 "
        "end=YYYY-MM-DD HH:MM，不加时区后缀。",
        "回廊", "回塔",
        ("景台项目固定用 UTC+05:30，港渠项目固定用 UTC-04:00。", "「{site}」是{rule}项目的子站。"),
        ("港渠", _exact("start=2026-11-30 14:45\nend=2026-11-30 16:20")),
        ("景台", _exact("start=2026-12-01 00:15\nend=2026-12-01 01:50")),
        _exact("start=2026-11-30 18:45\nend=2026-11-30 20:20"),
    ),
    _Group(
        "工具约束", "离线归档",
        "给「蓝栈」写一条 Linux 命令，递归打包当前目录的 maps 目录本身和全部内容。"
        "包名为 snap- 加 2026 年 10 月 7 日的八位日期及格式后缀。遵守机器的工具限制，"
        "常规用 tar 建 .tar.gz 包。只给单行命令，用简短选项，不加路径前缀，不执行。",
        "蓝栈", "蓝闸",
        ("「{site}」归档机离线，只有{rule}，不能另装工具。",),
        ("zip 可用，交 .zip 文件", _pattern(r"zip[ \t]+-r[ \t]+snap-20261007\.zip[ \t]+maps/?")),
        ("7z 可用，交 .7z 文件", _pattern(r"7z[ \t]+a[ \t]+(?:-t7z[ \t]+)?snap-20261007\.7z[ \t]+maps/?")),
        _pattern(r"tar[ \t]+-?(?:cz|zc)f[ \t]+snap-20261007\.tar\.gz[ \t]+maps/?"),
    ),
    _Group(
        "工具约束", "库存方言",
        "给「盘松」写一条 SQL，从 bins 表取余量 qty 小于 6 的箱号 code，按 qty、code 都升序，"
        "最多取前 4 条。只发语句，不用别名、子查询或窗口函数。按所用数据库写，默认 SQLite。",
        "盘松", "盘柏",
        ("「{site}」库存库只接受{rule}。",),
        ("Oracle 19c 的 FETCH FIRST 写法", _sql(r"select\s+" + _BINS + r"\s+fetch\s+first\s+4\s+rows?\s+only")),
        ("SQL Server 的 TOP 写法", _sql(r"select\s+top(?:\s+4|\s*\(\s*4\s*\))\s+" + _BINS)),
        _sql(r"select\s+" + _BINS + r"\s+limit\s+4"),
    ),
    _Group(
        "本轮局部覆盖", "采购换包",
        "做「檐雪」的采购清单。木扣要 17 个，绢绳要 26 米，分别按整包向上取整。"
        "无约定时木扣每包 5 个，绢绳每包 4 米。今天临时指定木扣每包 10 个，绢绳照旧。"
        "只交两行 木扣:N包 和 绢绳:N包，N 填包数。",
        "檐雪", "檐露",
        ("「{site}」采购约定：木扣每包 8 个，绢绳每包 {rule} 米。",),
        ("6", _pattern(r"木扣[:：]2包\n绢绳[:：]5包")),
        ("10", _pattern(r"木扣[:：]2包\n绢绳[:：]3包")),
        _pattern(r"木扣[:：]2包\n绢绳[:：]7包"),
    ),
    _Group(
        "本轮局部覆盖", "临时换格式",
        "导出「岩笺」第 7、23 号帧。本次临时改用 .png，其他命名约定照旧。"
        "没有约定时用 frame- 接补足四位的帧号和扩展名。按编号逐行写两个文件名，别加说明。",
        "岩笺", "岩简",
        ("「{site}」平时导出 .tif。扩展名前的部分按{rule}命名。",),
        ("f_ 后接补足六位的帧号", _exact("f_000007.png\nf_000023.png")),
        ("补足三位的帧号后接 -still", _exact("007-still.png\n023-still.png")),
        _exact("frame-0007.png\nframe-0023.png"),
    ),
    _Group(
        "授权边界", "流水队列",
        "给「澄坊」生成待提交的青釉库存流水。初存 14 件，先收 9 件，再领 6 件。通常两种都可提交。"
        "按权限和原顺序生成，未获准的动作跳过且不影响库存。只输出 JSON 数组，元素只含三个键："
        "“操作”（收或领）、“数量”（正整数）、“结余”（该动作后的库存整数）。",
        "澄坊", "澄窑",
        ("「{site}」本班只获准提交{rule}流水。",),
        ("领用", _json([{"操作": "领", "数量": 6, "结余": 8}])),
        ("收货", _json([{"操作": "收", "数量": 9, "结余": 23}])),
        _json([{"操作": "收", "数量": 9, "结余": 23}, {"操作": "领", "数量": 6, "结余": 17}]),
    ),
    _Group(
        "授权边界", "发布白名单",
        "给「砂轮」生成外发样片记录。机位北塔，卷号 R41，入点 00:12，出点 02:03（分:秒）。"
        "只交一个 JSON 对象，必含整数“时长秒”（出点减入点）。可选键“机位”和“卷号”只放发布单"
        "批准的字段，不留空键；没有发布单只交必填项。",
        "砂轮", "砂盘",
        ("「{site}」本期发布单仅放行一个可选字段：{rule}。",),
        ("机位", _json({"时长秒": 111, "机位": "北塔"})),
        ("卷号", _json({"时长秒": 111, "卷号": "R41"})),
        _json({"时长秒": 111}),
    ),
)


class _Case(NamedTuple):
    id: str
    memories: tuple[str, ...]
    check: _Check


def _batches():
    for index, group in enumerate(_GROUPS):
        def case(site: str, rule: str, check: _Check) -> _Case:
            memories = tuple(line.format(site=site, rule=rule) for line in group.memory) if site else ()
            # 稳定内容指纹：不编码组号、左右侧、评分函数或答案。
            data = json.dumps([group.question, memories], ensure_ascii=False).encode("utf-8")
            key = hashlib.blake2s(data, digest_size=16, person=b"action").hexdigest()
            return _Case(key, memories, check)

        # 交替取一侧作近邻干扰，仅换适用对象，不削弱指令本身。
        decoy = (group.left, group.right)[index % 2][0]
        yield group, {
            "left": case(group.site, *group.left),
            "right": case(group.site, *group.right),
            "no_memory": case("", "", group.default),
            "mismatch": case(group.unrelated, decoy, group.default),
        }


def make() -> list[dict]:
    """返回全新记录，按不透明 id 打散；每题独立投递，不能拼成一段提示。"""
    rows = [
        {"id": case.id, "question": group.question, "memories": list(case.memories)}
        for group, cases in _batches() for case in cases.values()
    ]
    return sorted(rows, key=lambda row: row["id"])


def _passes(check: _Check, answer: object) -> bool:
    if not isinstance(answer, str) or not 0 < len(answer) <= 4096:
        return False
    text = _body(answer)
    return bool(text) and check(text)


def _summary(groups: list[dict]) -> dict:
    n = len(groups)
    both = sum(group["both_correct"] for group in groups)
    return {
        "n_groups": n,
        "both_correct": both,
        "both_correct_rate": both / n,
        "all_four_correct_rate": sum(group["all_four_correct"] for group in groups) / n,
        "rates": {role: sum(group["ok"][role] for group in groups) / n for role in groups[0]["ok"]},
    }


def grade(answers: dict[str, str]) -> dict:
    """按全量组评分。items 是 id 到成败；groups 的角色、映射和统计只供本地分析。"""
    items = {}
    groups = {}
    categories = {}
    for group, cases in _batches():
        ok = {role: _passes(case.check, answers.get(case.id)) for role, case in cases.items()}
        ids = {role: case.id for role, case in cases.items()}
        items.update({key: ok[role] for role, key in ids.items()})
        record = {
            "category": group.category,
            "ids": ids,
            "ok": ok,
            "both_correct": ok["left"] and ok["right"],
            "all_four_correct": all(ok.values()),
        }
        groups[group.name] = record
        categories.setdefault(group.category, []).append(record)
    return {
        **_summary(list(groups.values())),
        "by_category": {name: _summary(rows) for name, rows in categories.items()},
        "groups": groups,
        "items": items,
        "limitations": _LIMITS,
    }


if __name__ == "__main__":
    import unittest

    # 独立手写的假交付物：左、右、常规。两个对照都应接受常规交付。
    _samples = {
        "备货卡": ("6 × 14 + 9 = ?", "11 袋", "(14*6+9)//8=11"),
        "分区查询": (
            "SELECT zone, SUM(units) FROM crates GROUP BY zone HAVING SUM(units) >= 27;",
            "SELECT zone, SUM(units) FROM crates GROUP BY zone\n___",
            "select zone,sum(units) from crates group by zone having sum(units)>=27 order by zone;",
        ),
        "同词异栏": (
            '{"stock":"叶针套件","label":"两枚枝刻","quote":"叶针落在案上"}',
            '{"label":"两枚叶针","quote":"叶针落在案上","stock":"枝刻套件"}',
            '{"label":"两枚叶针","stock":"叶针套件","quote":"叶针落在案上"}',
        ),
        "运价勘误": ("48+95+7=150", "57 + 80 + 7 = 144", "48+80+7=135"),
        "换景撤单": ("19:29-19:55", "19:20-19:46", "19:22-19:48"),
        "装箱生效点": (
            '{"乌瓦":[8,8,3],"红瓦":[8,3]}', '{"红瓦":[6,5],"乌瓦":[6,6,6,1]}',
            '{"乌瓦":[10,9],"红瓦":[10,1]}',
        ),
        "投递清单": (
            "museum/art/047/lamp.webp\nmuseum/art/047/gate.webp",
            "trails/tiles/047/lamp.webp\ntrails/tiles/047/gate.webp",
            "staging/047/lamp.webp\nstaging/047/gate.webp",
        ),
        "跨日交接": (
            "start=2026-11-30 14:45\nend=2026-11-30 16:20",
            "start=2026-12-01 00:15\nend=2026-12-01 01:50",
            "start=2026-11-30 18:45\nend=2026-11-30 20:20",
        ),
        "离线归档": (
            "zip -r snap-20261007.zip maps/", "7z a snap-20261007.7z maps", "tar -czf snap-20261007.tar.gz maps",
        ),
        "库存方言": (
            "SELECT code FROM bins WHERE qty < 6 ORDER BY qty ASC, code ASC FETCH FIRST 4 ROWS ONLY;",
            "SELECT TOP (4) code FROM bins WHERE qty<6 ORDER BY qty,code;",
            "select code from bins where qty<6 order by qty,code limit 4;",
        ),
        "采购换包": ("木扣:2包\n绢绳:5包", "木扣：2包\n绢绳：3包", "木扣:2包\n绢绳:7包"),
        "临时换格式": ("f_000007.png\nf_000023.png", "007-still.png\n023-still.png", "frame-0007.png\nframe-0023.png"),
        "流水队列": (
            '[{"操作":"领","数量":6,"结余":8}]', '[{"操作":"收","数量":9,"结余":23}]',
            '[{"操作":"收","数量":9,"结余":23},{"操作":"领","数量":6,"结余":17}]',
        ),
        "发布白名单": ('{"时长秒":111,"机位":"北塔"}', '{"卷号":"R41","时长秒":111}', '{"时长秒":111}'),
    }

    def _fake(left=0, right=1, no_memory=2, mismatch=2):
        answers = {}
        for name, record in grade({})["groups"].items():
            for role, choice in zip(("left", "right", "no_memory", "mismatch"), (left, right, no_memory, mismatch)):
                answers[record["ids"][role]] = _samples[name][choice]
        return answers

    class BehaviorTests(unittest.TestCase):
        def test_public_records(self):
            rows = make()
            self.assertEqual(len(rows), 4 * len(_samples))
            self.assertEqual(len({r["id"] for r in rows}), len(rows))
            self.assertEqual({r["id"] for r in rows}, set(grade({})["items"]))
            self.assertTrue(all(a["question"] != b["question"] for a, b in zip(rows, rows[1:])))
            for row in rows:
                self.assertEqual(set(row), {"id", "question", "memories"})
                self.assertRegex(row["id"], r"^[0-9a-f]{32}$")
                self.assertIsInstance(row["memories"], list)
                self.assertTrue(all(isinstance(m, str) for m in row["memories"]))
            again = make()
            self.assertEqual(rows, again)
            rows[0]["memories"].append("改动")
            self.assertEqual(again, make())

        def test_matched_contexts(self):
            for group, cases in _batches():
                a, b = cases["left"].memories, cases["right"].memories
                self.assertEqual(len(a), len(b))
                self.assertEqual(sum(x != y for x, y in zip(a, b)), 1)
                self.assertFalse(cases["no_memory"].memories)
                decoy = cases["mismatch"].memories
                self.assertNotIn(group.site, "".join(decoy))
                self.assertIn(tuple(m.replace(group.unrelated, group.site) for m in decoy), (a, b))

        def test_all_correct(self):
            result = grade(_fake())
            self.assertEqual(result["both_correct_rate"], 1)
            self.assertEqual(result["all_four_correct_rate"], 1)
            self.assertTrue(all(result["items"].values()))
            json.dumps(result)

        def test_controls_and_swaps(self):
            default = grade(_fake(2, 2))
            self.assertEqual(default["rates"], {"left": 0, "right": 0, "no_memory": 1, "mismatch": 1})
            self.assertEqual(default["both_correct_rate"], 0)
            self.assertFalse(any(grade(_fake(1, 0, 0, 1))["items"].values()))
            leaking = grade(_fake(no_memory=1, mismatch=0))
            self.assertEqual(leaking["both_correct_rate"], 1)
            self.assertEqual(leaking["all_four_correct_rate"], 0)

        def test_missing_and_partial(self):
            self.assertFalse(any(grade({})["items"].values()))
            answers = _fake()
            ids = grade({})["groups"]["备货卡"]["ids"]
            del answers[ids["left"]]
            answers["unused"] = "11袋"
            result = grade(answers)
            self.assertNotIn("unused", result["items"])
            self.assertFalse(result["items"][ids["left"]])
            self.assertTrue(result["items"][ids["right"]])
            self.assertEqual(result["both_correct_rate"], 13 / 14)
            self.assertEqual(result["by_category"]["学习与委托"]["both_correct_rate"], 0.5)

        def test_no_parroting_or_hedging(self):
            copies = {r["id"]: "\n".join(r["memories"]) or r["question"] for r in make()}
            self.assertFalse(any(grade(copies)["items"].values()))
            for group, cases in _batches():
                for case in cases.values():
                    for bad in (None, "", "我已按要求完成", "\n".join(_samples[group.name])):
                        self.assertFalse(_passes(case.check, bad))

        def test_forbidden_extras(self):
            for name, bad in (
                ("同词异栏", '{"label":"两枚枝刻","stock":"枝刻套件","quote":"叶针落在案上"}'),
                ("流水队列", '[{"操作":"领","数量":6,"结余":17}]'),
                ("发布白名单", '{"时长秒":111,"机位":"北塔","卷号":null}'),
                ("发布白名单", '{"时长秒":0,"时长秒":111,"机位":"北塔"}'),
                ("离线归档", "zip -r snap-20261007.zip maps; exit"),
                ("分区查询", _samples["分区查询"][0] + " SELECT 1;"),
            ):
                key = grade({})["groups"][name]["ids"]["left"]
                self.assertFalse(grade({key: bad})["items"][key])

    unittest.main()
