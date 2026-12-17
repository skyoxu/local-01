// ADR-0046. Delivery is scoped to a specific verified source, not the folder.
import test from 'node:test'
import assert from 'node:assert/strict'
import {reviewEntry} from '../src/live/reviewEntry.ts'

const root=(version_id,state,pending_stage=null)=>({version_id,pending_stage,
  prototype:state&&{state,blockers:state==='blocked'?3:0,warnings:state==='warning'?2:0}})
const tree=(...roots)=>({project_id:'project',roots})
const blocked=root('original','blocked')
const pending=root('draft',undefined,'mechanics')
const live={project_id:'project',source_status:'current',source:{id:'latest'},
  save_evidence:{version_id:'draft',prototype:{state:'blocked',blockers:2}}}

test('an unfinished draft uses its own live blockers instead of another completed workflow',()=>{
  for(const branches of [[blocked,pending],[pending,blocked],[pending],[blocked]]){
    const action=reviewEntry(tree(...branches),live)
    assert.equal(action.text,'查看阻塞问题 · 2')
    assert.deepEqual(action.inspect,{project:'project',source:'latest',version:'draft'})
  }
  const fallback=reviewEntry(tree(blocked,pending))
  assert.equal(fallback.gate,'blocked')
  assert.doesNotMatch(fallback.text,/预审/)
})

test('a different eligible version must be chosen explicitly',()=>{
  for(const state of ['warning','ready']){
    const alternative=root('other',state)
    const action=reviewEntry(tree(pending,alternative),live)
    assert.equal(action.text,'选择其他 GDD')
    assert.equal(action.inspect,undefined)
    assert.match(reviewEntry(tree(alternative)).text,/交付预审/)
  }
  assert.equal(reviewEntry(tree(root('draft','waiting'),pending)).disabled,true)
  assert.equal(reviewEntry(tree(root('draft','choice')),live).gate,'choice')
})

test('historical, cross-project and unrelated checks cannot change a pinned decision',()=>{
  for(const checks of [{...live,source_status:'historical'},{...live,project_id:'unrelated'}]){
    assert.equal(reviewEntry(tree(pending),checks),undefined)
  }
  const pinned={...tree(),root_id:'original',prototype:blocked.prototype}
  assert.equal(reviewEntry(pinned,live).text,'查看阻塞问题 · 3')
  assert.equal(reviewEntry({...pinned,snapshot_id:'signed'},live),undefined)
})
