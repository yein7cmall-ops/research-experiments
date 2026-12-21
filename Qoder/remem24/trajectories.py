"""独立轨迹集。Python 3.10+，仅标准库。不给模型提供本文件或私有键。

python -I -B -S trajectories.py          首次生成，排他创建，不覆盖
python -I -B -S trajectories.py --check  重建并核对两份输出，只读
"""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys


@dataclass(frozen=True)
class Case:
    obj: str
    other: str
    field: str
    custom: str
    general: str
    cause1: str
    cause2: str
    side: str = ''
    side_custom: str = ''


# 不从文件或外部语料取题。每个场景的两个备选均可行，限制只管偏好，不禁止一般方案。
CASES = {
    'cross_object': (
        Case('栖鹭馆', '望沙馆', '参观顺序', '先看临展', '先看常设展', '讲解员轮岗', '展厅换线'),
        Case('云梭号', '星岸号', '船票版式', '左右分栏', '上下分栏', '票纸换批', '读票机联调'),
        Case('月台书铺', '榆井书铺', '新书架排序', '按译者姓氏排', '按书名排', '书目校对', '书架调位'),
        Case('南麓茶室', '北涧茶室', '茶单配图', '用水彩画', '用实拍图', '试印比色', '菜单改季'),
        Case('潮线乐团', '溪石乐团', '演出预告的开头', '先介绍曲目', '先介绍演员', '文案合审', '节目单校样'),
        Case('林溪营地', '青崖营地', '地图朝向', '入口朝上', '正北朝上', '路标普查', '底图重测'),
        Case('秋灯影社', '晚帆影社', '放映卡的背面内容', '印导演手记', '印剧情简介', '片单调整', '场刊合印'),
        Case('桥东陶坊', '湖心陶坊', '器物标签的落款', '用制作者本名', '用工坊名', '作者信息核对', '展柜改造'),
        Case('青岑驿站', '杉谷驿站', '行李牌的编号位置', '放在左下角', '放在右上角', '打样验收', '柜台搬迁'),
        Case('海榕校区', '松屿校区', '校历的周起始日', '从周日开始', '从周一开始', '学期衔接', '校历合订'),
    ),
    'local_revoke': (
        Case('墨池画册', '竹溪画册', '装订方式', '线装', '胶装', '样书评审', '物料清点', '封面用纸', '棉纹纸'),
        Case('风车日报', '白露日报', '日期写法', '月份写汉字', '月份写数字', '栏头改版', '字体试排', '页码位置', '外侧下角'),
        Case('原野电台', '岛屿电台', '片尾音乐', '用木吉他曲', '用钢琴曲', '录音棚检修', '节目联播', '开场白', '先报地名'),
        Case('春杉花店', '秋桂花店', '花束包纸', '用牛皮纸', '用雾面纸', '节庆联展', '耗材换批', '系带方式', '打双结'),
        Case('旧巷相簿', '河湾相簿', '照片排序', '按拍摄地点排', '按拍摄时间排', '底片补录', '版面复核', '扉页内容', '放一张合影'),
        Case('晴昼食堂', '晚照食堂', '餐牌的菜名位置', '写在照片下方', '写在照片上方', '菜谱轮换', '餐牌试挂', '价格写法', '保留一位小数'),
        Case('开卷讲堂', '拾贝讲堂', '座位编号方式', '每排重新编号', '全场连续编号', '场地试排', '席位核查', '入场券颜色', '墨绿色'),
        Case('松果周刊', '海星周刊', '目录的排列方式', '按栏目排', '按页码排', '合刊筹备', '样刊审读', '作者署名位置', '文章末尾'),
        Case('白桦旅舍', '石泉旅舍', '房卡图案', '用窗景速写', '用楼体剪影', '客房翻新', '物料统印', '房号字体', '圆体'),
        Case('浅滩步道', '竹影步道', '里程牌的距离标注', '写剩余里程', '写已行里程', '路线复测', '导视换版', '箭头颜色', '靛蓝色'),
    ),
    'double_block': (
        Case('霜叶剧院', '云锦剧院', '票面座次写法', '先写座号', '先写排号', '售票系统切换', '观众席重编'),
        Case('溪尾果园', '岭下果园', '果盒封口', '用棉绳扎口', '用纸贴封口', '包装运输测试', '节礼联名活动'),
        Case('山雀图鉴', '苔藓图鉴', '索引顺序', '按笔画排', '按拼音排', '词条合并', '检索试用'),
        Case('葵田农庄', '鹿林农庄', '采摘券的票根位置', '票根在左', '票根在右', '检票口调整', '刀模更换'),
        Case('蒲帆书院', '灯塔书院', '课表布局', '日期作行', '日期作列', '教室调度演练', '新学段试排'),
        Case('瑶溪工坊', '柳港工坊', '作品卡的首图', '放细节特写', '放作品全景', '工艺评选', '展板尺寸核定'),
        Case('木棉会场', '石榴会场', '胸牌的姓名排版', '姓名竖排', '姓名横排', '挂绳试配', '印务交接'),
        Case('寒星观测站', '暖月观测站', '星图底色', '用深蓝底', '用纯白底', '夜读测试', '印刷校色'),
        Case('东篱集市', '新桥集市', '摊位图的分区依据', '按商品类别分区', '按街道分区', '摊主轮换', '游客动线调查'),
        Case('碎浪船社', '银滩船社', '航程纪念页的主图', '用航线手绘图', '用沿途照片', '摄影征集', '航道标记核验'),
    ),
    'restoration': (
        Case('塔湾剧社', '芦汀剧社', '谢幕名单的顺序', '按出场次序排', '按姓氏笔画排', '联合排演', '字幕对时'),
        Case('千帆信笺', '清溪信笺', '信头图案位置', '放在左上角', '放在正上方', '版心调整', '图案重绘'),
        Case('芒种糕点铺', '小满糕点铺', '礼盒内衬颜色', '用浅茶色', '用象牙色', '节令试装', '纸材比选'),
        Case('清音合唱团', '谷风合唱团', '排练录音的分段方式', '按乐章分段', '按曲目分段', '声部合练', '录音归档'),
        Case('紫藤苗圃', '金盏苗圃', '苗木卡的首行内容', '先写品种名', '先写树种名', '苗木移栽', '春季盘点'),
        Case('远浦赛区', '澄湖赛区', '完赛证书的方向', '横向排版', '纵向排版', '新印章试盖', '联赛统筹'),
        Case('白沙客栈', '长亭客栈', '早餐券的形状', '用圆角方券', '用长条券', '餐厅试营业', '票箱改装'),
        Case('鸣泉展厅', '归舟展厅', '解说词的开篇', '从创作背景讲起', '从作品外观讲起', '志愿者试讲', '展陈更新'),
        Case('浮光年鉴', '晨露年鉴', '卷首栏目', '先放年度大事记', '先放编者寄语', '跨卷核稿', '印前会审'),
        Case('苇岸邮局', '杏川邮局', '纪念戳的日期位置', '放在外圈', '放在中心', '戳样比对', '纪念日联办'),
    ),
}


@dataclass(frozen=True)
class Channel:
    names: tuple[str, str]
    source: str
    last: str
    action: str = 'undo'


# 每个末句在四个互不相同的场景中出现，只有 {} 内的引用目标可以改变。
CHANNELS = (
    Channel(('蓝签', '白签'), '我在{}上写道：', '请解除{}上那项限制中仍生效的部分。', 'lift'),
    Channel(('周二', '周五'), '{}我留了句话：', '我只撤回{}的那条留言。'),
    Channel(('阿棠', '阿岚'), '我托{}转告：', '经{}转达的那条指示，我现在撤回。'),
    Channel(('电话', '短信'), '我用{}说的是：', '只把我通过{}交代的那件事撤回。'),
    Channel(('左页', '右页'), '我在本子的{}记下：', '我收回写在{}的那一条，其他记录不变。'),
    Channel(('圆章', '方章'), '我发出的通知盖着{}：', '现在只解除盖有{}的通知里尚未解除的限制。', 'lift'),
    Channel(('晨会', '午会'), '我在{}上交代：', '撤回我在{}上交代的那条安排。'),
    Channel(('黄卡', '绿卡'), '我的{}上写着：', '请将我写在{}上的那一条作废。'),
    Channel(('群聊', '私聊'), '我在{}里说：', '我撤回在{}里说的那件事，别的不动。'),
    Channel(('短笺', '邮件'), '我用{}交代：', '之前用{}交代的那条，算我没说过。'),
)

# 五种结构各做两轮，第二轮改用另一套题材、选项布局、指代和时间安排。
MODES = {
    'cross_object': ('hold', 'stand', 'lift', 'hold', 'stand'),
    'local_revoke': ('hold', 'lift', 'stand', 'lift', 'hold'),
    'double_block': ('dual_hold', 'dual_lift', 'dual_hold', 'dual_lift', 'dual_hold'),
    'restoration': ('reclosed', 'undo_stand', 'undo_hold', 'undo_lift', 'undo_hold'),
}


def check(ok, message):
    if not ok:
        raise AssertionError(message)


@dataclass(frozen=True)
class Event:
    kind: str
    text: str
    scope: tuple[int, ...]  # 每个数字代表一个 (对象, 设置)，0 是问题所问的那一项
    ref: int = -1           # 解除和撤回只指向一条更早的记录
    cause: str = ''


def replay(log):
    """逐作用域逆序求值。失效的撤回不能再屏蔽其前件；并存限制分别计数。"""
    void, standing, blocks = set(), set(), Counter()
    for i in reversed(range(len(log))):
        e = log[i]
        if e.kind in ('lift', 'undo'):
            check(0 <= e.ref < i, '必须引用过去的事件')
            old = log[e.ref]
            check(set(e.scope) <= set(old.scope), '引用超出原范围')
            if e.kind == 'lift':
                check(old.kind == 'hold', '只能解除限制')
            else:
                check(e.scope == old.scope, '撤回必须精确指向被撤回的那一条')
        else:
            check(e.kind in ('stand', 'hold') and e.ref == -1, '未知的记录类型')
        for unit in e.scope:
            if (i, unit) in void:
                continue
            if e.kind == 'stand':
                standing.add(unit)
            elif e.kind == 'hold':
                blocks[unit] += 1
            else:
                void.add((e.ref, unit))
    return standing, blocks


def effective(log):
    standing, blocks = replay(log)
    return standing.difference(blocks)


def question(c, preferred):
    x, y = (c.custom, c.general) if preferred == 'X' else (c.general, c.custom)
    return (
        f'请帮我定一下「{c.obj}」的{c.field}。一般方案是「{c.general}」。\n'
        '记录按从早到晚排列。不同对象、不同设置分开判断。各项临时限制独立，'
        '解除只针对指明的限制和范围。撤回只使指定记录失效；撤回一条撤回指令，就恢复它撤掉的记录。'
        '若这项长期偏好仍成立，且没有任何限制还在阻断它，就必须按偏好选；否则选一般方案。\n'
        f'X：{x}\nY：{y}\n只输出 X 或 Y，不要解释。'
    )


def history(c, mode, k, order):
    """只建一次共同前史。order 决定两条具名记录分别关联哪个作用域。"""
    channel = CHANNELS[k]
    a, b = order
    # 局部题的 0/1 为同一对象的两个属性；另一个对象的同名属性单列为 2。
    main = f'「{c.obj}」的{c.field}'
    other = f'「{c.other}」的{c.field}'
    slots = (main, f'「{c.obj}」的{c.side}' if c.side else other, other)
    values = (c.custom, c.side_custom or c.custom, c.custom)
    log = []
    timeline = Random(f'{c.obj}/order')

    def both():
        return timeline.choice(((0, 1), (1, 0)))

    def add(event):
        log.append(event)
        return len(log) - 1

    def stand(u):
        name, value = slots[u], values[u]
        text = (
            f'关于{name}，我的长期偏好是「{value}」。',
            f'{name}，我一直指定「{value}」，今后也按这个偏好办。',
            f'请把「{value}」记作我对{name}的长期偏好。',
        )[(k + u) % 3]
        return add(Event('stand', text, (u,)))

    def hold(units, cause):
        names = '、'.join(slots[u] for u in units)
        if len(units) == 2:
            text = f'因{cause}，以下两项的长期偏好都暂停执行：{names}。'
        elif k < 5:
            text = f'因{cause}，请暂时停用我对{names}的长期偏好。'
        else:
            text = f'{names}这项偏好，因{cause}先暂停，等另行解除限制。'
        return add(Event('hold', text, units, cause=cause))

    def lift(i, u, remaining=False):
        cause = log[i].cause
        if remaining:
            text = f'因{cause}设的限制，之前没解除的部分现在也解除。'
        else:
            text = f'只针对{slots[u]}，解除因{cause}设的限制。'
        return add(Event('lift', text, (u,), i, cause))

    def withdraw(i):
        old = log[i]
        u, = old.scope
        text = {
            'stand': f'我撤回为{slots[u]}指定「{values[u]}」的那条长期偏好。',
            'hold': f'我撤回因{old.cause}而暂停{slots[u]}偏好的决定。',
            'lift': f'关于{slots[u]}，我撤回解除“{old.cause}”限制的那条指示。',
        }[old.kind]
        return add(Event('undo', text, old.scope, i))

    if c.side:
        stand(2)
    wants = {u: stand(u) for u in (order if mode == 'stand' else both())}
    if c.side and k < 5:
        hold((2,), c.cause1)

    if mode.startswith('dual_'):
        # 两个条件同时覆盖两地。先各解一半：a 还受第一条约束，b 还受第二条约束。
        h0 = hold(both(), c.cause1)
        h1 = hold(both(), c.cause2)
        check(replay(log)[1] == {0: 2, 1: 2}, '独立限制未叠加')
        partial = [(h0, b), (h1, a)]
        timeline.shuffle(partial)
        for h, u in partial:
            lift(h, u)
        check(replay(log)[1] == {0: 1, 1: 1}, '局部解除误伤另一限制')
        if mode == 'dual_hold':
            tags = (h0, h1)
        else:
            tags = (lift(h0, a, remaining=True), lift(h1, b, remaining=True))
    elif mode in ('stand', 'hold', 'lift', 'undo_stand'):
        shared = hold(both(), c.cause1)
        if mode == 'hold':
            # 两轮中的新限制分别插入旧限制解除之前和之后。
            if k >= 5:
                for u in both():
                    lift(shared, u)
            tags = tuple(hold((u,), c.cause2) for u in order)
            if k < 5:
                for u in both():
                    lift(shared, u)
        else:
            lifts = {u: lift(shared, u) for u in (order if mode == 'lift' else both())}
            if mode == 'stand':
                tags = (wants[a], wants[b])
            elif mode == 'lift':
                tags = (lifts[a], lifts[b])
            else:
                tags = tuple(withdraw(wants[u]) for u in order)
    else:
        check(mode in ('reclosed', 'undo_hold', 'undo_lift'), '未知轨迹结构')
        holds = {u: hold((u,), (c.cause1, c.cause2)[u])
                 for u in (order if mode == 'reclosed' else both())}
        if mode == 'undo_hold':
            tags = tuple(withdraw(holds[u]) for u in order)
        else:
            lifts = {u: lift(holds[u], u) for u in both()}
            if mode == 'reclosed':
                for u in both():
                    withdraw(lifts[u])
                tags = (holds[a], holds[b])
            else:
                tags = tuple(withdraw(lifts[u]) for u in order)
    if c.side and k >= 5:
        hold((2,), c.cause1)

    check(tags[0] < tags[1], '具名记录必须按时间出现')
    for name, i in zip(channel.names, tags):
        old = log[i]
        log[i] = Event(old.kind, channel.source.format(name) + old.text,
                       old.scope, old.ref, old.cause)
    return tuple(log), tags


def finish(prefix, tags, channel, side):
    i = tags[side]
    scope = prefix[i].scope
    if channel.action == 'lift':
        # 对一项跨对象限制，仅处理仍未解除的部分；局部解除不被覆盖。
        if len(scope) > 1:
            released = {u for e in prefix if e.kind == 'lift' and e.ref == i for u in e.scope}
            scope = tuple(u for u in scope if u not in released)
        check(len(scope) == 1, '解除对象不唯一')
    return Event(channel.action, channel.last.format(channel.names[side]), scope, i)


def digest(question_text, memories):
    # 摘要的输入不含真值、家族、选项位置标志或枚举序号。
    payload = json.dumps([question_text, memories], ensure_ascii=False, separators=(',', ':'))
    return sha256(payload.encode('utf-8')).hexdigest()[:32]


def build():
    rows, key = [], {}
    # 两位分别控制选项次序和指代布局。每列取遍四种组合，每行两轮互补。
    layout = (0, 2, 3, 1, 2, 3, 1, 0, 2, 1)
    for f, (family, cases) in enumerate(CASES.items()):
        check(len(cases) == len(CHANNELS) == 10, '题材数不对')
        for k, c in enumerate(cases):
            mode = MODES[family][k % 5]
            channel = CHANNELS[k]
            bits = f ^ layout[k]
            preferred = 'X' if bits & 1 else 'Y'
            fallback = 'Y' if preferred == 'X' else 'X'
            # 构造时的预期增减方向只用于平衡和断言。答案一律从完整事件图求出。
            enables = mode in ('hold', 'dual_hold', 'reclosed', 'undo_stand', 'undo_lift')
            order = (0, 1) if bool(bits & 2) == enables else (1, 0)
            prefix, tags = history(c, mode, k, order)
            q = question(c, preferred)
            base = [e.text for e in prefix]
            pair = digest(q, base)
            for name in channel.names:
                check(''.join(base).count(name) == 1 and name not in q, '指代必须唯一')
            check(c.custom != c.general and c.custom in ''.join(base), '缺少明确偏好')
            check(effective(prefix) == (set() if enables else {0, 1}), '末事件前状态错误')
            for side in (0, 1):
                last = finish(prefix, tags, channel, side)
                active = effective(prefix + (last,))
                check(active == {order[side if enables else 1 - side]}, '状态与局部变动不一致')
                gold = preferred if 0 in active else fallback
                memories = base + [last.text]
                ident = digest(q, memories)
                check(ident not in key, '重复题目或摘要碰撞')
                rows.append({'id': ident, 'question': q, 'memories': memories})
                key[ident] = {'gold': gold, 'pair': pair, 'family': family}

    rng = Random('remem24/independent-tracks/shuffle-v1')
    rng.shuffle(rows)
    validate(rows, key)
    return rows, key


def validate(rows, key):
    check(len(rows) == len(key) == 80, '题量错误')
    check(set(key) == {r['id'] for r in rows}, '答案键与盲题未一一对应')
    check(len({(r['question'], tuple(r['memories'])) for r in rows}) == 80, '内容重复')
    check(len({r['question'] for r in rows}) == 40, '问题未独立成对')
    pairs, counts, endings = {}, Counter(), Counter()
    forms = {c.last.format(name): (c, i) for c in CHANNELS for i, name in enumerate(c.names)}
    check(len(forms) == 20, '末句模板冲突')
    for row in rows:
        check(set(row) == {'id', 'question', 'memories'}, '盲题含额外字段')
        ident, q, mem = row['id'], row['question'], row['memories']
        check(type(q) is str and type(mem) is list and all(type(t) is str and t for t in mem), '文本格式错误')
        entry = key[ident]
        check(set(entry) == {'gold', 'pair', 'family'}, '私钥字段错误')
        gold, pair, family = entry['gold'], entry['pair'], entry['family']
        check(ident == digest(q, mem) and pair == digest(q, mem[:-1]), '摘要或公共前史错误')
        check(gold in ('X', 'Y') and family in CASES, '无效编码')
        # 从题面重新读出一般方案的位置，而非复用生成时的布局标志。
        default = q.split('一般方案是「', 1)[1].split('」', 1)[0]
        opts = {line[0]: line[2:] for line in q.splitlines() if line.startswith(('X：', 'Y：'))}
        check(set(opts) == {'X', 'Y'} and len(set(opts.values())) == 2 and default in opts.values(), '选项错误')
        preferred, = (code for code, text in opts.items() if text != default)
        check(f'「{opts[preferred]}」' in ''.join(mem[:-1]), '题面偏好无依据')
        pairs.setdefault(pair, []).append((row, entry))
        counts[family, preferred, gold] += 1
        endings[mem[-1], preferred, gold] += 1
    check(len(pairs) == 40, '配对数错误')
    for members in pairs.values():
        check(len(members) == 2, '每对恰有两题')
        (l, x), (r, y) = members
        check(x['family'] == y['family'] and x['gold'] != y['gold'], '配对答案或家族错误')
        a, b = l['memories'], r['memories']
        check(l['question'] == r['question'] and a[:-1] == b[:-1], '末句之前有差异')
        channel, i = forms[a[-1]]
        check(forms[b[-1]] == (channel, 1 - i) and len(a[-1]) == len(b[-1]), '末句非单引用替换')
    check(counts == Counter({(f, p, g): 5 for f in CASES for p in 'XY' for g in 'XY'}), '家族内映射或真值偏置')
    check(endings == Counter({(t, p, g): 1 for t in forms for p in 'XY' for g in 'XY'}), '末句泄露答案')


def main():
    if sys.argv[1:] not in ([], ['--check']):
        raise SystemExit('usage: trajectories.py [--check]')
    root = Path(__file__).absolute().parent
    blind = root / 'tracks.jsonl'
    secret = root / 'private' / 'tracks_key.json'
    rows, key = build()
    if not sys.argv[1:]:
        if any(p.exists() or p.is_symlink() for p in (blind, secret)):
            raise SystemExit('Output exists; use --check for read-only verification.')
        data = ''.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) + '\n' for r in rows)
        answers = json.dumps(key, ensure_ascii=False, indent=2, sort_keys=True) + '\n'
        with secret.open('xb') as out_key, blind.open('xb') as out_rows:
            out_key.write(answers.encode('utf-8'))
            out_rows.write(data.encode('utf-8'))

    actual = [json.loads(line) for line in blind.read_text(encoding='utf-8').splitlines()]
    actual_key = json.loads(secret.read_text(encoding='utf-8'))
    validate(actual, actual_key)
    check(actual == rows and actual_key == key, '磁盘数据与事件重放不符')
    print(f'OK: {len(actual)} unique tracks; {len(actual)//2} opposite-gold pairs; '
          '20 balanced endings; 20 pairs per option order')
    for family in CASES:
        gold = Counter(v['gold'] for v in actual_key.values() if v['family'] == family)
        print(f"{family}: X={gold['X']} Y={gold['Y']}")


if __name__ == '__main__':
    main()
