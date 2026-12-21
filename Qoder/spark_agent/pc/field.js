const Field = (() => {
  'use strict';

  const costs = [2, 1, 3];
  const delay = 3;
  const reward = 3;

  function checkSeed(seed) {
    if (!Number.isInteger(seed) || seed < 1 || seed > 2147483647) {
      throw new RangeError('seed must be an integer in 1..2147483647');
    }
  }

  function create(seed) {
    checkSeed(seed);
    return { seed, t: 0, energy: 24, pending: [] };
  }

  function mix32(x) {
    x = Math.imul(x ^ (x >>> 16), 0x7feb352d);
    x = Math.imul(x ^ (x >>> 15), 0x846ca68b);
    return x ^ (x >>> 16);
  }

  // Four separate counters per station (a, b, c, noise); 12 is global.
  // Mix the high bits of t into the key rather than truncating the clock.
  function word(seed, t, channel) {
    const high = Math.floor(t / 0x10000000);
    const key = mix32((seed + 0x9e3779b9) ^ mix32(high));
    const counter = (t << 4) | channel;
    return mix32(mix32(counter) + key) >>> 0;
  }

  function sense({ seed, t }, j) {
    checkSeed(seed);
    if (!Number.isSafeInteger(t) || t < 0) throw new RangeError('invalid t');
    if (!Number.isInteger(j) || j < 0 || j > 2) throw new RangeError('invalid station');
    const base = 4 * j;
    return {
      a: word(seed, t, base) >>> 31,
      b: word(seed, t, base + 1) >>> 31,
      c: word(seed, t, base + 2) >>> 31
    };
  }

  function target(world, j, law) {
    const { a, b, c } = sense(world, j);
    switch (law) {
      case 'a': return a;
      case 'b': return b;
      case 'c': return c;
      case '!a': return 1 ^ a;
      case '!b': return 1 ^ b;
      case '!c': return 1 ^ c;
      case 'a^b': return a ^ b;
      case 'b^c': return b ^ c;
      case 'a^c': return a ^ c;
      case 'noise': return word(world.seed, world.t, 4 * j + 3) >>> 31;
      default: throw new RangeError('invalid law');
    }
  }

  function settle(world, j, law, flip = false) {
    if (typeof flip !== 'boolean') throw new TypeError('flip must be boolean');
    const y = target(world, j, law) ^ Number(flip);
    const { seed, t, energy, pending } = world;
    if (!Number.isSafeInteger(t + delay)) throw new RangeError('clock overflow');
    if (!Number.isInteger(energy) || energy < 0 || energy > 32) {
      throw new RangeError('invalid energy');
    }
    // One action per step and a fixed delay imply at most one payment per date.
    if (!Array.isArray(pending) || pending.length > delay) throw new TypeError('invalid pending');
    let last = t - 1;
    for (const payment of pending) {
      if (!payment || !Number.isSafeInteger(payment.at) || payment.at <= last ||
          payment.at >= t + delay || payment.amount !== reward) {
        throw new RangeError('invalid payment');
      }
      last = payment.at;
    }

    const cost = costs[j];
    const due = pending[0]?.at === t ? pending.shift().amount : 0;
    const scheduled = y * reward;
    if (scheduled) pending.push({ at: t + delay, amount: scheduled });
    const event = word(seed, t, 12) < 0x04000000 ? -5 : 0; // 1/64
    world.energy = Math.max(0, Math.min(32, energy + 1 - cost + due + event));
    world.t = t + 1;
    return { y, cost, due, energy: world.energy, scheduled, event };
  }

  return { create, sense, settle };
})();
if (typeof module !== 'undefined') module.exports = Field;
