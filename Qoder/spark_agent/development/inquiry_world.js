const InquiryWorld = (() => {
  'use strict';

  const BUDGET = 32;
  const SENSOR_COST = 3;
  // Each set bit participates in the XOR. Zero denotes independent noise.
  const masks = {
    single: [1, 2, 4], pair: [3, 5, 6], triple: [7], hidden: [9, 10, 12], noise: [0]
  };

  // 32-bit avalanche mixer; the additive generator also works with state zero.
  function mix(x) {
    x = Math.imul(x ^ (x >>> 16), 0x85ebca6b);
    x = Math.imul(x ^ (x >>> 13), 0xc2b2ae35);
    return (x ^ (x >>> 16)) >>> 0;
  }

  function seedWord(seed) {
    if (Number.isSafeInteger(seed)) return mix(seed ^ mix(Math.floor(seed / 0x100000000)));
    if (typeof seed !== 'string' || !seed.length) throw new TypeError('Invalid seed');
    let h = 0x811c9dc5;
    for (let i = 0; i < seed.length; i++) h = Math.imul(h ^ seed.charCodeAt(i), 0x01000193);
    return mix(h);
  }

  function nextBit(world, key) {
    world[key] = (world[key] + 0x9e3779b9) >>> 0;
    return mix(world[key]) >>> 31;
  }

  // The host keeps this JSON snapshot private. Only publicView and ask outputs
  // are observations; no closures or external random state are needed to resume.
  function create(seed, kind = 'single') {
    if (typeof kind !== 'string' || !Object.prototype.hasOwnProperty.call(masks, kind)) {
      throw new RangeError('Invalid world kind');
    }
    const s = seedWord(seed);
    const options = masks[kind];
    const choice = mix(s ^ 0x243f6a88 ^ options[0]);
    return {
      visible: 3, remaining: BUDGET, t: 0,
      mask: options[choice % options.length], flip: choice >>> 31,
      dState: mix(s ^ 0x13198a2e), noiseState: mix(s ^ 0xa4093822)
    };
  }

  function publicView(world) {
    const { visible, remaining } = world;
    return { visible, remaining, paid: BUDGET - remaining };
  }

  function checkCode(code, limit) {
    if (!Number.isInteger(code) || code < 0 || code >= limit) {
      throw new RangeError(`Expected an integer code in 0..${limit - 1}`);
    }
  }

  function grade(world, code) {
    checkCode(code, 16);
    if (!world.mask) return 0.5;
    const x = code & world.mask;
    return ((x ^ (x >>> 1) ^ (x >>> 2) ^ (x >>> 3)) & 1) ^ world.flip;
  }

  function ask(world, code) {
    checkCode(code, 1 << world.visible);
    if (world.remaining < 1) throw new RangeError('Budget exhausted');
    if (world.visible === 3) code |= nextBit(world, 'dState') << 3;
    world.remaining--;
    world.t++;
    return world.mask ? grade(world, code) : nextBit(world, 'noiseState');
  }

  function unlock(world) {
    if (world.visible === 4 || world.remaining < SENSOR_COST) return false;
    world.remaining -= SENSOR_COST;
    world.visible = 4;
    return true;
  }

  function reverse(world) {
    if (world.mask) world.flip ^= 1;
  }

  return { create, publicView, ask, unlock, grade, reverse };
})();
if (typeof module !== 'undefined') module.exports = InquiryWorld;
