// AD-8/10. Local-only fixture for shared branches and cycles not present in a normal saved report.
const assert=require("node:assert/strict");
const path=require("node:path");
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const {buildSync}=require("../../workbench-ui/node_modules/esbuild");

async function run(){
  const live=path.resolve(__dirname,"../../workbench-ui/src/live");
  const {outputFiles}=buildSync({stdin:{resolveDir:live,loader:"tsx",contents:`
    import {createRoot} from 'react-dom/client'
    import {DependencyTree} from './DependencyTree.tsx'
    import {WorkspaceHints} from './WorkspaceHints.tsx'
    const edges=[['A'],['B','A'],['C','A'],['D','B','C','E','F'],['E','D'],['F','A'],['G','D']]
    const facts=edges.map(([id,...depends_on])=>({id,kind:'trigger',status:'explicit',depends_on,
      evidence_status:'verified',sources:[{name:'gdd.md',line:7,excerpt:'示例 '+id}]}))
    const report={mechanisms:[{id:'m',title:'操作',facts}]}
    const host=document.querySelector('dialog')
    host.showModal()
    createRoot(host).render(<><WorkspaceHints/><DependencyTree report={report}/></>)
  `},jsx:"automatic",bundle:true,write:false,outfile:"test.js",define:{"process.env.NODE_ENV":'"production"'}});
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  try{
    const page=await browser.newPage({viewport:{width:1280,height:880}});
    page.setDefaultTimeout(6000);
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.setContent('<body class="ls"><dialog style="width:80vw;height:80vh"></dialog></body>');
    await page.addStyleTag({content:outputFiles.find(f=>f.path.endsWith(".css")).text});
    await page.addScriptTag({content:outputFiles.find(f=>f.path.endsWith(".js")).text});
    const card=p=>page.locator('[data-path="'+p+'"]');
    const first=card("1/2/4"),second=card("1/3/4"),third=card("1/6/4");
    await third.waitFor();
    assert.equal(await page.getByText(/转到 #/).count(),0);
    for(const item of [first,second,third]){
      assert.equal(await item.locator("strong").innerText(),"D");
      assert.match(await item.innerText(),/操作 · 触发 · 原文/);
      await item.getByText("查看内容").click();
      await item.getByText("第 7 行 · 示例 D").waitFor();
    }
    await second.getByText("共享明细").hover();
    const hint=page.getByRole("tooltip");
    await hint.waitFor();
    assert.match(await hint.innerText(),/#1 → #2 → #4/);
    assert.match(await hint.innerText(),/#1 → #6 → #4/);
    const toggle=item=>item.locator(".branch-toggle");
    await toggle(second).click();
    await card("1/3/4/5").waitFor();
    assert.equal(await card("1/6/4/5").count(),0);
    await toggle(third).click();
    await toggle(second).click();
    assert.equal(await card("1/3/4/5").count(),0);
    assert.ok(await card("1/6/4/5").isVisible());
    assert.ok(await card("1/2/4/5").isVisible());
    const cycle=card("1/2/4/5/4");
    assert.match(await cycle.innerText(),/循环依赖/);
    assert.equal(await toggle(cycle).count(),0);
    assert.equal(await page.locator('[data-path^="1/2/4/5/4/"]').count(),0);
    await third.locator(".branch-jump").click();
    assert.ok(await first.evaluate(e=>document.activeElement===e));
    assert.deepEqual(errors,[]);
    console.log("Edge: full shared cards, alternate paths, independent branches, cycle guard and jump passed");
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
