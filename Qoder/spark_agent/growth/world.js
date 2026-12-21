const World=(()=>{
  'use strict';
  function check(name, value, min, max) {
    if (!Number.isInteger(value)) throw new TypeError(`${name} must be an integer`);
    if (value < min || value > max) throw new RangeError(`${name} outside ${min}..${max}`);
  }

  function mix(x) {
    x = Math.imul(x ^ (x >>> 16), 0x7feb352d);
    x = Math.imul(x ^ (x >>> 15), 0x846ca68b);
    return x ^ (x >>> 16);
  }

  function address(seed, t, channel) {
    check('seed', seed, 1, 0x7fffffff);
    check('t', t, 0, 4095);
    check('channel', channel, 0, 2);
    // Mix the packed coordinate before applying the four domain tags.
    return mix(mix(seed) ^ mix(0x80000000 | (t << 2) | channel));
  }

  function inputs(key) {
    return {a: mix(key) >>> 31, b: mix(key ^ 1) >>> 31, c: mix(key ^ 2) >>> 31};
  }

  function sense(seed, t, channel) {
    if (arguments.length !== 3) throw new TypeError('Expected 3 arguments');
    return inputs(address(seed, t, channel));
  }

  function outcome(seed, t, channel, law) {
    if (arguments.length !== 4) throw new TypeError('Expected 4 arguments');
    const key = address(seed, t, channel);
    if (law === 'noise') return mix(key ^ 3) >>> 31;
    const {a, b, c} = inputs(key);
    switch (law) {
      case 'a': return a;
      case 'b': return b;
      case 'c': return c;
      case '!a': return 1 - a;
      case '!b': return 1 - b;
      case '!c': return 1 - c;
      case 'a^b': return a ^ b;
      case 'a^c': return a ^ c;
      case 'b^c': return b ^ c;
      default: throw new TypeError('Invalid law');
    }
  }

  return {sense,outcome};
})();
if(typeof module!=='undefined')module.exports=World;
