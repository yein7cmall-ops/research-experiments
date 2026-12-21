;(() => {
  'use strict';
  const pane = document.getElementById('feedbackPane');
  if (!pane) return;
  const el = id => pane.querySelector('#fb' + id);
  const seed = el('Seed'), history = el('History'), cut = el('Cut'), step = el('Step');
  const stops = [...el('Stops').querySelectorAll('button[data-step]')];
  const {groups, gates, firstExamples} = feedbackData;
  const articles = English.tasks[0], topics = ['冠词', '过去式', '复数'];
  const historyNames = {'1': '正向', '0': '无关', '-1': '反向'};
  const signed = (n, digits = 0) => (n > 0 ? '+' : '') + n.toFixed(digits);
  const phrase = item => `${articles.options[item.y]} ${item.word}`;
  function add(parent, tag, text = '') {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.appendChild(node);
    return node;
  }

  const groupRows = groups.map(g => {
    const tr = add(el('Groups'), 'tr');
    for (const value of [historyNames[g.history], g.correct ? '猜对' : '猜错', g.n,
      signed(g.early.mean, 3), signed(g.late.mean, 3), signed(g.final.mean, 5),
      `${g.final.down} / ${g.final.equal} / ${g.final.up}`]) add(tr, 'td', value);
    return tr;
  });
  const verdict = passed => passed ? '通过' : '未通过';
  const positive = groups.find(g => g.history === 1 && g.correct);
  el('Gates').textContent = `首猜正确时，早期选择随强化史改变（${verdict(gates.contingent)}）。正向组前 24 步平均多练 ${positive.early.mean.toFixed(2)} 次，后 96 步有 ${positive.late.equal}/${positive.n} 例练习次数相同（持续偏好${verdict(gates.persistent)}）。早期练过的词仍能影响终测，${positive.final.down} 例误差下降，${positive.final.up} 例反而上升（总体改善${verdict(gates.benefit)}）。`;

  // Each intervention starts with School's own copy of the post-answer state.
  function trace(q, arm, name) {
    const {s, value} = School.intervene(q, arm);
    const firstChoice = Student.motor(s).j;
    const frames = [{count: 0, loss: School.score(s, q.target, 0).loss}];
    for (let t = 1; t <= 192; t++) {
      const row = School.practice(q, s), prev = frames[t - 1];
      // Only a visit to the article site updates its prediction weights.
      const loss = row.focus ? School.score(s, q.target, 0).loss : prev.loss;
      frames.push({row, count: prev.count + Number(row.focus), loss});
    }
    return {name, value, firstChoice, frames};
  }

  let world, branches;
  function render() {
    const t = Number(step.value), start = Math.max(1, t - 23);
    el('At').textContent = `第 ${t} / 192 步`;
    el('Prev').disabled = t === 0;
    el('Next').disabled = t === 192;
    el('Action').textContent = t ? '当步行动' : '下一步选择';
    const body = el('Live');
    body.replaceChildren();
    for (const branch of branches) {
      const {row, count, loss} = branch.frames[t];
      const tr = add(body, 'tr');
      add(tr, 'td', branch.name);
      const topic = world.sites[t ? row.j : branch.firstChoice];
      const task = English.tasks[topic];
      const action = add(tr, 'td', t ? `${topics[topic]} · ${row.word}` : topics[topic]);
      if (t) add(action, 'small', `预测 ${task.options[1]} ${(100 * row.p).toFixed(1)}% · 答案 ${task.options[row.y]}`);
      const visits = add(tr, 'td', `${count} 次`);
      const tape = add(visits, 'div');
      tape.className = 'fbTrace';
      tape.setAttribute('aria-hidden', 'true');
      for (let i = start; i < start + 24; i++) {
        const tick = add(tape, 'i');
        if (i > t) tick.className = 'fbEmpty';
        else if (branch.frames[i].row.focus) tick.className = 'fbHit';
      }
      add(tr, 'td', loss.toFixed(5));
    }
    const band = t ? `色条为第 ${start}–${t} 步，绿色是冠词，灰色是其他任务。` : '第 0 步尚未自由练习。';
    el('Legend').textContent = `${band}累计只计自由练习。留出误差是 ${articles.test.length} 个未训练冠词题的平均平方误差（Brier），越低越好。`;
    const [base, mark] = branches.map(b => b.frames);
    const diff = i => mark[i].count - base[i].count;
    const lossDiff = i => mark[i].loss - base[i].loss;
    let previous = 0;
    for (const button of stops) {
      const end = Number(button.dataset.step);
      button.setAttribute('aria-pressed', String(end === t));
      const visits = end ? `本段 ${signed(diff(end) - diff(previous))} 次 · ` : '';
      button.querySelector('span').textContent = `${visits}误差 ${signed(lossDiff(end), 5)}`;
      previous = end;
    }
    const delta = lossDiff(t);
    const result = delta > 0 ? '误差更高' : delta < 0 ? '误差更低' : '误差相同';
    el('Delta').textContent = `${cut.checked ? '已切断标记。' : ''}第 ${t} 步：冠词累计 ${signed(diff(t))} 次，留出误差差值 ${signed(delta, 5)}（${result}）。`;
  }

  function recalculate() {
    const h = Number(history.value);
    const n = seed.validity.valid ? seed.valueAsNumber : world.seed;
    world = School.create(n, h, Boolean(n % 2));
    branches = [trace(world, 'neutral', '中性'), trace(world, cut.checked ? 'cut' : 'mark', cut.checked ? '标记已切断' : '标记'), trace(world, 'contrast', '对照样例')];
    const {event, p, guess, correct} = world.first;
    el('Guess').textContent = `${n} · 首题 ___ ${event.word}　猜 ${articles.options[guess]}（${p * 100}%），${correct ? '猜对' : '猜错'}。三条分支都先看到正确答案 ${phrase(event)}。`;
    el('Context').textContent = `中性不加信号。标记只改变冠词任务的选择价值（本次 ${signed(branches[1].value)}），不直接改词权重。对照样例（contrast）只多给一条带相反标签的例子「${phrase(world.contrast)}」，不是语言讲解。此后不再给标记。`;
    groups.forEach((g, i) => groupRows[i].setAttribute('aria-current', String(g.history === h && g.correct === correct)));
    render();
  }

  function jump(t) {
    step.value = String(t);
    render();
  }
  function example(n, t) {
    seed.value = String(n);
    history.value = '1';
    cut.checked = false;
    step.value = String(t);
    recalculate();
  }
  seed.addEventListener('input', recalculate);
  seed.addEventListener('change', () => {
    if (!seed.validity.valid) seed.value = String(world.seed);
    else if (seed.valueAsNumber !== world.seed) recalculate();
  });
  history.addEventListener('change', recalculate);
  cut.addEventListener('change', recalculate);
  step.addEventListener('input', render);
  step.addEventListener('change', render);
  el('Prev').addEventListener('click', () => jump(Number(step.value) - 1));
  el('Next').addEventListener('click', () => jump(Number(step.value) + 1));
  for (const button of stops) button.addEventListener('click', () => jump(button.dataset.step));
  el('Counter').addEventListener('click', () => example(firstExamples.worse, 192));
  el('First').addEventListener('click', () => example(firstExamples.first, 24));
  example(firstExamples.first, 24);
})();
