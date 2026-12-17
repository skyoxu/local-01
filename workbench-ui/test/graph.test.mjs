// AD-8/10. Tests use only in-memory dependencies.
import assert from 'node:assert/strict'
import test from 'node:test'
import {indexGraph,projectGraph} from '../src/graph/model.ts'
import {layoutGraph,width} from '../src/graph/layout.ts'

const input=[['A'],['B','A','A'],['C','A'],['D','B','C'],['E','D'],['F','C'],['X','Y'],['Y','X'],['alone'],['unknown','off']]
  .map(([id,...dependencies])=>({id,dependencies,group:'ABC'.includes(id)?'early':'later'}))
const index=indexGraph(input)
const view={mode:'focus',focus:'D',end:'E',up:2,down:2,grouped:false}
const project=change=>projectGraph(index,{...view,...change})
const ids=change=>project(change).vertices.map(n=>n.members[0].id)
test('one vertex per detail, asymmetric focus, root filter, disconnected and cyclic data',()=>{
  assert.deepEqual(index.roots.map(n=>n.id),['A'])
  assert.deepEqual(ids({}),['A','B','C','D','E'])
  assert.deepEqual(ids({up:1,down:0}),['B','C','D'])
  assert.deepEqual(ids({focus:'X'}),['X','Y'])
  assert.deepEqual(ids({focus:'alone'}),['alone'])
  assert.equal(index.links.filter(e=>e.cycle).length,2)
  assert.equal(project({}).relations.length,5)
})
test('trace all converging paths and exclude unrelated branches',()=>{
  const trace={mode:'path',focus:'A',end:'E'}
  assert.deepEqual(ids(trace),['A','B','C','D','E'])
  assert.deepEqual(ids({...trace,focus:'F'}),[])
  assert.deepEqual(ids({...trace,end:'A'}),[])
  assert.deepEqual(ids({...trace,end:'absent'}),[])
})
test('aggregation preserves the endpoints of every real dependency',()=>{
  const result=project({mode:'overview',grouped:true})
  assert.equal(result.vertices.length,2)
  assert.equal(result.count,10)
  assert.equal(result.relations[0].pairs.length,3)
  assert.equal(result.vertices.flatMap(v=>v.internal).length+3,index.links.length)
  assert.deepEqual(ids({mode:'overview',group:'early'}),['A','B','C'])
})
test('ELK places directed dependencies from left to right and returns routed edges',async()=>{
  const graph=project({})
  const {positions,paths}=await layoutGraph(graph)
  assert.equal(positions.size,5)
  assert.equal(paths.size,5)
  for(const r of graph.relations)assert.ok(positions.get(r.target).x>=positions.get(r.source).x+width)
  assert.equal((await layoutGraph(project({focus:'X'}))).positions.size,2)
})
