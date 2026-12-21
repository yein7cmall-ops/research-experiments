const References=(()=>{
  'use strict';

  // 只接收有权使用、已脱敏的纯文本摘录。公开性和出处由提供方核实；这里不访问来源。
  // 可以拒答：没有资料或建议就不提交声称。缺失或无效的输入抛 TypeError，0 不是拒答。
  const fields = ['source', 'title', 'location', 'quote', 'criterion', 'flip'];
  const rules = new Map([
    ['initial-vowel', /^[aeiou]/i],
    ['final-e', /e$/i],
    ['sibilant', /(?:[sxz]|ch|sh)$/i],
    ['starts-h', /^h/i]
  ]);

  function checkText(value, field, limit) {
    if (typeof value !== 'string' || value.length > limit || !value.trim() ||
        /[<>\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/.test(value) ||
        /[\w.+-]+@[\w.-]+\.[a-z]+/i.test(value)) {
      throw new TypeError(`Invalid reference ${field}`);
    }
  }

  function make(input) {
    if (!input || typeof input !== 'object' || Array.isArray(input)) {
      throw new TypeError('No reference supplied');
    }
    const proto = Object.getPrototypeOf(input);
    if ((proto !== null && Object.getPrototypeOf(proto) !== null) ||
        Reflect.ownKeys(input).length !== fields.length) {
      throw new TypeError('Expected exactly six reference fields');
    }

    // 只复制指定的自有数据属性，不调用 getter、toJSON 或字符串转换钩子。
    const claim = {};
    for (const key of fields) {
      const field = Object.getOwnPropertyDescriptor(input, key);
      if (!field || !field.enumerable || !Object.hasOwn(field, 'value')) {
        throw new TypeError(`Expected data field: ${key}`);
      }
      claim[key] = field.value;
    }
    if (!['book', 'web', 'model'].includes(claim.source)) throw new TypeError('Invalid source');
    if (!rules.has(claim.criterion)) throw new TypeError('Invalid criterion');
    if (typeof claim.flip !== 'boolean') throw new TypeError('Expected boolean flip');
    checkText(claim.title, 'title', 200);
    checkText(claim.location, 'location', 1024);
    checkText(claim.quote, 'quote', 2048);

    // 网页只收 HTTPS 域名引文；书和模型只需页码、回答编号等文本定位符。
    if (claim.source === 'web') {
      const page = /^https:\/\/(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?!(?:local|localhost|internal)\b)[a-z]{2,63}(?:[/?#][^\s\\]*)?$/i;
      if (!page.test(claim.location)) throw new TypeError('Expected HTTPS citation');
    } else if (/^\s*(?:[a-z][a-z\d+.-]*:|[\\/])/i.test(claim.location)) {
      throw new TypeError('Expected a text locator, not a URL or device path');
    }
    return Object.freeze(claim);
  }

  function advice(claim, word) {
    // 重新校验反序列化的声称。只有预定义判据和 flip 参与预测，摘录不是指令。
    const { criterion, flip } = make(claim);
    if (typeof word !== 'string' || !/^[a-z]{1,128}$/i.test(word)) {
      throw new TypeError('Expected one English word');
    }
    return Number(rules.get(criterion).test(word) !== flip);
  }

  // Purdue OWL 首段按读音选择冠词。这里 1 表示 an，0 表示 a；首字母判据是
  // 我们故意不完美、可用反例检验的近似，不是原文的规则，也不写入学习状态。
  const example = make({
    source: 'web',
    title: 'Purdue OWL — Articles: A versus An',
    location: 'https://owl.purdue.edu/owl/general_writing/grammar/articles_a_versus_an.html',
    quote: 'the phonetic (sound) quality of the first letter in a word, not on the orthographic (written) representation of the letter.',
    criterion: 'initial-vowel',
    flip: false
  });

  return Object.freeze({ make, advice, example });
})();
if(typeof module!=='undefined')module.exports=References;
