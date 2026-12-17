// ADR-0031/35. Bundle an isolated read-only canvas with no application or provider network.
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const {buildSync}=require("../../workbench-ui/node_modules/esbuild");

async function check(contents,verify){
  const {outputFiles}=buildSync({stdin:{resolveDir:path.resolve(__dirname,"../../workbench-ui/src"),loader:"tsx",contents},
    jsx:"automatic",bundle:true,write:false,outfile:"test.js",define:{"process.env.NODE_ENV":'"production"'}});
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const errors=[];
  try{
    const page=await browser.newPage({viewport:{width:1390,height:910}});
    page.setDefaultTimeout(6500);
    page.on("pageerror",e=>errors.push(e.message));
    page.on("console",m=>{if(m.type()==="error")errors.push(m.text().slice(0,200))});
    await page.setContent('<body class="ls"><div id="root" style="height:750px"></div></body>');
    await page.addStyleTag({content:outputFiles.find(f=>f.path.endsWith(".css")).text});
    await page.addScriptTag({content:outputFiles.find(f=>f.path.endsWith(".js")).text});
    await verify(page);
    assert.deepEqual(errors,[]);
  }finally{if(errors.length)console.error(errors.slice(0,4));await browser.close()}
}
module.exports=check;
if(require.main===module)check(`
  import {createRoot} from 'react-dom/client'
  import {GraphCanvas} from './graph/GraphCanvas.tsx'
  import {indexGraph,projectGraph} from './graph/model.ts'
  const rows=[['A'],['B','A'],['C','A'],['D','C','B'],['E','D'],['F','G'],['G','F']]
    .map(([id,...dependencies])=>({id,dependencies,group:'m'}))
  const graph=projectGraph(indexGraph(rows),{mode:'overview'})
  createRoot(document.getElementById('root')).render(<GraphCanvas graph={graph} center="n:D"
    card={v=>({label:v.id,heading:'heading',caption:'caption',tone:'open'})}
    remember={()=>{}} inspect={id=>window.inspected=id} focus={id=>window.focused=id}/>)
`,async page=>{
  const at=s=>page.locator(s);
  const node=at('[data-id="n:D"]');
  await node.waitFor();
  await at('.react-flow__edge-path').first().waitFor({state:'attached'});
  assert.equal(await at('.rg-card').count(),7);
  assert.equal(await at('.rg-cycle').count(),2);
  assert.equal(await at('.react-flow__edge-path').count(),7);
  await node.hover();
  await at('.rg-active').first().waitFor({state:'attached'});
  assert.equal(await at('.rg-active').count(),3);
  await node.dblclick();
  assert.deepEqual(await page.evaluate(()=>[window.inspected,window.focused]),['n:D','n:D']);
  await page.mouse.move(5,5);
  const edge=at('.react-flow__edge-interaction').first();
  const pt=await edge.evaluate(el=>{
    const p=el.getPointAtLength(el.getTotalLength()/2).matrixTransform(el.getScreenCTM());
    return {x:p.x,y:p.y};
  });
  await page.mouse.click(pt.x,pt.y);
  assert.match(await page.evaluate(()=>window.inspected),/^\[/);
  const zoom=at(".rg-nav span"), before=parseInt(await zoom.innerText());
  await page.getByRole("button",{name:"放大",exact:true}).click();
  await page.waitForFunction(n=>parseInt(document.querySelector(".rg-nav span").textContent)>n,before);
  await page.getByRole("button",{name:"适应画布",exact:true}).click();
  await at('.react-flow__minimap').waitFor();
  console.log('Edge: canvas, directed links, cycles, neighbors, selection, zoom and minimap passed');
}).catch(e=>{console.error(e);process.exitCode=1});
