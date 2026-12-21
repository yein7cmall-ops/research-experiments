'use strict';
// Never imported by the agent or environment. The labels below are manual annotations, not spelling-derived.
const E=require('./english'),B=require('./agency'),assert=require('node:assert/strict');
const extra=[
 'piano castle ringlet barn bridge cherry schoolbag flask meadow lesson kitten koala lion market notebook penguin salad shark trumpet wallet unionist unifier European euphonium',
 'acorn alley ambulance apron architect asteroid attic avocado amulet echo eel elf emerald emperor explorer iguana impression inspectorate otter oyster upgrade uproar honorarium honorific'
];
function rows(strings){return strings.flatMap((s,y)=>s.toLowerCase().split(/\s+/).map(word=>({word,y})));}
const fresh=rows(extra),seen=new Set(E.tasks.flatMap(x=>x.test.concat(x.train)).map(x=>x.word));
assert(fresh.every(x=>!seen.has(x.word)));assert.equal(new Set(fresh.map(x=>x.word)).size,48);
function score(b,j,deck){
 let loss=0,acc=0;for(const {word,y} of deck){const {p}=B.interpret(b,j,word);loss+=(p-y)**2;acc+=p===.5?.5:+((p>.5)===!!y);}
 return {loss:loss/deck.length,accuracy:acc/deck.length};
}
module.exports={fresh,score};
