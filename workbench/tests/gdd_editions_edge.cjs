// Cross-conversation forks require a distinct affirmative action before any write.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const {bootstrap,threads,draft}=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const errors=[],writes=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(r.url().endsWith("/artifacts/revise"))writes.push(r.postDataJSON())});
  page.setDefaultTimeout(12000);
  const list=page.locator(".ls-artifacts");
  const button=name=>list.getByRole("button",{name,exact:true});
  const field=list.getByLabel("修订正文");
  const thread=async label=>{
    await page.locator('.ls-inside button[title="Tide '+label+'"]').click();
    await page.locator('.ls-inside [aria-current="true"] button[title="Tide '+label+'"]').waitFor();
  };
  const displayed=id=>page.waitForFunction(id=>document.getElementById("rule-checks").evidence?.save_evidence?.version_id===id,id);
  const receipt=()=>page.waitForResponse(r=>r.url().endsWith("/artifacts/revise"));
  try{
    await page.goto(bootstrap,{waitUntil:"commit"});
    await page.locator('.ls-folder button[title=Harbor]').click();
    await thread("B");
    await list.locator('[data-version="'+draft.version_id+'"]').click();
    await button("修订此版本").click();
    const body=await field.inputValue()+"\nSeparate B";
    await field.fill(body);
    const fork=button("在本会话创建 GDD");
    await fork.click();
    const modal=page.getByRole("dialog",{name:"创建新版本"});
    await modal.getByRole("button",{name:"取消",exact:true}).click();
    assert.equal(await field.inputValue(),body);
    assert.equal(writes.length,0);
    await fork.click();
    let committed;
    await page.route("**/artifacts/revise",async route=>{
      const response=await route.fetch();
      committed=(await response.json()).artifact.version_id;
      await route.abort("failed");
    },{times:1});
    await modal.getByRole("button",{name:"确认创建"}).click();
    await list.getByText(/保存回执待核对/).waitFor();
    const created=receipt();
    await button("核对原保存").click();
    const {artifact:b}=await (await created).json();
    assert.equal(b.version_id,committed);
    assert.equal(writes.length,2);
    assert.deepEqual(writes[1],writes[0]);
    assert.equal(writes[0].confirm_new_version,true);
    assert.equal(b.thread_id,threads[1]);
    assert.notEqual(b.filename,draft.filename);
    await button("修订此版本").click();
    await field.fill(body+"\nUpdated B");
    const changed=receipt();
    await button("保存修改").click();
    const {artifact:c}=await (await changed).json();
    assert.equal(c.filename,b.filename);
    assert.equal(writes[2].confirm_new_version,undefined);
    await displayed(c.version_id);
    await thread("A");
    await displayed(draft.version_id);
    const ux=page.locator('#project-flow [data-step="direction"]');
    const completed=()=>page.locator('#project-flow [data-step="direction"][data-status="done"][aria-label*="早期修订"]').waitFor({state:"attached"});
    await completed();
    await page.reload();
    await displayed(draft.version_id);
    await completed();
    await thread("B");
    await displayed(c.version_id);
    await page.waitForFunction(()=>document.querySelector('#project-flow [data-step="direction"]')?.getAttribute("aria-label")?.includes("早期修订")===false);
    assert.notEqual(await ux.getAttribute("data-status"),"done");
    assert.equal(writes.length,3);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),cancelWrites:0,recoveredSameReceipt:true,forks:1,updates:1,switched:true,uxAfterReload:true,uxOnFork:false,liveModels:0}));
  }catch(error){
    console.error(errors,writes.length,(await list.innerText()).slice(0,350));
    throw error;
  }finally{await browser.close();input.close()}
}
run().catch(error=>{console.error(error);input.close();process.exitCode=1});
