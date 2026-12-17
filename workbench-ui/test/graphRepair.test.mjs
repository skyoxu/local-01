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
