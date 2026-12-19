// ADR-0053. Render the actual controls without a browser or a model.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {transformSync} from 'esbuild'
import {renderToStaticMarkup} from 'react-dom/server'
import * as jsx from 'react/jsx-runtime'

const source=readFileSync('src/live/KnowledgeReview.tsx','utf8')
const {code}=transformSync(source,{loader:'tsx',format:'cjs',jsx:'automatic'})
const quote='背包满时不入包'
function pane(){
  const module={exports:{}},slots=[]
  let i=0,reply,edited,valid=true
  function useState(initial){
    const index=i++
    if(index===slots.length)slots.push(initial)
    return [slots[index],value=>{slots[index]=value}]
  }
  const env={
    react:{useState,useLayoutEffect(){},useRef:value=>useState({current:value})[0]},
    'react/jsx-runtime':jsx,
    './navigation.ts':{current:()=>({artifacts:(route,params)=>{
      assert.equal(route,'kb')
      assert.equal(params.action,'review')
      return new Promise(resolve=>{reply=(text=quote)=>resolve({quote:text,valid:()=>valid,result:{
        status:'batch',items:[{text:quote,id:'part-0',status:'multiple',truncated:true,suggestion:'（待确认：去向？）',
          candidates:[{key:'k',title:'<img src=x>',difference:'<script>alert(1)</script>',reasons:['alias']}]}]}})})
    }})},
  }
  vm.runInNewContext(code,{module,require:key=>env[key],crypto,AbortController,requestAnimationFrame(){}})
  const view=()=>{
    i=0
    return module.exports.KnowledgeReview({focus:{line:4},quote,adopt:value=>{edited=value}})
  }
  function click(label){
    const nodes=[view()]
    for(const node of nodes){
      if(!node?.props)continue
      if(node.type==='button'&&node.props.children===label)return node.props.onClick()
      if(typeof node.type==='function')nodes.push(node.type(node.props))
      else nodes.push(...[node.props.children].flat(Infinity))
    }
    assert.fail(label)
  }
  return {click,html:()=>renderToStaticMarkup(view()),invalidate:()=>{valid=false},draft:()=>edited,
    complete:text=>{reply(text);return new Promise(r=>setImmediate(r))}}
}

test('Only a local question enters the unsaved draft, external text stays inert',async()=>{
  const p=pane()
  p.click('查阅机制参考')
  await p.complete()
  assert.match(p.html(),/多项匹配/)
  assert.match(p.html(),/&lt;script&gt;/)
  assert.doesNotMatch(p.html(),/<img|<script/)
  assert.equal(p.draft(),undefined)
  p.click('追加到编辑框')
  assert.equal(p.draft(),'（待确认：去向？）')
})
test('Cancellation, stale receipt, decline and deferral leave no draft',async()=>{
  for(const label of ['取消查阅','拒绝建议','稍后再看','追加到编辑框','changed']){
    const p=pane()
    p.click('查阅机制参考')
    if(label==='取消查阅')p.click(label)
    await p.complete(label==='changed'?'Another line':quote)
    if(label==='追加到编辑框')p.invalidate()
    if(!['取消查阅','changed'].includes(label))p.click(label)
    assert.equal(p.draft(),undefined)
    assert.doesNotMatch(p.html(),/追加到编辑框|多项匹配/)
  }
})
