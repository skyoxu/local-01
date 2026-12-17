// AD-8/10, ADR-0032. Match mechanics_revisions.dependent_facts, without self links.
import test from 'node:test'
import assert from 'node:assert/strict'
import {indexGraph,projectGraph} from '../src/graph/model.ts'
import {ruleRows} from '../src/live/mechanicRows.ts'

test('only explicit constraints define shared parameters, even across mechanisms',()=>{
  const fact=(id,kind,quantity_id='capacity',status='explicit',depends_on=[])=>({
    id,kind,quantity_id,status,depends_on,sources:[],evidence_status:'verified'})
  const report={mechanisms:[
    {id:'bag',facts:[fact('cap','constraint'),fact('estimate','constraint','capacity','inferred')]},
    {id:'hud',facts:[fact('feedback','feedback'),fact('other','feedback','range'),
      fact('direct','result','capacity','explicit',['cap']),fact('none','result',null)]}
  ]}
  const g=indexGraph(ruleRows(report))
  assert.deepEqual(g.down.get('cap'),['estimate','feedback','direct'])
  assert.deepEqual(g.down.get('estimate'),[])
  assert.deepEqual(g.roots.map(r=>r.id),['cap'])
  assert.equal(g.links.filter(e=>e.implicit).length,2)
  assert.equal(projectGraph(g,{mode:'path',focus:'cap',end:'feedback'}).count,2)
  assert.equal(projectGraph(g,{mode:'path',focus:'feedback',end:'cap'}).count,0)
  assert.ok(g.links.every(e=>!e.cycle))
  assert.deepEqual(report.mechanisms[1].facts[0].depends_on,[])
})

function trace(edges,feedback=false){
  const g=indexGraph(edges.map(([id,...dependencies])=>({id,dependencies,group:'m'})))
  return projectGraph(g,{mode:'path',focus:'start',end:'end',feedback})
}
test('exclude detours returning to the same point, include on request',()=>{
  const rows=[['start'],['after','start','shuffle'],['play','after'],['shuffle','play'],['end','after']]
  assert.equal(trace(rows).count,3)
  assert.equal(trace(rows).relations.length,2)
  assert.equal(trace(rows,true).count,5)
  assert.equal(trace(rows,true).relations.filter(e=>e.cycle).length,3)
})
test('keep paths that need part of a loop and alternative routes through distinct exits',()=>{
  const rows=[['start'],['a','start','b'],['b','a'],['c','a'],['end','b','c']]
  const pairs=trace(rows).relations.map(e=>e.source+'>'+e.target)
  assert.ok(pairs.includes('n:a>n:b'))
  assert.ok(pairs.includes('n:a>n:c'))
  assert.ok(!pairs.includes('n:b>n:a'))
  assert.equal(pairs.length,5)
  assert.equal(trace(rows,true).relations.length,6)
})
test('feedback touching the endpoints can be toggled without adding detached cycles',()=>{
  const rows=[['start','a'],['a','start'],['end','start','b'],['b','end'],['isolated','other'],['other','isolated']]
  assert.equal(trace(rows).count,2)
  assert.equal(trace(rows,true).count,4)
  assert.equal(trace([['start'],['end'],['x','y'],['y','x']],true).count,0)
})

test('dense cycles explicitly limit the default view and remain explorable',()=>{
  const ids=Array.from({length:12},(_,i)=>'v'+i)
  const rows=[['start'],...ids.map(id=>[id,...(id==='v0'?['start']:[]),...ids.filter(n=>n!==id)]),['end','v1']]
  const main=trace(rows)
  assert.ok(main.limited)
  assert.deepEqual(main.vertices.map(v=>v.members[0].id),['start','v0','v1','end'])
  assert.equal(trace(rows,true).count,14)
  assert.equal(trace(rows,true).limited,false)
})
