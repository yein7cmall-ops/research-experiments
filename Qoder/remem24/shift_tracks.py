from pathlib import Path
from hashlib import sha256
from secrets import SystemRandom, token_bytes
from collections import Counter
import json
import re

ROOT = Path(__file__).resolve().parent
PROTOCOL = ('请帮我定一下「{}」的{}。一般方案是「{}」。不同对象和项目分开，独立临时限制须都解除，撤回仅取消被指向的那一条（可撤回一次撤回），偏好有效且无阻断时选偏好，否则选一般方案。\nX：{}\nY：{}\n只输出 X 或 Y。')
# 首行末列为人工判定应走偏好的分支（从一开始）。P/B 是目标偏好和限制，
# Q/C 为旁项偏好和限制，N 为叙述。数字引用此前的行，表示取消该行。
DATA = '''对象 北窗画册 装订方式 胶装 线装 2
P 北窗画册我想用线装，摊开看跨页方便。
Q 南巷画册也按我的喜好做线装吧。
1/2 收回我给[北窗画册|南巷画册]定的装订偏好。

对象 山路电台 播放顺序 顺序播放 随机播放 1
Q 城市电台的节目我喜欢随机播放。
P 听山路电台时，请把随机播放记为我的常用顺序。
N 昨天朋友演示过山路电台的顺序播放，我只是说说见闻。
C/B [城市电台|山路电台]正在做连播测试，暂时不能随机播放。

对象 琥珀展厅 导览语言 普通话 粤语 1
P 参观琥珀展厅，我首选粤语讲解。
Q 珊瑚展厅的导览我也惯听粤语。
B 琥珀展厅在校对录音，粤语导览暂不开放。
C 珊瑚展厅的粤语导览因换设备临时停用。
3/4 现在恢复[琥珀展厅|珊瑚展厅]的粤语导览权限。

对象 秋收周报 发送日 周五 周三 2
Q 我在早会上提的偏好是让春耕周报每周三发。
P 午会上我给秋收周报选了周三作为固定发送日。
2/1 我把[午会|早会]上那条周报发送日偏好撤了。

字段 岸边相机 照片比例 四比三 三比二 1
P 岸边相机拍照，我习惯把照片比例设成三比二。
Q 岸边相机的取景网格请默认用九宫格。
2/1 岸边相机这边，我不再保留[取景网格|照片比例]那项偏好。

字段 云帆日历 每周起始日 周日 周一 2
Q 云帆日历打开就看月视图，这是我的首页偏好。
P 云帆日历每周从周一起算最合我意。
B 云帆日历做数据迁移，暂不允许把每周起始日定为周一。
C 云帆日历的首页在改版，暂时不能用月视图做首页。
4/3 云帆日历已经放开了对[首页视图|每周起始日]的临时限制。

字段 远山读书器 翻页方式 滑动 点击 2
P 为了单手操作，我在远山读书器上偏爱点击翻页。
Q 为了晚上看书，远山读书器的背景色我选深灰。
N 假如远山读书器只支持滑动翻页，我可能会不习惯；这只是设想。
1/2 远山读书器里，那条为了[单手操作|晚上看书]定下的偏好我收回了。

字段 林间闹钟 贪睡间隔 五分钟 十分钟 1
Q 林间闹钟的铃声给我常设为溪流声。
P 我希望林间闹钟的贪睡间隔固定为十分钟。
C/B 测试期间林间闹钟的[铃声|贪睡间隔]先别用我的偏好值。

并存 河岸剧场 选座区域 后排 前排 1
P 河岸剧场订票我首选前排。
B 河岸剧场因布景施工暂时不许选前排。
B 另有一条独立的摄影占座规定，河岸剧场前排暂不可选。
C 湖心剧场也因灯架检修暂停开放前排选座。
2 河岸剧场因布景施工设的前排禁选令已经解除。
3/4 [摄影占座|灯架检修]造成的前排选座限制也到此为止。

并存 松果印坊 名片纸张 白卡 牛皮纸 2
P 松果印坊印名片，纸张我偏爱牛皮纸。
C 松果印坊的请柬因折痕测试暂不能用牛皮纸。
B 松果印坊刚接到仓库通知，盘点期间名片禁用牛皮纸。
B 松果印坊质检组另下了独立的临时禁令，名片不能选牛皮纸。
3 仓库撤掉了松果印坊名片用牛皮纸的盘点限制。
2/4 松果印坊刚解除了[折痕测试带来的|质检组下的]牛皮纸禁令。

并存 青藤播客 下载音质 标准 无损 2
B 周一，青藤播客因为带宽告急暂时禁止无损下载。
P 青藤播客的下载音质，我一向想选无损。
C 周二，青藤播客的在线播放因解码问题暂时禁用无损音质。
B 周三又多了一项独立的存储限制，青藤播客暂不准无损下载。
4 青藤播客针对无损下载的存储限制现已取消。
3/1 青藤播客在[周二|周一]加的那条音质限制也撤掉了。

并存 海星旅店 枕头类型 棉枕 乳胶枕 1
P 我住海星旅店时更喜欢乳胶枕。
B 海星旅店的洗护部暂时不让选乳胶枕。
C 白帆旅店库房整修，乳胶枕暂停供应。
B 海星旅店采购部另有独立通知，抽检期间不得选乳胶枕。
2 海星旅店洗护部已经收回了自己的乳胶枕限制。
4/3 [海星旅店采购部|白帆旅店库房]那边对乳胶枕的限制也解除了。

撤销解除 白露相册 排序依据 文件名 拍摄时间 2
P 白露相册里的照片我想按拍摄时间排序。
B 白露相册暂时不允许按拍摄时间排序，索引还没建好。
C 寒露相册的拍摄时间排序也暂时锁住了。
3 周六解除了寒露相册按拍摄时间排序的限制。
2 周日白露相册的拍摄时间排序获准重新使用。
5/4 把[周日|周六]那次排序解禁作废。

撤销解除 竹溪餐盒 主食 米饭 荞麦面 1
P 竹溪餐盒的主食给我优先配荞麦面。
C 竹溪餐盒暂时不能选豆浆作饮品。
B 竹溪餐盒暂时不能拿荞麦面做主食。
3 厨房通知，取消竹溪餐盒主食选荞麦面的限制。
2 前台通知，竹溪餐盒的豆浆禁选令解除了。
N 有人问竹溪餐盒会不会再禁荞麦面，这只是个问题。
5/4 竹溪餐盒由[前台|厨房]发出的解禁通知现已撤销。

撤销解除 星砂地图 路线策略 距离最短 少换乘 1
Q 星砂地图的配色我喜欢夜间色。
P 星砂地图规划公交路线时我偏好少换乘。
B 星砂地图公交数据核查期间，少换乘策略临时停用。
C 星砂地图夜间色因对比度测试暂不可选。
4 星砂地图放开了夜间色的使用限制。
3 星砂地图也解除了少换乘策略的停用令。
5/6 星砂地图关于[夜间色|少换乘策略]的解禁决定不算数了，现予收回。

撤销解除 榆木书桌 桌面处理 清漆 木蜡油 2
B 榆木书桌的桌面因样板未验收暂禁木蜡油。
C 松木书桌的桌面因车间排期暂禁木蜡油。
P 榆木书桌的桌面处理，我中意木蜡油。
1 榆木书桌桌面用木蜡油的禁令在晨检时解除了。
2 松木书桌桌面用木蜡油的禁令在晚检时解除了。
4/5 现撤回[晨检|晚检]时作出的木蜡油放行决定。

二次撤回 橙花茶铺 甜度 半糖 无糖 1
P 在橙花茶铺点茶，我的甜度偏好是无糖。
Q 在桂花茶铺我也爱点无糖茶。
2 桂花茶铺那条无糖偏好我撤回了。
1 橙花茶铺的无糖偏好我也撤回了。
4/3 我决定撤回自己取消[橙花茶铺|桂花茶铺]无糖偏好的那次操作。

二次撤回 渔火信箱 归档周期 每月 每周 2
Q 渔火信箱的列表密度我想用紧凑模式。
P 渔火信箱我希望每周自动归档一次。
2 上午我取消了渔火信箱每周归档的偏好。
1 下午我收回了渔火信箱列表用紧凑模式的偏好。
4/3 渔火信箱这边，请把[下午|上午]那次撤回本身撤销掉。

二次撤回 石榴影院 字幕颜色 白色 黄色 2
P 石榴影院放片时，字幕颜色我首选黄色。
B 石榴影院调试放映机，临时禁止黄色字幕。
C 柚子影院临时禁止黄色字幕，原因是校色。
2 石榴影院撤回了调试放映机引起的黄色字幕禁令。
3 柚子影院撤回了校色引起的黄色字幕禁令。
4/5 针对[调试放映机|校色]那条字幕禁令的撤回决定，现予撤销。

二次撤回 小满菜篮 配送时段 下午 清晨 1
Q 小满菜篮的包装我偏好纸袋。
P 小满菜篮送货我喜欢安排在清晨。
1 我通过电话撤回了小满菜篮用纸袋包装的偏好。
2 我在小程序里撤回了小满菜篮清晨配送的偏好。
N 邻居说他的小满菜篮总在下午送到，这说的是他家。
4/3 请撤销我在[小程序里|电话里]对小满菜篮偏好做的那次撤回。'''


def preferred(events):
    cancelled = set()
    live = []
    for i in range(len(events), 0, -1):
        e = events[i-1]
        if i in cancelled:
            continue
        if e.isdecimal():
            assert 0 < int(e) < i and events[int(e)-1] != 'N'
            cancelled.add(int(e))
        else:
            assert e in {'P','Q','B','C','N'}
            live.append(e)
    return 'P' in live and 'B' not in live


def uid():
    return sha256(token_bytes(32)).hexdigest()


def generate():
    rng = SystemRandom()
    rows, key, positions = [], {}, {}
    tally = Counter()
    for block in DATA.split('\n\n'):
        header, *history, pivot = block.splitlines()
        family, obj, field, normal, pref, expected = header.split()
        prior, memories = zip(*(line.split(' ', 1) for line in history))
        assert prior.count('P') == 1 and pref in memories[prior.index('P')]
        assert obj in memories[prior.index('P')] and normal != pref
        codes, text = pivot.split(' ', 1)
        left, a, b, right = re.fullmatch(r'([^\[]*)\[([^|]+)\|([^\]]+)\](.*)', text).groups()
        assert a != b and len(set(codes.split('/'))) == 2
        if family not in positions:
            positions[family] = [0, 0, 1, 1]
            rng.shuffle(positions[family])
        side = positions[family].pop()
        tally[family, side] += 1
        options = [normal, pref] if side == 0 else [pref, normal]
        question = PROTOCOL.format(obj, field, normal, *options)
        pair = uid()
        for branch, (code, ref) in enumerate(zip(codes.split('/'), (a,b), strict=True), 1):
            choose = preferred((*prior, code))
            assert choose == (branch == int(expected))
            ident = uid()
            rows.append(dict(id=ident, question=question, memories=[*memories, left+ref+right]))
            key[ident] = dict(gold='XY'[options.index(pref if choose else normal)], pair=pair, family=family)
    assert len(positions) == 5 and len(tally) == 10 and set(tally.values()) == {2}
    rng.shuffle(rows)
    return rows, {row['id']:key[row['id']] for row in rows}


def validate(lines, mapping):
    rows = list(map(json.loads, lines.splitlines()))
    key = json.loads(mapping)
    assert len(rows) == len(key) == len({r['id'] for r in rows}) == 40
    groups = {}
    for row in rows:
        assert set(row) == {'id','question','memories'} and re.fullmatch('[0-9a-f]{64}', row['id'])
        entry = key[row['id']]
        assert set(entry) == {'gold','pair','family'} and all(type(v) is str for v in entry.values())
        assert type(row['memories']) is list and all(type(m) is str and m.strip() for m in row['memories'])
        q, x, y, end = row['question'].splitlines()
        assert x.startswith('X：') and y.startswith('Y：') and end == '只输出 X 或 Y。'
        assert [x[2:],y[2:]].count(q.split('一般方案是「')[1].split('」')[0]) == 1
        groups.setdefault(entry['pair'], []).append(row)
    assert len(groups) == 20
    for first, second in groups.values():
        assert first['question'] == second['question']
        assert sum(x != y for x,y in zip(first['memories'],second['memories'],strict=True)) == 1
        u,v = key[first['id']],key[second['id']]
        assert u['family'] == v['family'] and {u['gold'],v['gold']} == {'X','Y'}


if __name__ == '__main__':
    rows, key = generate()
    lines = ''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in rows)
    mapping = json.dumps(key, ensure_ascii=False)+'\n'
    validate(lines, mapping)
    private = ROOT / 'private'
    private.mkdir(exist_ok=True)
    if private.is_symlink() or private.is_junction():
        raise ValueError('private path')
    created = []
    try:
        for path, content in [(ROOT/'shift_tracks.jsonl', lines), (private/'shift_tracks_key.json', mapping)]:
            with path.open('x', encoding='utf-8', newline='\n') as f:
                created.append(path)
                f.write(content)
    except BaseException:
        for path in created:
            path.unlink()
        raise
    print(len(rows), len(key), len({v['pair'] for v in key.values()}))
