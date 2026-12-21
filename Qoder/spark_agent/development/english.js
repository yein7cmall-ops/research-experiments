const English = (() => {
  'use strict';

  // Labels are supplied by the two lists, never inferred from spelling.
  function samples(seed, zero, one) {
    const rows = [zero, one].flatMap((list, y) =>
      list.trim().split(/\s+/).map(word => Object.freeze({ word, y }))
    );
    // Mix each list independently, with a reproducible order in both runtimes.
    for (let i = rows.length - 1; i > 0; i--) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      const j = Math.floor((seed / 4294967296) * (i + 1));
      [rows[i], rows[j]] = [rows[j], rows[i]];
    }
    return Object.freeze(rows);
  }

  function task(name, options, train, test) {
    const item = { name, options: Object.freeze(options), train };
    // Auditor only. Spreading or serializing a task omits the holdout.
    Object.defineProperty(item, 'test', { value: test, enumerable: false });
    return Object.freeze(item);
  }

  const tasks = [
    task('Indefinite article', ['a', 'an'],
      samples(11,
        `book cat dog garden lamp pencil river teacher
         hat house horse hammer hill window kitchen flower
         yellow young year yogurt doctor farmer sister chair
         train village mountain bicycle rabbit camera key ticket
         university useful uniform unicorn user unit euro ewe`,
        `apple ant actor airport artist animal arm astronaut
         egg elephant engine envelope eagle eye ear editor
         idea island insect invitation image inch igloo interview
         orange owl oven ocean office onion umbrella uncle
         urgent unusual ugly answer honest hour honor heir`
      ),
      samples(12,
        `banana bear candle desk friend guitar jacket king
         hand heart hen host hunter hut honeybee helmet
         yard yacht yawn yolk baby nurse pilot lawyer
         mirror newspaper question robot school tiger violin zebra
         union unique unicycle universe utensil usual eulogy euphemism`,
        `apricot anchor arrow author aunt ankle accident apartment
         elbow eraser exit entrance example expert exam event
         iceberg infant instrument inventor injury illness item inspector
         octopus opera olive oak orchard object outfit owner
         unhappy update umpire underpass honorary hourglass heiress heirloom`
      )
    ),
    task('Regular past tense', ['-d', '-ed'],
      samples(21,
        `bake dance smile move hope like love close save wave
         arrive change invite phone breathe live skate taste share chase`,
        `walk jump look help cook wash finish paint visit listen
         work start rain open talk ask play enjoy wait need`
      ),
      samples(22,
        `hike joke race type name place raise agree decide care
         believe admire create explore imagine notice prepare promise refuse rescue`,
        `clean climb count cross dust end fill fix follow greet
         join kick laugh lock miss pack pull push shout thank`
      )
    ),
    task('Regular plural', ['-s', '-es'],
      samples(31,
        `car table shoe student plate spoon kite road basket tree
         cup bag coin bell park sock door toy monkey boy`,
        `box fox tax class dress glass boss address bench lunch
         church match peach brush dish wish bush crash sandwich beach`
      ),
      samples(32,
        `ball bottle bed bird boat coat pocket duck floor girl
         lake letter map pen ring drum song star tray valley`,
        `mix prefix fax lens mess pass princess waitress coach couch
         watch branch torch patch switch splash leash marsh rash flash`
      )
    )
  ];

  return Object.freeze({ tasks: Object.freeze(tasks) });
})();
if (typeof module !== 'undefined') module.exports = English;
