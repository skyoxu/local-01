const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const at=s=>page.locator(s),errors=[],writes=[];
  page.setDefaultTimeout(10000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(/\/(send|control|run|retry|retry-evidence|extract-mechanics|check-gdd)$/.test(new URL(r.url()).pathname))
      writes.push(new URL(r.url()).pathname);
  });
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title=Harbor]').click();
    await at('#project-flow [data-step=draft][data-status=done]').waitFor();
    if(["failed","mechanism"].includes(sample.stage))await at('#project-flow [data-step=mechanics][data-status=blocked]').waitFor();
    const ux=at('#project-flow [data-step=direction]');
    const light=el=>el.locator(".flow-icon").evaluate(node=>getComputedStyle(node).backgroundColor);
    assert.equal(await ux.getAttribute("data-status"),"waiting");
    await page.waitForFunction(()=>{
      const icon=document.querySelector("#project-flow [data-step=direction] .flow-icon");
      return icon && getComputedStyle(icon).backgroundColor==="rgb(168, 175, 185)";
    });
    await at("#project-chat-mode-toggle").click();
    await at("#project-chat-mode-design").click();
    const primary=at(".chat-actions .action-go");
    await primary.filter({hasText:"提取并核对机制"}).waitFor();
    if(sample.stage!=="mechanism"){
      const prompt=page.locator("[data-mechanics-prompt]");
      const path="/api/projects/execution/"+(sample.stage==="failed"?"retry-evidence":"extract-mechanics");
      await at("#project-chat-guide-text").filter({hasText:"交付预审缺少本版完整机制"}).waitFor();
      if(sample.stage==="exhausted")assert.match(await at("#project-chat-guide-text").innerText(),/修正已用完/);
      await primary.click();
      await prompt.getByRole("button",{name:"取消",exact:true}).click();
      assert.deepEqual(writes,[]);
      await primary.click();
      const sent=page.waitForRequest(r=>new URL(r.url()).pathname===path);
      await prompt.getByRole("button",{name:"确认提取",exact:true}).click();
      const request=await sent,receipt=await request.response();
      assert.ok(receipt.ok(),await receipt.text());
      assert.ok(request.postDataJSON().source_id);
      if(sample.stage==="failed")assert.ok(request.postDataJSON().event_id);
      else assert.equal(request.postDataJSON().focus,"");
      await at("#project-chat-mechanism [data-status=completed]").first().waitFor();
      await primary.filter({hasText:"核对视觉与交互"}).waitFor();
      assert.deepEqual(writes,[path]);
      assert.deepEqual(errors,[]);
      console.log(JSON.stringify({edge:browser.version(),scenario:sample.stage,cancelled:1,writes}));
      return;
    }
    assert.match(await at("#project-chat-guide-text").innerText(),/上次机制提取的结果待核对/);
    assert.doesNotMatch(await at(".chat-actions").innerText(),/核对视觉与交互|查看 GDD 核验/);
    assert.equal(await at("#project-chat-guide button").count(),0);
    assert.equal(await at(".chat-actions button:visible").filter({hasText:"提取并核对机制"}).count(),1);
    const task=at("#mechanics-agent-"+sample.task);
    const tab=page.getByRole("tab",{name:"提取并核对机制",exact:true});
    const bottom=at("#project-view");
    assert.equal(await bottom.evaluate(el=>el.open),false);
    for(const entry of [primary,at("#project-flow [data-step=mechanics]")]){
      await entry.click();
      await task.waitFor();
      await tab.waitFor();
      assert.equal(await tab.getAttribute("aria-selected"),"true");
      assert.equal(await at("#studio-children-toggle").getAttribute("aria-pressed"),"true");
      assert.equal(await bottom.evaluate(el=>el.open),false);
      assert.match(await task.innerText(),/只查找原回执/);
      assert.equal(await at("#project-chat-child-form").isVisible(),false);
      await task.getByRole("button",{name:"核对原结果",exact:true}).waitFor();
      await page.getByRole("button",{name:"关闭标签 · 提取并核对机制",exact:true}).click();
      await at(".ls-summary").waitFor();
      await at(".ls-child-sessions").getByRole("button",{name:/提取并核对机制/}).click();
      await task.waitFor();
      await at("#studio-children-toggle").click();
      await at(".ls-summary").waitFor();
    }
    await primary.click();
    await task.waitFor();
    // Delay the first task snapshot to exercise a chat restoring before its execution history.
    await page.route("**/api/projects/execution/events",async route=>{
      const body = route.request().postDataJSON();
      if (body && !body.task_id && body.cursor===undefined) await new Promise(resolve=>setTimeout(resolve,850));
      await route.continue();
    });
    await page.reload();
    await task.waitFor();
    assert.equal(await tab.getAttribute("aria-selected"),"true");
    assert.equal(await bottom.evaluate(el=>el.open),false);
    assert.deepEqual(writes,[]);
    const receipt=page.waitForRequest(r=>new URL(r.url()).pathname.endsWith("/execution/control"));
    await task.getByRole("button",{name:"核对原结果",exact:true}).click();
    const request=await receipt;
    assert.equal(request.postDataJSON().action,"reconcile");
    assert.equal(request.postDataJSON().task_id,sample.task);
    assert.ok((await request.response()).ok());
    assert.deepEqual(writes,["/api/projects/execution/control"]);
    const repeat=task.getByRole("button",{name:"重新提取机制",exact:true});
    const prompt=page.locator("[data-mechanics-prompt]");
    await repeat.click();
    await prompt.getByRole("button",{name:"取消",exact:true}).click();
    assert.deepEqual(writes,["/api/projects/execution/control"]);
    const sent=page.waitForRequest(r=>new URL(r.url()).pathname.endsWith("/execution/retry-evidence"));
    await repeat.click();
    await prompt.locator("button.primary").click();
    const retry=await sent;
    assert.equal(retry.postDataJSON().confirm_new_extraction,true);
    assert.equal(retry.postDataJSON().task_id,sample.task);
    const response=await retry.response();
    assert.ok(response.ok(),await response.text());
    const fresh=await response.json();
    assert.notEqual(fresh.task.task_id,sample.task);
    await at("#mechanics-agent-"+fresh.task.task_id+"[data-status=completed]").waitFor();
    // ADR-0046. Inferred details are advisory when the core action and result are verified.
    await at("#project-flow [data-step=mechanics][data-status=done]").waitFor();
    assert.equal(await at(".chat-actions").getByRole("button",{name:"查看待核对机制"}).count(),0);
    await at("#project-chat-guide-text").filter({hasText:"下一步 · 核对视觉与交互"}).waitFor();
    await primary.filter({hasText:"核对视觉与交互"}).waitFor();
    // AD-8/10, ADR-0035. A green next step must not imply completion or dispatch.
    const green=await light(ux);
    assert.equal(green,"rgb(22, 134, 76)");
    assert.equal(await ux.getAttribute("data-status"),"available");
    assert.match(await ux.getAttribute("aria-label"),/可开始/);
    assert.equal(await ux.locator(".flow-number").textContent(),"4.");
    assert.equal(await ux.locator(".flow-title").evaluate(el=>getComputedStyle(el).textDecorationLine),"none");
    assert.equal(await light(at("#project-flow [data-step=mechanics]")),green);
    assert.equal(await at("#project-flow [data-step=review]").getAttribute("data-status"),"waiting");
    const agent=at("#mechanics-agent-"+fresh.task.task_id);
    await agent.waitFor();
    for(const title of ["查看机制与出处","查看本版核验"]){
      await at("#project-chat-mechanism").getByRole("button",{name:title,exact:true}).click();
      const dialog=at("dialog.ls-inspection[open]");
      await dialog.waitFor();
      const box=await dialog.boundingBox();
      assert.ok(Math.abs(box.width-1560*.8)<1 && Math.abs(box.height-970*.8)<1, JSON.stringify(box));
      assert.ok(await dialog.evaluate(el=>el.matches(":modal")));
      if(title==="查看本版核验"){
        await dialog.getByRole("tab",{name:"GDD各阶段核验",selected:true}).waitFor();
        await dialog.getByRole("tab",{name:/玩家操作与规则/}).click();
        await dialog.locator("[data-fact]").first().waitFor();
      }
      else await dialog.locator("[data-mechanics-status]").waitFor();
      await dialog.getByRole("button",{name:"关闭",exact:true}).click();
      await agent.waitFor();
    }
    assert.equal(await bottom.evaluate(el=>el.open),false);
    assert.deepEqual(writes,["/api/projects/execution/control","/api/projects/execution/retry-evidence"]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),exactTask:true,checks:1,dismissed:1,confirmed:1,extracted:true,advisory:true,uxAvailable:true,green}));
  }catch(e){
    console.error(writes,await page.evaluate(()=>({
      stage:document.getElementById("project-flow")?.delivery?.roots?.map(r=>r.pending_stage),
      job:document.getElementById("rule-checks")?.evidence?.save_evidence?.jobs?.map(j=>[j.kind,j.state]),
      layout:document.getElementById("project-chat")?.dataset.right,
      tab:document.getElementById("project-chat-children-list")?.textContent,
      status:document.getElementById("project-chat-mechanism")?.innerText?.slice(0,160),
      saved:Object.keys(sessionStorage).filter(k=>k.startsWith("local01.mechanism-tab.")).map(k=>JSON.parse(sessionStorage.getItem(k))),
    })),errors,await at(".chat-actions").allTextContents(),await at("#project-chat-guide-text").allTextContents());
    throw e;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
