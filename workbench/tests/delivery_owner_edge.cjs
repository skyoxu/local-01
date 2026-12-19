// AD-7/12, ADR-0031/35. Only the paired temporary service created by delivery_owner_edge.py.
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
    headless:true,viewport:{width:1560,height:970}});
  const page=await context.newPage(),errors=[],calls=[];
  page.on("pageerror",e=>errors.push(e.message));
  const writes=[],reads=[];
  page.on("request",r=>{
    const path=new URL(r.url()).pathname;
    calls.push(path);
    if(path.endsWith("/delivery/confirm"))writes.push(r.postDataJSON().operation_id);
    if(path.endsWith("/delivery/receipt"))reads.push(r.postDataJSON().operation_id);
  });
  page.setDefaultTimeout(10500);
  const at=s=>page.locator(s),button=name=>page.getByRole("button",{name,exact:true});
  const owner=at("#delivery-owner"),send=button("确认所见版本并签认 H1");
  const click=name=>button(name).click();
  const ready=async()=>{
    await at("#studio-summary-toggle").waitFor();
    await page.waitForFunction(id=>studioNavigation()?.thread===id,sample.anchor);
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
  };
  const refresh=async()=>{await click("重新读取交付记录");};
  const agree=owner.getByRole("checkbox");
  const decision=async()=>{
    const text=await owner.locator('[data-decision="defer"]').innerText();
    for(const value of ["延期 · Tune secondary hint","适用对象 · interaction",sample.target,
                        "责任人 · UX team","下一步核验 · Check hallway mockup"])
      assert.ok(text.includes(value),value);
  };
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await ready();
    await at("#flow-summary [data-action=sign]:not([data-reason])").waitFor();
    await at("#flow-summary [data-action=export][data-reason]").click();
    await at(".ls-summary-tip").filter({hasText:/签认/}).waitFor();
    assert.equal(await at("dialog[open]").count(),0);
    assert.ok(!calls.some(path=>path.endsWith("/export")));
    await at("#flow-summary [data-action=sign]:not([data-reason])").click();
    await agree.waitFor();
    assert.ok(await send.isDisabled());
    const top=at("#flow-summary").getByRole("button",{name:/签认.*H1|H1.*签认/}).first();
    assert.ok(await top.isEnabled());
    assert.equal(await agree.isChecked(),false);
    await next("before-consent");
    await refresh();
    await agree.waitFor();
    assert.ok((await owner.innerText()).includes(sample.owner));
    assert.equal(await at('#project-flow [data-step="sign"]').getAttribute("data-status"),"signable");
    assert.ok(await top.isEnabled());
    await click("关闭交付操作");
    await top.click();
    await at("dialog[open] #delivery-owner").waitFor();
    assert.ok(await send.isDisabled());
    await agree.check();
    await decision();
    const changed=await next("viewed");
    await send.click();
    await at(".ls-delivery > [role=alert]:visible").first().filter({hasText:/未核实签认回执/}).waitFor();
    await refresh();
    await owner.getByText(/自上次预审变更/).waitFor();
    assert.ok(await send.isDisabled());
    const diff=await owner.locator('[data-difference="members"]').innerText();
    assert.ok(diff.includes("旧版本 · 未选入")&&diff.includes("新版本"));
    for(const file of changed.added)assert.ok(diff.includes(file.filename)&&diff.includes(file.version_id));
    await next("changed");
    await refresh();
    await owner.getByText(/暂无法比较.*退回或延期.*核验与规则/).waitFor();
    assert.equal(await owner.locator('[data-difference="decisions"],[data-difference="evidence"]').count(),0);
    assert.ok(await send.isDisabled());
    await next("broken");
    await refresh();
    await agree.waitFor();
    assert.equal(await agree.isChecked(),false);
    await page.route("**/delivery/confirm",route=>route.abort(),{times:1});
    await agree.check();
    await send.click();
    await at(".ls-delivery > [role=status]:visible").first().filter({hasText:/未查到本次签认记录/}).waitFor();
    assert.deepEqual(reads,[writes[1]]);
    assert.equal(writes.length,2);
    assert.equal(await agree.isChecked(),false);
    assert.ok(await send.isDisabled());
    reads.length=0;
    await agree.check();
    await send.click();
    await at(".ls-delivery > [role=alert]:visible").first().filter({hasText:/未核实签认回执/}).waitFor();
    const saved=await next("interrupted");
    const pending=()=>page.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith("local01.h1."))
      .map(k=>sessionStorage.getItem(k)));
    assert.deepEqual(await pending(),[writes[2]]);
    const receipt="**/delivery/receipt";
    await page.route(receipt,route=>route.abort());
    const waiting=()=>at(".ls-delivery > [role=alert]:visible").first().filter({hasText:/网络恢复后/}).waitFor();
    await page.waitForRequest(receipt);
    await waiting();
    assert.deepEqual(await pending(),[writes[2]]);
    const onLoad=page.waitForRequest(receipt);
    await page.reload();
    await ready();
    await onLoad;
    await waiting();
    assert.deepEqual(await pending(),[writes[2]]);
    await page.unroute(receipt);
    await context.setOffline(true);
    await context.setOffline(false);
    const record=at('[data-snapshot="'+saved.snapshot+'"]');
    await at("#project-chat-actions .action-go").filter({hasText:"导出交付包"}).waitFor();
    await click("查看签认与导出记录");
    await record.waitFor();
    for(const id of ["review","sign"])assert.deepEqual(await at("#flow-summary [data-action="+id+"]").evaluate(el=>
      [getComputedStyle(el).backgroundColor,getComputedStyle(el).textDecorationLine]),["rgb(8, 118, 79)","line-through"]);
    assert.ok((await record.textContent()).includes(saved.digest));
    assert.equal(await at('#project-flow [data-step="sign"]').getAttribute("data-status"),"done");
    assert.deepEqual(await pending(),[]);
    assert.ok(reads.length>=3&&reads.every(op=>op===writes[2]));
    assert.equal(writes.length,3);
    assert.ok(await button("导出此快照并下载").isEnabled());
    await click("关闭交付操作");
    await at("#project-chat-text").fill("下一步？");
    await at("#project-chat-send").click();
    await at("#project-chat-guide-note").filter({hasText:/导出交付包/}).waitFor();
    await click("查看签认与导出记录");
    await record.getByRole("button",{name:/打开只读快照/}).click();
    await owner.getByText(/只读快照 · 输入/).waitFor();
    await decision();
    await click("关闭交付操作");
    await at("#project-chat-text").fill("@");
    const options=at("#project-chat-mentions [role=option]");
    await options.first().waitFor();
    const versions=await options.evaluateAll(nodes=>nodes.map(n=>n.dataset.version));
    assert.deepEqual(versions.sort(),sample.members.sort());
    await at("#project-chat-text").press("Enter");
    assert.equal(calls.filter(path=>path.endsWith("/delivery/confirm")).length,3);
    assert.ok(!calls.some(path=>path.endsWith("/export")));
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),unsigned_export_blocked:true,signed_in_without_enrollment:true,stale_denial:true,
      deferred_target:true,version_comparison:true,unknown_when_blocked:true,consent_reset:true,readback:true,receipt_reads:reads.length,reconnected:true,unregistered_requires_consent:true,original_thread:sample.anchor,manual_export_hint:true,versions}));
  }catch(error){
    console.error(error,errors,(await at(".ls-delivery").innerText({timeout:800}).catch(()=>"Missing panel")).slice(0,1200));
    process.exitCode=1;
  }finally{
    await context.close();
    input.close();
  }
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1});
