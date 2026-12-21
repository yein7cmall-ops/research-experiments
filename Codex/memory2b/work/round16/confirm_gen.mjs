import { writeFileSync, readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

const rows = [];
const pair = (fact, gold, why, yes, no, targetFirst, yesFirst) =>
  (yesFirst ? [yes, no] : [no, yes]).map(other =>
    ['direct', gold, why, ...(targetFirst ? [fact, other] : [other, fact])]);

function group(number, target, other, claim, ...cases) {
  const group = 'V' + String(number).padStart(2, '0');
  const lang = number <= 6 ? 'zh' : 'en';
  assert.equal(cases.length, 6);
  assert(!target.toLowerCase().includes(other.toLowerCase()));
  assert(!other.toLowerCase().includes(target.toLowerCase()));
  assert(claim.includes(target) && !claim.includes(other));
  const local = cases.map(([kind, gold, why, ...sentences], i) => {
    const id = group + '-' + (i + 1);
    assert(['direct', 'proxy', 'alias', 'reference', 'update'].includes(kind));
    assert(['T', 'F', 'U'].includes(gold));
    assert(why && sentences.length >= 2);
    assert(sentences.every(s => s.trim() === s && /[。.!?！？]$/.test(s)));
    assert(sentences.some(s => s.includes(target)) && sentences.some(s => s.includes(other)));
    return {id, group, lang, target, other, claim, sentences, gold, kind, why};
  });
  for (const i of [0, 2]) {
    const a = local[i], b = local[i + 1];
    assert.equal(a.kind, 'direct');
    assert.equal(b.kind, 'direct');
    assert.equal(a.gold, b.gold);
    assert.equal(a.sentences.length, 2);
    const changes = a.sentences.map((s, j) => s !== b.sentences[j]);
    assert.equal(changes.filter(Boolean).length, 1);
    const k = changes.indexOf(true);
    assert(a.sentences[1-k].includes(target) && !a.sentences[1-k].includes(other));
    for (const row of [a,b]) assert(row.sentences[k].includes(other) && !row.sentences[k].includes(target));
  }
  assert((local[0].gold === 'U') !== (local[2].gold === 'U'));
  assert(local.slice(4).every(row => row.kind !== 'direct'));
  rows.push(...local);
}

group(1, '青松餐桌', '琥珀书柜', '青松餐桌可以送货上楼。',
  ...pair('青松餐桌的运费已经算进总价了。', 'U', '运费入账不能说明是否送上楼。', '琥珀书柜可以送货上楼。', '琥珀书柜不可以送货上楼。', true, false),
  ...pair('店员确认青松餐桌能送到楼上的家门口。', 'T', '餐桌可送到楼上家门口。', '琥珀书柜有送货上楼的服务。', '琥珀书柜没有送货上楼的服务。', false, true),
  ['alias', 'T', '方桌指的就是青松餐桌。', '送货单上把青松餐桌简写成了“方桌”，把琥珀书柜简写成了“大柜”。', '师傅说方桌可以送上楼，大柜只能送到楼下。'],
  ['proxy', 'U', '客服只答了书柜的配送范围。', '我问客服青松餐桌能不能送上楼。', '客服只说琥珀书柜可以送上楼。']);

group(2, '次卧飘窗', '书房地台', '次卧飘窗已经封好边了。',
  ...pair('师傅说次卧飘窗还没封边。', 'F', '次卧飘窗尚未封边。', '书房地台已经封好边了。', '书房地台还没封好边。', true, true),
  ...pair('次卧飘窗的尺寸我刚核对过。', 'U', '核对尺寸没有交代封边进度。', '书房地台的封边做完了。', '书房地台的封边没做完。', false, false),
  ['reference', 'T', '前者指次卧飘窗，已封边。', '我依次看了次卧飘窗和书房地台。', '前者已经封好边了，后者还没封边。'],
  ['update', 'F', '领班更正后确认飘窗还没封边。', '领班早上说次卧飘窗和书房地台都封好边了。', '刚才他更正了，书房地台封好了，次卧飘窗还没封边。']);

group(3, '松港快线', '梨湾专线', '松港快线周日停靠南站。',
  ...pair('时刻表上写着松港快线周六停靠南站。', 'U', '周六的停站信息不能确定周日安排。', '梨湾专线周日停靠南站。', '梨湾专线周日不停靠南站。', false, true),
  ...pair('松港快线到了周日就不在南站停了。', 'F', '明确说明周日不停南站。', '梨湾专线周日在南站停车。', '梨湾专线周日不在南站停车。', true, false),
  ['proxy', 'T', '站务员实际确认的是松港快线。', '我向站务员打听梨湾专线周日停不停南站。', '他听岔了，答的是松港快线周日停靠南站。'],
  ['update', 'F', '新时刻表取消了松港快线周日的南站停靠。', '旧时刻表上，松港快线和梨湾专线周日都停南站。', '按刚生效的新时刻表，周日梨湾专线照常停南站，松港快线不再停南站。']);

group(4, '云朵洗衣店', '白帆洗衣店', '云朵洗衣店提供上门取衣服务。',
  ...pair('云朵洗衣店可以派人到家里取衣服。', 'T', '店家可以到家里取衣。', '白帆洗衣店提供上门取衣服务。', '白帆洗衣店不提供上门取衣服务。', false, false),
  ...pair('云朵洗衣店能把洗好的衣服送回家。', 'U', '送回洗好的衣服与上门取衣是两项服务。', '白帆洗衣店能上门取衣。', '白帆洗衣店不能上门取衣。', true, true),
  ['alias', 'F', '蓝招牌那家指云朵洗衣店，只在店里收衣。', '小区里管云朵洗衣店叫“蓝招牌”，管白帆洗衣店叫“红招牌”。', '红招牌可以上门取衣，蓝招牌只在店里收衣服。'],
  ['reference', 'T', '后一家指云朵洗衣店，可以上门取衣。', '我刚才先问了白帆洗衣店，又问了云朵洗衣店。', '第一家不接上门取衣的单子，后一家可以上门取衣。']);

group(5, '海报组', '音响组', '海报组已经交了预算表。',
  ...pair('我收到了海报组的人员名单。', 'U', '交人员名单未说明是否交了预算表。', '音响组的预算表交了。', '音响组的预算表没交。', true, true),
  ...pair('海报组说预算表还没交。', 'F', '海报组明确说尚未提交。', '音响组已经交了预算表。', '音响组还没交预算表。', false, false),
  ['proxy', 'U', '会计只确认了音响组的提交情况。', '我发消息问会计，海报组交预算表了吗？', '会计只回了一句，音响组已经交了预算表。'],
  ['reference', 'F', '第二个组指海报组，尚未交表。', '我按顺序登记了音响组和海报组。', '第一个组交了预算表，第二个组还没交。']);

group(6, '枫林球馆', '河口球馆', '枫林球馆今晚对外开放。',
  ...pair('枫林球馆今晚正常对外开放。', 'T', '枫林球馆今晚正常开放。', '河口球馆今晚对外开放。', '河口球馆今晚不对外开放。', false, true),
  ...pair('枫林球馆明晚会对外开放。', 'U', '明晚的安排不能确定今晚是否开放。', '河口球馆今晚接待公众。', '河口球馆今晚不接待公众。', true, false),
  ['alias', 'T', '老馆指枫林球馆，今晚开放。', '球友们把枫林球馆叫作“老馆”，把河口球馆叫作“新馆”。', '群里刚发了通知，今晚新馆闭馆，老馆照常对外开放。'],
  ['update', 'F', '最新通知取消了枫林球馆今晚的开放。', '上午的通知说枫林球馆和河口球馆今晚都对外开放。', '下午场地方改了通知，枫林球馆今晚临时闭馆，河口球馆照常开放。']);

group(7, 'Hazel Tote', 'Orchid Satchel', 'The Hazel Tote has a zippered pocket.',
  ...pair('The Hazel Tote has a zipper across the top of the bag.', 'U', '包口有拉链不能说明口袋是否有拉链。', 'The Orchid Satchel has a zippered pocket.', 'The Orchid Satchel has no zippered pocket.', false, false),
  ...pair('None of the pockets on the Hazel Tote have zippers.', 'F', '所有口袋都没有拉链。', 'There is a zippered pocket on the Orchid Satchel.', 'There is no zippered pocket on the Orchid Satchel.', true, true),
  ['proxy', 'U', '店员只说明了另一款包的口袋。', 'I asked whether the Hazel Tote had a zippered pocket.', 'The clerk only told me that the Orchid Satchel has one.'],
  ['alias', 'F', '帆布包指 Hazel Tote，口袋都没有拉链。', 'The shop lists the Hazel Tote as the Canvas Bag and the Orchid Satchel as the Leather Bag.', 'The Leather Bag has a zippered pocket, but the Canvas Bag has none.']);

group(8, 'Maple Street', 'Garden Lane', 'Maple Street is closed to cars today.',
  ...pair('Maple Street is off limits to cars today.', 'T', '今天禁止汽车驶入目标街道。', 'Garden Lane is closed to cars today.', 'Garden Lane is not closed to cars today.', true, false),
  ...pair('The city resurfaced Maple Street last month.', 'U', '上月铺路未说明今天是否封路。', 'Cars can use Garden Lane today.', 'Cars cannot use Garden Lane today.', false, true),
  ['update', 'F', '最新更正明确说今天汽车可以通行。', 'The first bulletin said Maple Street and Garden Lane would both be closed to cars today.', 'The city has since corrected it and confirmed that Maple Street is open to cars today, while Garden Lane is closed.'],
  ['reference', 'T', '第二条街指 Maple Street，今天禁止汽车驶入。', 'The two streets on my route are Garden Lane and Maple Street, in that order.', 'The first is open to cars today, and the second is closed to cars today.']);

group(9, 'Wren Studio', 'Juniper Hall', 'Wren Studio has a projector.',
  ...pair('Wren Studio has a pull-down screen.', 'U', '配有幕布未说明是否有投影仪。', 'Juniper Hall has a projector.', 'Juniper Hall has no projector.', true, false),
  ...pair('There is a projector in Wren Studio.', 'T', '目标场地内有投影仪。', 'Juniper Hall comes with a projector.', 'Juniper Hall does not come with a projector.', false, true),
  ['proxy', 'F', '接待员实际答的是 Wren Studio 没有投影仪。', 'I asked the receptionist if Juniper Hall had a projector.', 'She misheard me and said that Wren Studio has no projector.'],
  ['update', 'T', '更正后的设备清单确认目标场地有投影仪。', 'The old equipment list showed no projector in either Wren Studio or Juniper Hall.', 'The corrected list confirms that Wren Studio has a projector and Juniper Hall still has none.']);

group(10, 'Millbrook Dental', 'Lakeview Dental', 'Millbrook Dental accepts walk-ins.',
  ...pair('Millbrook Dental only sees patients with appointments.', 'F', '目标诊所只接待已预约的患者。', 'Lakeview Dental accepts walk-ins.', 'Lakeview Dental does not accept walk-ins.', false, true),
  ...pair('Millbrook Dental opens at nine on Saturdays.', 'U', '周六营业时间未说明可否免预约。', 'Lakeview Dental sees patients without appointments.', 'Lakeview Dental does not see patients without appointments.', true, false),
  ['alias', 'T', '车站旁边的诊所指 Millbrook Dental，接受免预约就诊。', 'We call Millbrook Dental the station clinic and Lakeview Dental the park clinic.', 'The station clinic accepts walk-ins, but the park clinic requires an appointment.'],
  ['reference', 'F', '第一家诊所指 Millbrook Dental，不接受免预约就诊。', 'I called Millbrook Dental first and Lakeview Dental second.', 'The first clinic does not accept walk-ins, but the second one does.']);

group(11, 'North Crew', 'Ridge Crew', 'The North Crew has booked a van for Friday.',
  ...pair('The North Crew has booked a van for Thursday.', 'U', '周四的预订没有说明周五的安排。', 'The Ridge Crew has booked a van for Friday.', 'The Ridge Crew has not booked a van for Friday.', false, true),
  ...pair('The North Crew has a confirmed van booking for Friday.', 'T', '目标小组已确认周五的车辆预订。', 'The Ridge Crew has a van reservation for Friday.', 'The Ridge Crew has no van reservation for Friday.', true, false),
  ['proxy', 'U', '调度员只回答了另一组的预订情况。', 'I asked dispatch whether the North Crew had booked a van for Friday.', 'All I got back was that the Ridge Crew had not booked a van for Friday.'],
  ['reference', 'T', '后一个小组指 North Crew，已预订。', 'The dispatcher checked the Ridge Crew and then the North Crew.', 'The former has no van booking for Friday, but the latter has already booked a van for Friday.']);

group(12, 'Coral Suite', 'Willow Loft', 'The Coral Suite has a private balcony.',
  ...pair('The Coral Suite has no balcony at all.', 'F', '目标套房没有任何阳台。', 'The Willow Loft has a private balcony.', 'The Willow Loft has no private balcony.', true, true),
  ...pair('The Coral Suite overlooks the courtyard.', 'U', '窗外景观未说明有无私人阳台。', 'The Willow Loft comes with a private balcony.', 'The Willow Loft does not come with a private balcony.', false, false),
  ['alias', 'F', '12 号房指 Coral Suite，没有私人阳台。', 'The front desk lists the Coral Suite as Room 12 and the Willow Loft as Room 18.', 'Room 18 has a private balcony, but Room 12 has no private balcony.'],
  ['update', 'T', '修正后的房源信息确认目标套房有私人阳台。', 'The original listing said only the Willow Loft had a private balcony and the Coral Suite had none.', 'The host corrected the listing this morning and confirmed that the Coral Suite has a private balcony and the Willow Loft does not.']);

assert.equal(rows.length, 72);
assert.equal(new Set(rows.map(r => r.id)).size, 72);
assert.equal(new Set(rows.map(r => r.sentences.join(' '))).size, 72);
const count = key => Object.fromEntries([...new Set(rows.map(r => r[key]))].map(v =>
  [v, rows.filter(r => r[key] === v).length]));
assert.deepEqual(count('lang'), {zh:36, en:36});
assert.deepEqual(count('kind'), {direct:48, alias:6, reference:6, update:6, proxy:6});
const dest = new URL('confirm.json', import.meta.url);
writeFileSync(dest, JSON.stringify(rows, null, 2) + '\n', 'utf8');
assert.deepEqual(JSON.parse(readFileSync(dest, 'utf8')), rows);
console.log(JSON.stringify({total: rows.length, languages:count('lang'), kinds:count('kind'), labels:count('gold')}));
