import test from 'node:test'
import assert from 'node:assert/strict'
import {versionRows,versionStatus} from '../src/live/versionRows.ts'

const nav={active:'P',thread:'a',projects:[{navigation:{project_id:'P',threads:[
  {thread_id:'a',title:'战斗规则'},{thread_id:'b',title:'战斗规则'}]}}]}
const file=version_id=>({version_id,filename:'gdd.md',sha256:'same'})
const row=(id,thread_id,day)=>({...file(id),thread_id,saved_utc:'2026-12-'+day+'T01:00:00Z'})
test('prefer own edition over newer same-named drafts and keep the saved order unchanged',()=>{
  const choices=['unknown','other','latest','here'].map(file)
  const items=[row('other','b',11),row('latest','c',13),
    {...row('here','a',10),edition_id:'v',edition_head:'here'},
    {...row('earlier','a',9),edition_id:'v',edition_head:'here'}]
  const rows=versionRows(choices,items,nav)
  assert.deepEqual(rows.map(r=>r.file.version_id),['here','latest','other','unknown'])
  assert.equal(rows[0].revision,2)
  assert.equal(rows[1].name,'原会话不可见')
  assert.equal(rows[3].name,'历史工作稿')
  assert.equal(rows[2].foreign,true)
  assert.equal(choices[0].version_id,'unknown')
  assert.equal(versionRows(choices,items,{...nav,thread:null}).some(r=>r.own),false)
})
test('never infer ownership from another project, wrong digest or unverified history',()=>{
  const choices=['one','two','three'].map(file)
  const items=[{...row('one','a',15),project_id:'Q'},{...row('two','a',16),sha256:'other'},
    {...row('three','a',17),origin_status:'unverified'}]
  assert.ok(versionRows(choices,items,nav).every(r=>!r.own&&!r.foreign&&r.name==='历史工作稿'))
})
test('selection and writing readiness do not imply clearance',()=>{
  assert.equal(versionStatus({ready:true})[0],'neutral')
  assert.equal(versionStatus({ready:true},{state:'waiting'})[0],'warning')
  assert.equal(versionStatus({pending_stage:'mechanics'},{state:'ready'})[0],'warning')
  assert.equal(versionStatus({prototype:{state:'blocked',blockers:1}})[0],'blocked')
  assert.equal(versionStatus({prototype:{state:'ready'}})[0],'ok')
})
