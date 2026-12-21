function drawProbe(){
 const cells={original:'保留原回复与纠正',neutral:'只换成中性回复',plain:'只去掉纠正提示',both:'同时改两处'};
 const w=find('walk'),pr=D.probe;
 $('probe').innerHTML=card('<div class="caption">01　/　谁说了那两句话</div><h2>去掉错误示范，仍然没答全</h2><p>背景里写的是“我让他别看手机”和“我还跟他直说过”。两件事的说话人都是用户。逐条读完 4 种设置、4 种问法组合，没有一条同时说对两件事。</p><div class="sp"></div>'+details('核对原始背景',w.earlier.map(s=>text(s)).join('')+text(w.last))+'<div class="sp"></div><select class="full" aria-label="选择说话人对照" id="cell">'+Object.entries(cells).map(([k,v])=>option(k,v)).join('')+'</select><div id="pv"></div><div class="note">第一组沿用续聊测试的 4 条结果，另外 12 条为新增对照。中性回复改变了内容和长度。这里只能看出改法不够，无法由这一个场景确定根因。</div>')+
 card('<div class="caption">02　/　同样的话，改变最后一行</div><h2>加上“助手：”后，8 条里有 7 条变了</h2><p>把拾忆第二次续聊的完整输入原样保留，只在末尾另起一行加上“助手：”。回答发生变化并不代表变好。例如，问项目方向时，它还是逐字索要背景。</p><div class="sp"></div><select id="suf" class="full" aria-label="选择对话格式对照">'+D.moments.map(m=>option(m.id,m.name)).join('')+'</select><div id="sv"></div><div class="note warning">这是看到复述现象后追加的 8 条测试。只变提示的结尾，没有训练，也没有重新生成前面几轮。</div>');
 function walk(){
  let c=$('cell').value,neutral=['neutral','both'].includes(c),direct=['plain','both'].includes(c);
  $('pv').innerHTML=rail('前一条回复',neutral?pr.neutral:w.responses.product.text)+rail('模拟提问',direct?pr.plain:D.turns.walk[0])+keys.map(a=>{const v=D.controls.walk[c][a];return rail(labels[a],v.text,v.truncated?'到达生成上限，原文保留。':'')}).join('');
 }
 function suffix(){
  let k=$('suf').value,v=D.controls.suffix[k],original=D.results[k].product[1];
  $('sv').innerHTML=rail('第二次模拟续聊',D.turns[k][1])+rail('原格式',original.text)+rail('加上角色标记',v.text,v.text===original.text?'与原格式逐字相同。':'文字有变化。');
 }
 $('cell').onchange=walk;$('suf').onchange=suffix;$('suf').value='change';walk();suffix();
}
init();
