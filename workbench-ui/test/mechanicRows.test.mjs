import test from 'node:test'
import assert from 'node:assert/strict'
import {ruleRows, matchesRule, citation, dependencyGraph, expandTree} from '../src/live/mechanicRows.ts'

const fact={id:'act',kind:'trigger',status:'explicit',evidence_status:'verified',
  sources:[{name:'gdd.md',line:2,excerpt:'A'},{name:'gdd.md',line:8,excerpt:'B'}],
  quantity_id:'qp',depends_on:['one','two'],detail:'question'}
const report={mechanisms:[{id:'m',title:'move',facts:[fact]}],quantities:[{id:'qp',label:'gain'}]}
test('one stable row per detail with paired references, quantity and distinct dependencies',()=>{
  const rows=ruleRows(report)
  assert.equal(rows.length,5)
  assert.equal(rows.filter(r=>r.id).length,1)
  assert.equal(citation(rows[0],1),'[2] 8')
  assert.equal(citation(rows[0],1,true),'[2] B')
  assert.deepEqual(rows[0].dependencies,['one','two'])
  assert.equal(rows[0].notes,'question\ngain · qp')
  assert.ok(matchesRule(rows[0],'two'))
  assert.equal(rows.filter(r=>matchesRule(r,'例外'))[0].seq,5)
})
test('never reveal withdrawn or invalidated source text, notes or quantities',()=>{
  for(const evidence_status of ['needs_review','historical','withdrawn','discarded']){
    const rows=ruleRows({mechanisms:[{id:'m',title:'move',facts:[{...fact,evidence_status}]}]})
    assert.equal(rows.length,6)
    assert.deepEqual(rows[0].refs,[])
    assert.equal(rows[0].notes,'')
    assert.equal(rows[0].quantity,undefined)
  }
})

test('roots exclude isolated facts, intermediate nodes, leaves, cycles and dangling references',()=>{
  const facts=[['A'],['B','A'],['C','A'],['D','B','C','E'],['E','D'],['F'],['G','Z'],['H','I'],['I','H'],['J'],['K','J']]
    .map(([id,...depends_on])=>({...fact,id,depends_on}))
  const graph=dependencyGraph({mechanisms:[{id:'m',title:'move',facts}]})
  assert.deepEqual(graph.roots.map(r=>r.id),['A','J'])
  const {tree,total}=expandTree(graph,'A')
  assert.equal(total,5)
  const [b,c]=tree[0].children
  assert.ok(c.children[0].shared)
  assert.ok(b.children[0].children[0].children[0].cycle)
  const repeat=c.children[0]
  assert.equal(repeat.children.length,0)
  const opened=expandTree(graph,'A',new Set([repeat.path]))
  assert.deepEqual(opened.paths.get('D'),['1/2/4','1/3/4'])
  assert.equal(opened.total,total)
  assert.equal(opened.tree[0].children[1].children[0].children[0].row.id,'E')
  assert.ok(opened.tree[0].children[0].children[0].children[0].children[0].cycle)
  assert.deepEqual(opened.tree[0].children[0].children[0].children[0].children[0].children,[])
  assert.equal(expandTree(graph,'J').total,2)
})
