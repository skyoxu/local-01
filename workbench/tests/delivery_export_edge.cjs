// AD-7/12, ADR-0032/35. Temporary paired Edge and synthetic account only.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
const stream=input[Symbol.asyncIterator]();
async function next(stage){
  if(stage)console.log(stage);
  return JSON.parse((await stream.next()).value);
}
async function run(){
  const sample=await next();
  const context=await chromium.launchPersistentContext(sample.profile,{channel:"msedge",chromiumSandbox:true,
    headless:true,acceptDownloads:true,viewport:{width:1560,height:970}});
  const page=await context.newPage(),errors=[],calls=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>calls.push(new URL(r.url()).pathname));
  page.setDefaultTimeout(11000);
  const at=s=>page.locator(s),button=name=>page.getByRole("button",{name,exact:true});
  const record=at('[data-snapshot="'+sample.snapshot+'"]');
  const guide=at("#project-chat-actions .action-go").filter({hasText:"导出交付包"});
  const records=button("查看签认与导出记录");
  const status=at("[data-export-status]");
  const top=at("#flow-summary").getByRole("button",{name:/导出交付包/});
  const count=()=>calls.filter(path=>path.endsWith("/export")).length;
  const ready=async()=>{
    await at("#studio-summary-toggle").waitFor();
    await page.waitForFunction(id=>studioNavigation()?.thread===id,sample.anchor);
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
    await records.waitFor();
  };
  const ask=async text=>{
    await at("#project-chat-text").fill(text);
    await at("#project-chat-send").click();
  };
  async function save(n){
    assert.equal(count(),n);
    assert.ok(await top.isEnabled());
    const trigger=n===0?top:guide;
    await trigger.waitFor();
    assert.equal(await trigger.getAttribute("aria-haspopup"),null);
    assert.equal(await top.getAttribute("data-reason"),null);
    const [file]=await Promise.all([page.waitForEvent("download"),trigger.click()]);
    assert.equal(await at("dialog[open]").count(),0);
    assert.equal(file.suggestedFilename(),"handoff-"+sample.confirmation+".zip");
    await file.saveAs(sample.paths[n]);
    assert.equal(await file.failure(),null);
    await status.filter({hasText:/请在下载列表核对保存结果/}).waitFor();
    await records.click();
    await record.locator("[data-generated]").nth(n).waitFor();
    assert.equal(await at('#project-flow [data-step="export"]').getAttribute("data-status"),"done");
    await button("关闭交付操作").click();
    assert.equal(count(),n+1);
  }
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await ready();
    assert.equal(await at('#project-flow [data-step="export"]').getAttribute("data-status"),"exportable");
    await ask("如何交付？");
    await at("#project-chat-guide-note").filter({hasText:/修订 3.*导出交付包/}).waitFor();
    await ask("continue");
    await page.waitForFunction(()=>document.querySelector("#project-chat-text").value==="");
    assert.equal(count(),0);
    await next("guided");
    await save(0);
    await next("first");
    await page.reload();
    await ready();
    await records.click();
    await record.getByRole("button",{name:/打开只读快照/}).click();
    await at("#delivery-owner").getByText(/只读快照 · 输入/).waitFor();
    await button("关闭交付操作").click();
    await ask("怎么导出？");
    await at("#project-chat-guide-note").filter({hasText:/修订 3.*导出交付包/}).waitFor();
    assert.equal(count(),1);
    await next("reopened");
    await save(1);
    await next("verified");
    let lost,extraDownloads=0;
    page.on("download",()=>extraDownloads++);
    await page.route("**/delivery/export",async route=>{
      lost=route.request().postDataJSON().operation_id;
      const response=await route.fetch({maxRedirects:0});
      assert.ok(response.ok());
      await route.abort();
    },{times:1});
    await top.click();
    await status.filter({hasText:/交付包已生成，未确认下载/}).waitFor();
    assert.equal(await at("dialog[open]").count(),0);
    assert.ok((await status.innerText()).includes(lost));
    await records.click();
    await record.locator('[data-generated="'+lost+'"]').waitFor();
    await page.reload();
    await ready();
    await records.click();
    await record.locator('[data-generated="'+lost+'"]').waitFor();
    assert.equal(count(),3);
    assert.equal(extraDownloads,0);
    assert.equal(await page.evaluate(()=>studioNavigation()?.thread),sample.anchor);
    assert.equal(calls.filter(path=>path.endsWith("/export-receipt")).length,2);
    assert.equal(calls.filter(path=>path.endsWith("/confirm")).length,0);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),original_thread:sample.anchor,downloads:2,direct_actions:["summary","guide"],export_requests:count(),interrupted_export:lost,
      signed_version_guidance:true,continued_without_export:true,manual_discussions:1,read_only_snapshot:true}));
  }catch(error){
    console.error(error,errors,calls.slice(-10),(await at(".ls-delivery").innerText({timeout:800}).catch(()=>"Missing panel")).slice(0,680));
    process.exitCode=1;
  }finally{
    await context.close();
    input.close();
  }
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1});
