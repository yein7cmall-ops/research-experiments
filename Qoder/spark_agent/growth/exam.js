const Exam = (() => {
  const laws = new Map([
    ['a', x => x.a], ['b', x => x.b], ['c', x => x.c],
    ['!a', x => 1 - x.a], ['!b', x => 1 - x.b], ['!c', x => 1 - x.c],
    ['a^b', x => x.a ^ x.b], ['a^c', x => x.a ^ x.c], ['b^c', x => x.b ^ x.c],
    ['noise', () => 0.5]
  ]);

  function grade(law, predict) {
    const truth = laws.get(law);
    if (!truth) throw new RangeError('Unsupported law');
    if (typeof predict !== 'function') throw new TypeError('Expected a prediction function');

    let loss = 0, hits = 0, ambiguous = 0;
    for (let i = 0; i < 8; i++) {
      const input = { a: i >> 2, b: (i >> 1) & 1, c: i & 1 };
      const q = truth(input);
      const p = predict(input);
      if (!Number.isFinite(p) || p < 0 || p > 1) {
        throw new RangeError('Prediction must be a finite number in [0, 1]');
      }
      loss += (p - q) ** 2 + q * (1 - q);
      if (p === 0.5) ambiguous++;
      hits += p === 0.5 ? 0.5 : p > 0.5 ? q : 1 - q;
    }
    const brier = loss / 8;
    const excess = brier - (law === 'noise' ? 0.25 : 0);
    return { n: 8, brier, excess, hits, ambiguous };
  }

  return { grade };
})();
if (typeof module !== 'undefined') module.exports = Exam;
