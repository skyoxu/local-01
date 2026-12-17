// ADR-0031/32. Reproduce impact paths from stored facts without model or service access.
const assert=require('node:assert/strict')
const check=require('./graph_canvas_edge.cjs')
check(`
import {createRoot} from 'react-dom/client'
import {DependencyGraph} from './live/DependencyGraph.tsx'
const make=(id,kind,depends_on=[],quantity_id=null)=>({id,kind,depends_on,quantity_id,sources:[{line:1,name:'gdd.md',excerpt:id}],detail:null,status:'explicit',evidence_status:'verified'})
const report={result_id:'r',mechanisms:[
  {id:'cards',title:'抽牌',facts:[make('tick','trigger'),make('draw','result',['tick']),make('after','condition',['shuffle','draw']),make('play','result',['after']),make('shuffle','result',['play'])]},
  {id:'energy',title:'能量',facts:[make('turn','trigger'),make('fill','result',['turn','after'])]},
  {id:'loot',title:'背包',facts:[make('cap','constraint',[],'capacity'),make('feedback','feedback',[],'capacity')]}],quantities:[{id:'capacity',label:'容量'}]}
createRoot(document.getElementById('root')).render(<div style={{height:'710px',display:'flex',flexDirection:'column'}}><DependencyGraph report={report} active/></div>)
`,async page=>{
  const pick=async(label,id)=>{
    await page.getByRole('combobox',{name:label,exact:true}).fill(id);
    await page.getByRole('option',{name:new RegExp(' '+id+'$')}).click();
  }
  await page.getByText('路径追踪',{exact:true}).click();
  await pick('起点','cap');await pick('终点','feedback')
  const line=page.locator('.rg-implicit .react-flow__edge-interaction')
  await line.waitFor({state:'attached'})
  assert.equal(await page.locator('.react-flow__node').count(),2)
  const pt=await line.evaluate(el=>{
    const p=el.getPointAtLength(el.getTotalLength()/2).matrixTransform(el.getScreenCTM())
    return {x:p.x,y:p.y}
  })
  await page.mouse.click(pt.x,pt.y)
  assert.match(await page.locator('.mg-detail').innerText(),/参数依赖.*capacity/)
  console.log('Edge: implicit quantity route and parameter explanation passed')
  const help=page.getByRole('button',{name:'使用说明和实例'})
  const guide=page.getByRole('region',{name:'依赖关系图使用说明和实例'})
  const path=page.getByRole('button',{name:'路径追踪',exact:true})
  const viewport=()=>page.locator('.react-flow__viewport').evaluate(el=>el.style.transform)
  const before=await viewport()
  await help.click()
  await guide.waitFor()
  assert.equal(await help.getAttribute('aria-pressed'),'true')
  assert.equal(await path.getAttribute('aria-pressed'),'false')
  assert.equal(await page.getByRole('combobox').count(),0)
  for(const text of ['聚焦视图','全局视图','路径追踪','参数依赖','包含反馈循环','上游','下游'])
    assert.ok((await guide.innerText()).includes(text),text)
  await page.getByRole('button',{name:'返回路径追踪'}).click()
  assert.equal(await viewport(),before)
  assert.match(await page.locator('.mg-detail').innerText(),/参数依赖.*capacity/)
  await pick('起点','draw');await pick('终点','fill')
  const paths=page.locator('.react-flow__edge-path')
  await paths.nth(1).waitFor({state:'attached'})
  const visible=()=>page.locator('.react-flow__node').evaluateAll(ns=>ns.map(n=>n.dataset.id).sort())
  assert.deepEqual(await visible(),['n:after','n:draw','n:fill'])
  const cycles=page.getByLabel('包含反馈循环')
  await cycles.check()
  await paths.nth(4).waitFor({state:'attached'})
  assert.equal(await page.locator('.rg-cycle').count(),3)
  assert.deepEqual(await visible(),['n:after','n:draw','n:fill','n:play','n:shuffle'])
  await help.click()
  await path.click()
  assert.ok(await cycles.isChecked())
  await paths.nth(4).waitFor({state:'attached'})
  await page.locator('.rg-card').first().waitFor({state:'visible'})
  assert.equal(await paths.count(),5)
  await cycles.uncheck()
  await paths.nth(1).waitFor({state:'attached'})
  assert.equal(await paths.count(),2)
  console.log('Edge: direct trace and feedback toggle passed')
  await page.getByRole('button',{name:'聚焦视图'}).click()
  await page.getByLabel('下游层数').selectOption('Infinity')
  await help.click()
  await page.setViewportSize({width:390,height:760})
  assert.ok(await guide.evaluate(el=>el.scrollWidth<=el.clientWidth && el.scrollHeight>el.clientHeight))
  await guide.getByText('适应画布',{exact:false}).scrollIntoViewIfNeeded()
  await page.getByRole('button',{name:'返回聚焦视图'}).click()
  assert.equal(await page.getByLabel('下游层数').inputValue(),'Infinity')
  await page.getByRole('button',{name:'全局视图'}).click()
  await page.getByLabel('按机制分组').uncheck()
  await help.click()
  await page.getByRole('button',{name:'全局视图',exact:true}).click()
  assert.equal(await page.getByLabel('按机制分组').isChecked(),false)
  console.log('Edge: guide, mobile scrolling, graph state and viewport restoration passed')
}).catch(e=>{console.error(e);process.exitCode=1})
