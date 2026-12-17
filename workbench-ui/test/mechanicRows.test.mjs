import test from 'node:test'
import assert from 'node:assert/strict'
import {ruleRows, matchesRule, citation, issueSources} from '../src/live/mechanicRows.ts'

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

test('receipt lines outrank the first mechanism reference; conflicts retain both sides',()=>{
  const rows=ruleRows({mechanisms:[{id:'card',title:'Cards',facts:[
    {...fact,id:'flip',sources:[{line:4}]},{...fact,id:'cost',sources:[{line:5},{line:4}]}]}]})
  const byId=new Map(rows.map(r=>[r.id,r]))
  const find=issue=>issueSources(issue,rows,byId)
  const pending=find({mechanic_id:'card',lines:[6],fact_id:'flip'})
  assert.deepEqual(pending.lines,[6])
  assert.equal(pending.related,false)
  assert.deepEqual(find({facts:['flip','cost','flip']}).lines,[4,5])
  assert.deepEqual(find({fact_ids:['cost','flip']}).lines,[5,4])
  const fallback=find({mechanic_id:'card',fact_id:'missing'})
  assert.ok(fallback.related)
  assert.deepEqual(fallback.lines,[4,5])
  assert.deepEqual(find({mechanic_id:'unrelated'}).lines,[])
})
