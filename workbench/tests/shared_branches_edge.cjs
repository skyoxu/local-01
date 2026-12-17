// AD-8/10, ADR-0032. Diamond, separate root, shared descendants, cycle and island in one version.
const assert=require("node:assert/strict");
const check=require("./graph_canvas_edge.cjs");
check(`
  import {createRoot} from 'react-dom/client'
  import {DependencyGraph} from './live/DependencyGraph.tsx'
  import {WorkspaceHints} from './live/WorkspaceHints.tsx'
  const edges=[['A'],['B','A'],['C','A'],['D','B','C','F'],['E','D'],['F'],['G','D'],['X','Y'],['Y','X'],['I']]
  const facts=edges.map(([id,...depends_on])=>({id,kind:'trigger',status:'explicit',depends_on,
    evidence_status:'verified',sources:[{name:'gdd.md',line:7,excerpt:'detail '+id}]}))
  const report={mechanisms:[{id:'m',title:'操作',facts:facts.slice(0,3)},{id:'n',title:'结算',facts:facts.slice(3)}]}
  createRoot(document.getElementById('root')).render(<div style={{height:'700px',display:'flex',flexDirection:'column'}}>
    <WorkspaceHints/><DependencyGraph report={report} active/></div>)
`,async page=>{
  const at=s=>page.locator(s);
  const card=id=>at('[data-id="n:'+id+'"] .rg-card');
  const button=name=>page.getByRole("button",{name,exact:true});
  const pick=async(label,value)=>{
    await page.getByRole("combobox",{name:label,exact:true}).fill("detail "+value);
    await page.getByRole("option",{name:new RegExp(" "+value+"$")}).click();
  };
  await card("D").waitFor();
  assert.equal(await card("D").count(),1);
  assert.equal(await at(".rg-card").count(),4);
  await at(".react-flow__edge-path").nth(3).waitFor({state:'attached'});
  assert.equal(await at(".react-flow__edge-path").count(),4);
  assert.equal(await page.getByLabel("源头明细").locator("option").count(),2);
  await card("D").dblclick();
  await card("F").waitFor();
  await card("D").click();
  await at(".mg-detail").getByText("直接上游 · 3").waitFor();
  await button("关闭详情").click();
  await page.getByLabel("上游层数").selectOption("0");
  await card("A").waitFor({state:"detached"});
  await card("D").waitFor();
  assert.equal(await at(".rg-card").count(),3);
  await button("后退").click();
  await card("A").waitFor();
  await button("前进").click();
  await card("A").waitFor({state:"detached"});
  await button("路径追踪").click();
  await pick("起点","A");
  await pick("终点","E");
  await card("E").waitFor();
  assert.equal(await at(".rg-card").count(),5);
  await at(".react-flow__edge-path").nth(4).waitFor({state:'attached'});
  assert.equal(await at(".react-flow__edge-path").count(),5);
  await button("交换起点和终点").click();
  await page.getByText(/没有有向依赖路径/).waitFor();
  await button("全局视图").click();
  await at(".rg-card[data-tone=group]").first().waitFor();
  assert.equal(await at(".rg-card").count(),2);
  const edge=at(".react-flow__edge-interaction").first();
  const pt=await edge.evaluate(el=>{
    const p=el.getPointAtLength(el.getTotalLength()/2).matrixTransform(el.getScreenCTM());
    return {x:p.x,y:p.y};
  });
  await page.mouse.click(pt.x,pt.y);
  await page.getByText("依赖依据",{exact:true}).waitFor();
  assert.equal(await at(".mg-detail details").count(),2);
  assert.match(await at(".mg-detail").innerText(),/detail D/);
  await button("关闭详情").click();
  await page.getByLabel("按机制分组").uncheck();
  await card("I").waitFor();
  await at(".rg-cycle").nth(1).waitFor({state:'attached'});
  assert.equal(await at(".rg-cycle").count(),2);
  await pick("搜索明细","X");
  await card("X").waitFor();
  assert.equal(await at(".rg-card").count(),2);
  console.log("Edge: shared nodes, history, grouped sources, path tracing, search and cycle visibility passed");
}).catch(e=>{console.error(e);process.exitCode=1});
