import test from 'node:test'
import assert from 'node:assert/strict'
import {sourceIndex,trace,mapLinks} from '../src/live/graphLayers.ts'

const f={id:'x',sources:[{line:1}],status:'explicit',evidence_status:'verified',depends_on:['other']}
const step=(origin,destination,step)=>({origin,destination,before:origin,after:destination,step,facts:['x']})
const example=(...transitions)=>sourceIndex({witnesses:transitions.map(s=>[s.step,s.origin,s.destination]),mechanisms:[{facts:[f,{...f,id:'other',evidence_status:'withdrawn'}]}],transitions})

test('no step fabricated from dependencies or stale evidence',()=>{
  assert.equal(example().steps.length,0)
  assert.equal(example({...step('a','b',1),facts:['x','other']}).steps.length,0)
})
test('paths stop on forks, closure or three steps',()=>{
  const a=step('a','b',1),b=step('b','c',2),c=step('c','d',3)
  assert.deepEqual(trace(a,example(a,b,c,step('d','e',4)).from),[a,b,c])
  assert.deepEqual(trace(a,example(a,b,step('b','d',5)).from),[a])
  const back=step('b','a',6)
  assert.deepEqual(trace(a,example(a,back).from),[a,back])
  assert.deepEqual(trace(a,example(a,step('z','b',7)).from),[a])
})
test('same label cannot bridge different resource balances',()=>{
  const a=step('a','b',1),b=step('b','a',2)
  const {steps,from}=sourceIndex({mechanisms:[{facts:[f]}],transitions:[a,b],witnesses:[[1,0,1],[2,2,3]]})
  assert.deepEqual(trace(steps[0],from),[steps[0]])
})
test('full reference versions remain distinct and many-to-many',()=>{
  const link={facts:['draw'],group:'m',abilities:[{ref:'a@1',title:'Draw'},{ref:'a@2',title:'Draw'}]}
  const {abilities,byGroup,byFact}=mapLinks([link,link,{...link,group:'n'}])
  assert.deepEqual([...byFact.get('draw')],['Draw'])
  assert.ok(!byFact.has('discard'))
  assert.equal(abilities.size,2)
  assert.deepEqual([...abilities.get('a@2').groups],['m','n'])
  assert.equal(byGroup.get('m').length,2)
})
