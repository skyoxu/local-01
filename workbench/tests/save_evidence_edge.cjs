// AD-8/10, ADR-0031/35. Only production Studio controls in an isolated Windows Edge profile.
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert = require("node:assert/strict");
const input = require("node:readline").createInterface({input:process.stdin});
const stream = input[Symbol.asyncIterator]();
const next = async phase => {
  if (phase) process.stdout.write(phase+"\n");
  return JSON.parse((await stream.next()).value);
};

async function run(){
  const sample=await next();
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1490,height:980}});
  const at=selector=>page.locator(selector);
  const button=name=>page.getByRole("button",{name,exact:true});
  const errors=[], calls=[];
  let stage="pair", focusPosts=0;
  const focus=at(".ls-summary [data-prototype-focus]");
  const answer=n=>focus.getByText("experience answer "+n,{exact:true}).waitFor();
  page.setDefaultTimeout(13000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",req=>{
    const route=new URL(req.url()).pathname.split("/").pop();
    if(route==="gdd-focus")focusPosts++;
    if(["run","resume","send","control","check-gdd","retry-evidence","extract-mechanics","revise"].includes(route))
      calls.push(route);
  });
  const open=async()=>{
    await at("#live-studio .ls-nav").waitFor();
    const folder=at(".ls-folder button[title=Harbor]");
    if(await folder.getAttribute("aria-expanded")==="true")await folder.click();
    await folder.click();
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
    await at(".ls-artifacts").waitFor();
  };
  const displayed=async job=>{
    await at('.ls-evidence[data-version="'+job.version_id+'"] [data-job=mechanics][data-state=completed]').waitFor();
    assert.equal(await at("#rule-check-source").inputValue(),job.source_id);
  };
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await open();
    stage="automatic result";
    const first=await next("ready");
    await displayed(first);
    await at(".ls-summary #rule-checks[open]").waitFor();
    assert.equal(await at("#rule-check-output > [data-layer]").count(),4);
    const stageList=at('.ls-summary [data-job="layers"] [data-check-stage]');
    assert.equal(await stageList.count(),4);
    for(const [i,name] of ["文档结构与引用","数值与单位一致性","规则分支与场景","数值叠加与复算"].entries()){
      const row=stageList.nth(i);
      assert.ok(await row.isVisible());
      assert.ok((await row.innerText()).includes(name));
      assert.equal(await row.getAttribute("data-check-stage"),"G"+(i+1));
      assert.equal(await row.getAttribute("data-status"),await at("#rule-check-output > [data-layer]").nth(i).getAttribute("data-status"));
    }
    await stageList.nth(1).click();
    const modal=at("dialog[open] [data-stage-details]");
    await modal.locator("[data-layer=G2][open]").waitFor();
    assert.equal(await modal.locator("[data-layer]").count(),4);
    assert.equal(await modal.locator("[data-layer][open]").count(),1);
    await modal.getByText("DBT · 规则表原文").first().click();
    await modal.locator("[data-check-original] > summary").first().click();
    await modal.locator("[data-original-line]").first().waitFor();
    await page.keyboard.press("Escape");
    await modal.waitFor({state:"hidden"});
    assert.equal(focusPosts,0);
    assert.deepEqual(calls,[]);
    const structure=at("#rule-check-output > [data-layer=G1]");
    assert.match(await structure.textContent(),/核验范围 .*原稿 v0 .*下一步|下一步.*核验范围 .*原稿 v0/s);
    assert.equal(await structure.locator("blockquote").count(),0);
    assert.ok(!await at("#rule-checks").evaluate(el=>"passage" in el.evidence.save_evidence));
    await at("#rule-check-output > [data-layer=G2] > summary").click();
    const layer=at("#rule-check-output > [data-layer=G2]");
    assert.match(await layer.innerText(),/下一步/);
    await layer.getByText("DBT · 规则表原文").first().click();
    await layer.locator("[data-check-original] > summary").first().click();
    await layer.locator("[data-original-line]").first().waitFor();
    stage="receipt refresh";
    await focus.waitFor();
    assert.equal(await focus.getAttribute("data-state"),"idle");
    assert.ok(await focus.evaluate(el=>!!(el.compareDocumentPosition(document.getElementById("flow-summary"))&Node.DOCUMENT_POSITION_FOLLOWING)));
    assert.deepEqual(await focus.locator("summary").allTextContents(),[
      "我真正想让玩家体验什么？","玩家反复进行的、有意思的决策是什么？","最少需要哪些机制，才能让这种体验成立？"]);
    const decision=focus.locator("details").nth(1);
    const receipts=()=>at("#rule-checks").evaluate(el=>el.evidence.history.map(r=>r.result_id));
    const original=await receipts();
    assert.equal(original.length,1);
    const recheck=at(".ls-summary").getByRole("button",{name:"重新核验",exact:true});
    for(let i=0;i<2;i++){
      const loaded=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith("/gdd-checks") && r.ok());
      if(!i){
        await at("#rule-checks > summary").click();
        assert.ok(!await at("#rule-check-form").isVisible());
        await recheck.click();
      }else await button("刷新核验回执").click();
      await loaded;
      await at(".ls-check-message").filter({hasText:"核验回执已刷新"}).waitFor();
      if(!i) await at("#rule-checks > summary").click();
      await at("#rule-check-note").filter({hasText:"核验回执已刷新"}).waitFor();
      await answer(i+1);
      if(i===0)await decision.locator("summary").click();
      assert.ok(await decision.locator("summary").isVisible());
      assert.ok(!await decision.locator("p").isVisible());
      assert.equal(await focus.locator("details[open]").count(),2);
      assert.equal(focusPosts,i+1);
      assert.deepEqual(await receipts(),original);
      assert.ok(await layer.locator("[data-original-line]").first().isVisible());
    }
    await decision.locator("summary").click();
    await decision.getByText("decision answer 2",{exact:true}).waitFor();
    assert.deepEqual(calls,[]);
    stage="mechanics";
    await button("查看本版核验").click();
    await at("dialog[data-mechanisms][open]").waitFor();
    assert.equal(await modal.locator("[data-layer]").count(),4);
    const facts=await at("[data-mechanisms]").innerText();
    for(const text of ["原文","推断","未决","触发","条件","结果","限制","例外","10 件"]) assert.ok(facts.includes(text),text);
    await at("dialog[open]").getByRole("button",{name:"关闭",exact:true}).click();
    stage="revision";
    await at('.ls-artifact[data-version="'+first.version_id+'"]').click();
    await button("修订此版本").click();
    const body=at(".ls-artifact-edit textarea");
    const revision=(await body.inputValue()).replace("10 件","11 件").replace("10 | 件","11 | 件");
    await body.fill(revision);
    await button("保存新版本").click();
    stage="targeted retry";
    // AD-10/11. A selected root must keep its evidence and retry, without exposing other versions.
    const retry = button("仅重试机制提取");
    await retry.waitFor();
    const revisionId = await at(".ls-evidence").getAttribute("data-version");
    await button("关闭摘要").click();
    await next("restore");
    await at("#studio-summary-toggle").click();
    await at('.ls-delivery[data-root="'+revisionId+'"]').waitFor();
    assert.ok(await retry.isVisible(),"Retry must remain visible under the selected GDD");
    assert.equal(await at("#rule-check-form:visible,.ls-artifacts:visible").count(),0);
    assert.ok(await recheck.isVisible() && await recheck.isEnabled(),"Recheck must remain available for the selected GDD");
    await retry.click();
    const edited=await next("edited");
    await displayed(edited);
    await answer(3);
    assert.equal(focusPosts,2);
    assert.notEqual(edited.version_id, first.version_id);
    assert.match(await at(".ls-evidence").innerText(),/已派工 2 次/);
    assert.equal(await at("#rule-check-output > [data-layer=G4]").getAttribute("data-status"),"issue");
    assert.match(await stageList.nth(3).innerText(),/G4.*数值叠加与复算[\s\S]*有问题/);
    await stageList.nth(3).click();
    await modal.locator("[data-layer=G4][data-status=issue][open]").waitFor();
    await modal.locator("[data-finding=led_result_mismatch]").first().waitFor();
    await page.keyboard.press("Escape");
    await at(".ls-evidence summary").filter({hasText:"与上版"}).click();
    assert.match(await at(".ls-evidence").innerText(),/未变输入/);
    await button("返回项目目录").click();
    await at('.ls-delivery[data-root=""]').waitFor({state:'attached'});
    stage="manual selection before new save";
    await at("#rule-check-source").selectOption(first.source_id);
    await displayed(first);
    await answer(2);
    stage="focus";
    const draft=at("#project-chat-text");
    await draft.fill("Keep this draft");
    const typing=await next("typing");
    await displayed(typing);
    await at('.ls-evidence-note[data-result="'+typing.version_id+'"]').waitFor();
    assert.ok(await draft.evaluate(el=>el===document.activeElement));
    assert.equal(await draft.inputValue(),"Keep this draft");
    await button("关闭摘要").click();
    stage="closed";
    const last=await next("closed");
    await at('.ls-evidence-note[data-result="'+last.version_id+'"]').waitFor();
    assert.equal(await at(".ls-summary").count(),0);
    await button("查看新核验").click();
    await displayed(last);
    stage="invalidated feedback";
    await button("查看本版核验").click();
    await at("dialog[data-mechanisms][open]").waitFor();
    const dependent=at("[data-fact=feedback]");
    await dependent.getByText("反馈 · 待复核",{exact:true}).waitFor();
    assert.doesNotMatch(await dependent.innerText(),/原文/);
    assert.equal(await dependent.locator("blockquote").count(),0);
    assert.match(await at("[data-mechanisms]").innerText(),/限制 · 未决/);
    await page.keyboard.press("Escape");
    stage="exact history";
    await at("#rule-check-source").selectOption(first.source_id);
    await displayed(first);
    // Separate revision files can both be current. Keep the command bound to the displayed source.
    assert.equal(await at("#rule-checks").evaluate(el=>el.evidence.source_status),"current");
    assert.deepEqual(await receipts(),original);
    assert.ok(await recheck.isEnabled());
    await at("#rule-check-source").selectOption(last.source_id);
    await displayed(last);
    const before=calls.length;
    stage="reload";
    await page.reload();
    await at("#live-studio .ls-nav").waitFor();
    if(!await at(".ls-artifacts").count())await open();
    await displayed(last);
    assert.equal(await focus.getAttribute("data-state"),"idle");
    assert.doesNotMatch(await focus.innerText(),/experience answer/);
    assert.equal(focusPosts,2);
    assert.equal(calls.length,before);
    assert.deepEqual(calls,["revise","retry-evidence"]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),calls,versions:[first,edited,typing,last].map(j=>j.version_id),
      receiptRefreshes:2,focusPosts,prototypeAutoRefresh:true,independentCollapse:true,layerCount:4,stageBreakdown:true,stageEvidence:true,selectedRootRetry:true,manualSelectionBeforeSave:true,dbtOriginal:true,focusPreserved:true,closePreserved:true,historyVerified:true,reloadRequests:0}));
  }catch(error){
    throw new Error(stage+" "+JSON.stringify({errors,calls,focusPosts,summary:(await at(".ls-summary").allTextContents()).join("").slice(0,480)})+" "+error.stack);
  }finally{await browser.close();input.close();}
}
run().catch(error=>{console.error(error);input.close();process.exitCode=1;});
