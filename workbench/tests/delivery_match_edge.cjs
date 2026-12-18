// AD-11 and ADR-0031/35. Local test service with genuine one-time pairing and no public network.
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
  const page=await context.newPage(),errors=[],graphs=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(10000);
  const at=s=>page.locator(s),button=name=>page.getByRole("button",{name,exact:true});
  const section=at(".ls-delivery"),field=at("#project-chat-text");
  const search=section.getByRole("searchbox");
  let phase="pair";
  const settled=()=>page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
  async function choose(item){
    const reply=page.waitForResponse(r=>r.url().endsWith("/delivery/select"));
    await item.click();
    const receipt=await (await reply).json();
    assert.ok(receipt.generation,JSON.stringify(receipt.error));
    await at('.ls-delivery[data-generation="'+receipt.generation+'"]').waitFor({state:"attached"});
    return receipt;
  }
  const modal=page.getByRole("dialog",{name:"交付预审",exact:true});
  const materials=()=>modal.getByRole("tab",{name:/关联材料/}).click()
  const status=()=>modal.getByRole("tab",{name:"交付预审",exact:true}).click()
  const open=async()=>{await at("#flow-summary [data-action=review]").click();await modal.waitFor()};
  const close=async()=>{await modal.getByRole("button",{name:"关闭交付预审"}).click();await modal.waitFor({state:"hidden"})};
  async function select(data){
    const entry=at("#flow-summary [data-action=review]:not([data-reason])");
    await entry.click();
    const dialog=page.getByRole("dialog",{name:"本次预审使用哪份 GDD？"});
    await dialog.waitFor();
    await dialog.getByText("取消").click();
    assert.equal(await section.getAttribute("data-root"),"");
    assert.equal(await at(".ls-artifacts:visible").count(),1);
    await entry.click();
    let report=await choose(at('[data-root-choice="'+data.root+'"]'));
    assert.equal(await at(".ls-artifacts:visible").count(),0);
    assert.equal(await at("[data-root-choice]").count(),0);
    assert.equal(report.root_id,data.root);
    assert.equal(report.eligible,data===sample.a);
    assert.equal(report.mechanics_auto,true);
    assert.equal(report.pins.mechanics.id,data.mechanics);
    assert.equal(report.pins.pillars.id,data.pillars);
    assert.notEqual(report.prototype.state,"choice");
    await modal.locator('[data-mechanics-auto]:visible').filter({hasText:"已自动采用本版唯一可用"}).waitFor();
    assert.equal(await modal.getByRole("button",{name:"选择机制提取依据"}).count(),0);
    if(data.blocked){
      const warning=modal.locator('[data-extraction-conflict]:visible');
      await warning.locator('summary').click();
      assert.match(await warning.innerText(),/循环无法退出/);
      assert.match(await warning.innerText(),/必要目标不可达/);
      assert.equal(await at('[data-option="'+data.blocked+'"]').count(),0);
      // Reopen an existing tree without a mechanics selection, as saved by the previous release.
      await materials();
      assert.equal(report.pins.ux.id,data.ux[0]);
      assert.equal(await at('[data-option="'+data.ux[0]+'"]').getAttribute("aria-pressed"),"true");
      await choose(modal.getByRole("button",{name:"取消选择视觉与交互"}));
      const cleared=await choose(modal.getByRole("button",{name:"取消选择机制与规则"}));
      assert.equal(cleared.match_mechanics,true);
      assert.equal(cleared.pins.mechanics,undefined);
      await close();
      report=await choose(at("#flow-summary [data-action=review]"));
      assert.equal(report.mechanics_auto,true);
      assert.equal(report.pins.ux,undefined);
      assert.equal(report.pins.mechanics.id,data.mechanics);
      assert.equal(report.eligible,true);
      await modal.locator('[data-mechanics-auto]:visible').waitFor();
    }
    const actual=await at("[data-file]").evaluateAll(nodes=>nodes.map(n=>n.dataset.file).sort());
    assert.deepEqual(actual,Object.keys(data.files).sort());
    const options=await at("[data-option]").evaluateAll(nodes=>nodes.map(n=>n.dataset.option).sort());
    const brief=actual.find(id=>data.files[id]==="brief.md");
    assert.deepEqual(options,[brief,data.mechanics,data.pillars,...data.ux].sort());
    await materials()
    if(data===sample.a){
      await page.setViewportSize({width:390,height:810})
      const panel=modal.getByRole('tabpanel')
      await panel.waitFor()
      const size=await panel.evaluate(el=>({
        width:el.clientWidth,scroll:el.scrollWidth,
        overflow:[...el.querySelectorAll('*')].filter(n=>n.getBoundingClientRect().right>el.getBoundingClientRect().right)
          .slice(0,5).map(n=>[n.tagName,n.className,n.clientWidth])
      }))
      assert.ok(size.width>200&&size.scroll<=size.width+1,JSON.stringify(size))
      assert.equal(await modal.locator('.ls-review-columns').evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(' ').length),1)
      await page.setViewportSize({width:1560,height:970})
      assert.equal(await modal.locator('.ls-review-columns').evaluate(el=>getComputedStyle(el).gridTemplateColumns.split(' ').length),2)
    }
    await search.fill(data.root.slice(0,14));
    await status()
    await materials()
    assert.equal(await search.inputValue(),data.root.slice(0,14))
    assert.equal(await at("[data-file]").count(),1);
    await search.fill(data===sample.a?sample.b.root:sample.a.root);
    assert.equal(await at("[data-file]").count(),0);
    assert.equal(await at("[data-option]").count(),0);
    await search.fill("");
    await close();
    await field.fill("Discuss this design @");
    await at("#project-chat-mentions [role=option]").first().waitFor();
    const mentions=await at("#project-chat-mentions [role=option]").evaluateAll(nodes=>nodes.map(n=>n.dataset.version).sort());
    assert.deepEqual(mentions,actual);
    graphs.push({root:data.root,files:actual,options,mentions,foreign_search:0,cross_tree:0});
    return report;
  }
  async function ask(pattern){
    await field.fill("下一步？");
    await settled();
    const response=page.waitForResponse(r=>r.url().endsWith("/delivery/tree"));
    await at("#project-chat-send").click();
    await response;
    await at("#project-chat-guide-note").filter({hasText:pattern}).waitFor();
    // A selected tree can be inspected even when the service has blocked submission.
    const ready=!!(await at("#project-flow").evaluate(el=>el.delivery?.root_id));
    // The unmounted native controls retain their disabled state until the Studio summary reopens.
    const mounted=await section.count()>0;
    const locked=mounted?"[data-reason]":":disabled";
    const enabled=at("#flow-summary button:enabled:not([data-reason])");
    assert.equal(await at("#flow-summary button"+locked).count(),ready?2:3);
    assert.equal(await enabled.count(),Number(ready));
    if(ready) assert.deepEqual(await enabled.evaluate(e=>
      [getComputedStyle(e).backgroundColor,getComputedStyle(e).color]),["rgb(37, 99, 235)","rgb(255, 255, 255)"]);
    await field.fill("");
    await settled();
  }
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await page.waitForFunction(id=>studioNavigation()?.thread===id,sample.anchor);
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
    phase="first tree";
    assert.equal((await select(sample.a)).eligible,true);
    const cited=Object.keys(sample.a.files).find(id=>sample.a.files[id]==="DESIGN.md");
    await at('#project-chat-mentions [data-version="'+cited+'"]').click();
    await at("#project-chat-pins button").waitFor();
    await settled();
    await next("before");
    phase="same-root reference";
    const response=page.waitForResponse(r=>r.url().endsWith("/chat/send"));
    await at("#project-chat-send").click();
    const receipt=await (await response).json();
    assert.equal(receipt.turn?.mentions?.[0]?.version_id,cited,JSON.stringify(receipt.error));
    await at("#project-chat-pins button").waitFor({state:"hidden"});
    await next("sent");
    phase="optional selected group";
    await open();
    await materials()
    await choose(at('[data-option="'+sample.a.ux[0]+'"]'));
    await status()
    await next("damage");
    await modal.getByRole("button",{name:"刷新选材"}).click();
    await at('[data-eligible=false]').filter({hasText:"EXPERIENCE.md"}).waitFor();
    await close();
    await ask(/EXPERIENCE.md/);
    await open();
    phase="explicit deselection";
    await materials()
    assert.equal((await choose(section.getByRole("button",{name:/取消选择视觉与交互/}))).eligible,true);
    await status()
    await next("cleared");
    await close();
    await ask(/交付预审未完成/);
    await open();
    assert.equal(await at('#project-flow [data-step="review"]').getAttribute("data-status"),"waiting");
    assert.equal(await at('#flow-summary button[data-reason]').count(),2);
    assert.equal(await section.locator("small").filter({hasText:"no_design_excerpt"}).count(),2);
    await choose(modal.getByRole("button",{name:"返回项目目录"}));
    phase="missing pair before first selection";
    await at("#flow-summary [data-action=review]:not([data-reason])").click();
    const incomplete=at('[data-root-choice="'+sample.incomplete.root+'"]');
    assert.ok(await incomplete.isDisabled());
    assert.match(await incomplete.innerText(),/视觉与交互/);
    await page.getByRole("dialog").getByText("取消").click();
    // Recover a previously selected tree with material loss after the original choice.
    await button("关闭摘要").click();
    const missing=await next("recover");
    await at("#studio-summary-toggle").click();
    await at('.ls-delivery[data-root="'+sample.incomplete.root+'"]').waitFor();
    await open();
    const gap=missing.gaps.find(g=>g.actual==="missing_members");
    assert.equal(gap.expected,sample.incomplete.group);
    assert.deepEqual(gap.files,["EXPERIENCE.md"]);
    assert.equal(await at('[data-kind="ux"] [data-option]').count(),0);
    await at('[data-eligible=false]').filter({hasText:"EXPERIENCE.md"}).waitFor();
    await button("准备补齐本稿的视觉与交互").click();
    assert.equal(await field.inputValue(),"核对视觉与交互");
    assert.equal(await at("#project-chat-mode-name").innerText(),"开始GDD创作");
    await field.fill("");
    await at("#project-chat-mode-exit").click();
    await settled();
    await choose(button("返回项目目录"));
    phase="second tree";
    const pending=await select(sample.b);
    assert.equal(pending.eligible,false);
    assert.ok(pending.gaps.some(g=>g.location==="ux"&&g.actual==="ambiguous"));
    await field.press("Escape");
    await ask(/有多版/);
    phase="complete last group";
    await open();
    await materials()
    const ready=await choose(at('[data-option="'+sample.b.ux[1]+'"]'));
    await status()
    assert.equal(ready.eligible,true,JSON.stringify(ready.gaps));
    await close();
    await ask(/手动启动交付预审/);
    assert.equal(await at('#project-flow [data-step="review"]').getAttribute("data-status"),"ready");
    phase="closed summary";
    await button("关闭摘要").click();
    await section.waitFor({state:"detached"});
    await ask(/手动启动交付预审/);
    phase="reopen with closed summary";
    await page.reload();
    // startOperator installs studioNavigation only after asynchronous identity verification.
    await at("#studio-summary-toggle").waitFor({state:"visible"});
    await page.waitForFunction(id=>studioNavigation()?.thread===id,sample.anchor);
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
    await page.waitForFunction(id=>document.getElementById("project-flow")?.delivery?.root_id===id,sample.b.root);
    assert.equal(await section.count(),0);
    await ask(/手动启动交付预审/);
    assert.equal(await section.count(),0);
    const refreshing=page.waitForResponse(r=>r.url().endsWith("/delivery/tree"));
    await at("#studio-summary-toggle").click();
    await (await refreshing).finished();
    await open();
    await at('.ls-delivery[data-root="'+sample.b.root+'"] [data-eligible=true]').waitFor();
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),graphs,selected:ready.pins.ux.id,
      original_thread:sample.anchor,stale:"EXPERIENCE.md",explicit_deselection:true,blocked_empty:true,manual_next:true,reopened:true,closed_reload_next:true,unselected_missing:gap.files,prepared_only:true}));
  }catch(error){
    console.error(phase,error,errors,(await section.innerText({timeout:800}).catch(()=>"No delivery panel")).slice(0,960));
    process.exitCode=1;
  }finally{
    await context.close();
    input.close();
  }
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1});
