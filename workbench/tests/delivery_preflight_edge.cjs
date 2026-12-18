// AD-11, ADR-0031/35. A fresh paired Edge profile, isolated project and real summary controls.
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
  const page=await context.newPage(),errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("response",r=>{if(r.status()>=400)errors.push([new URL(r.url()).pathname,r.status()])});
  page.setDefaultTimeout(12000);
  const at=s=>page.locator(s),button=name=>page.getByRole("button",{name,exact:true});
  const review=at("#delivery-preflight"),summary=at("#flow-summary");
  const click=name=>button(name).click();
  const state=value=>at('[data-review="'+value+'"]').waitFor();
  const ready=async()=>{
    await at("#studio-summary-toggle").waitFor();
    await page.waitForFunction(id=>studioNavigation()?.thread===id,sample.anchor);
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
  }
  async function ask(pattern){
    await at("#project-chat-text").fill("下一步？");
    await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
    await at("#project-chat-send").click();
    await at("#project-chat-guide-note").filter({hasText:pattern}).waitFor();
    await at("#project-chat-text").fill("");
  }
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await ready();
    const selector=at("#flow-summary [data-action=review]:not([data-reason])");
    const writes=[];
    page.on("request",r=>{
      if(r.url().endsWith("/delivery/select"))writes.push(r.postDataJSON().action);
    });
    const dialog=page.getByRole("dialog",{name:"交付预审",exact:true});
    const guide=dialog.locator("[data-review-next]");
    async function reopen(){
      await selector.click();
      await dialog.waitFor();
    }
    async function close(){
      await dialog.getByRole("button",{name:"关闭交付预审"}).click();
      await dialog.waitFor({state:"hidden"});
    }
    await at("#project-chat-actions .action-go").filter({hasText:"交付预审"}).click();
    await dialog.waitFor();
    await at('.ls-delivery[data-root="'+sample.root+'"]').waitFor();
    assert.equal(await at("[data-root-choice]").count(),0);
    assert.deepEqual(writes,["prepare"]);
    const materials=dialog.getByRole("tab",{name:/关联材料/})
    const status=dialog.getByRole("tab",{name:"交付预审",exact:true})
    assert.equal(await status.getAttribute("aria-selected"),"true")
    await status.focus()
    await page.keyboard.press("ArrowRight")
    assert.equal(await materials.getAttribute("aria-selected"),"true")
    assert.equal(await dialog.getByRole('tabpanel').count(),1)
    await at('[data-option="'+sample.empty+'"]').click();
    await status.click();
    await state("incomplete");
    await at('[data-eligible=true]').waitFor();
    assert.match(await review.innerText(),/未找到可核对的设计正文/);
    await review.getByText("检查依据",{exact:true}).click();
    assert.match(await review.innerText(),/no_design_excerpt/);
    assert.equal(await review.locator("button:not(.ls-identifier button)").count(),0);
    await materials.click()
    await at('[data-option="'+sample.brief+'"]').click();
    await status.click();
    await state("ready");
    const reviewShortcut=summary.getByRole("button",{name:/交付预审/});
    await guide.filter({hasText:"尚未启动预审"}).waitFor();
    await close();
    await reviewShortcut.locator('svg[aria-hidden=true]').waitFor();
    const size=await reviewShortcut.boundingBox();
    await reviewShortcut.hover({position:{x:size.width-10,y:size.height/2}});
    await page.waitForFunction(el=>getComputedStyle(el).backgroundColor==="rgb(29, 78, 216)",await reviewShortcut.elementHandle());
    await reviewShortcut.click({position:{x:size.width-10,y:size.height/2}});
    await dialog.waitFor();
    assert.ok(await dialog.evaluate(el=>el.matches(":modal")&&el.contains(document.activeElement)));
    assert.deepEqual(writes,["prepare","select","select"]);
    const green=["rgb(8, 118, 79)","rgb(6, 93, 64)"];
    const red=["rgb(180, 35, 47)","rgb(148, 28, 39)"];
    const white=["rgb(255, 255, 255)","rgb(241, 245, 249)","rgb(30, 41, 59)"];
    async function verifyChoice(name,[normal,highlight,ink="rgb(255, 255, 255)"]){
      await page.mouse.move(0,0);
      const el=await button(name).elementHandle();
      const colors=async background=>page.waitForFunction(({el,background,ink})=>{
        const style=getComputedStyle(el);
        return style.backgroundColor===background&&style.color===ink&&style.borderStyle==="solid";
      },{el,background,ink});
      await colors(normal);
      await el.hover();
      await colors(highlight);
      await page.mouse.move(0,0);
      await colors(normal);
    }
    await button("仅本地检查与复用").waitFor();
    await guide.filter({hasText:"预算"}).waitFor();
    assert.equal(await review.locator("button[data-interview-action]").count(),0);
    const progress=at('.ls-summary-tip[data-channel="preflight"][data-tone="running"]');
    async function visibleProgress(){
      await progress.waitFor();
      assert.match(await progress.innerText(),/交付预审/);
      assert.equal(await progress.locator("svg").evaluate(el=>getComputedStyle(el).animationName),"ls-refresh-spin");
      // Check the actual paint order over the modal backdrop, not just DOM visibility.
      await page.waitForFunction(()=>{
        const el=document.querySelector('.ls-summary-tip[data-channel="preflight"][data-tone="running"]');
        if(!el)return false;
        const r=el.getBoundingClientRect();
        el.style.pointerEvents="auto";
        try{return r.top>=0&&r.top<65&&el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}
        finally{el.style.removeProperty("pointer-events")}
      },null,{timeout:1500});
    }
    assert.equal(await progress.count(),0);
    await next("ready");
    await review.getByRole("checkbox").check();
    let starts=0;
    page.on("request",r=>{
      if(r.url().endsWith("/delivery/preflight")&&r.postDataJSON().action==="review")starts++;
    });
    await page.route("**/delivery/preflight",async route=>{
      const response=await route.fetch({maxRedirects:0});
      assert.ok(response.ok());
      await route.abort();
    },{times:1});
    await click("启动交付预审");
    await dialog.getByRole("alert").filter({hasText:"正在核对交付进度"}).waitFor();
    await visibleProgress();
    await state("running");
    await visibleProgress();
    await close();
    await page.waitForTimeout(5400);
    await visibleProgress();
    await reopen();
    await visibleProgress();
    await next("running");
    await state("conflict");
    await progress.waitFor({state:"detached"});
    assert.equal(starts,1);
    const lights=()=>at("#project-flow li").evaluateAll(rows=>rows.slice(-3).map(row=>
      getComputedStyle(row.querySelector(".flow-icon")).backgroundColor));
    const gray="rgb(168, 175, 185)";
    assert.deepEqual(await lights(),["rgb(207, 65, 65)",gray,gray]);
    const conflict=at('[data-finding="conflict"]');
    const original=await conflict.innerText();
    assert.match(original,/single-player offline/);
    assert.match(original,/two-player online/);
    await guide.filter({hasText:"矛盾"}).waitFor();
    await close();
    await ask(/Player count/);
    await reopen();
    await next("conflict");
    await verifyChoice("进入访谈",green);
    await conflict.getByRole("button",{name:"进入访谈"}).click();
    await verifyChoice("已确认未发送，重试原追问",green);
    await click("已确认未发送，重试原追问");
    await button("核对追问回执").waitFor();
    await verifyChoice("核对追问回执",green);
    assert.equal(await button("已确认未发送，重试原追问").count(),0);
    const checked=page.waitForResponse(r=>r.url().endsWith("/execution/control"));
    await click("核对追问回执");
    assert.ok((await checked).ok());
    assert.ok(await button("关闭本次追问").isDisabled());
    await review.getByLabel("关闭原因").fill("Unknown outcome verified, close this attempt.");
    await verifyChoice("关闭本次追问",red);
    await click("关闭本次追问");
    await click("请求本轮追问");
    await review.getByLabel("你的决定").waitFor();
    await verifyChoice("暂停并返回预审",white);
    const answers=review.getByRole("group",{name:"预审访谈回答"});
    const preferred=answers.locator("button.recommended-answer");
    await answers.waitFor();
    assert.equal(await answers.getByRole("button").count(),2);
    assert.equal(await answers.locator(".checkpoint-recommended").count(),1);
    assert.equal(await preferred.locator("strong").innerText(),"建议");
    assert.equal(await answers.getByRole("button").nth(1).getAttribute("aria-description"),"模型建议");
    const savedOptions=await answers.innerText();
    if(sample.modelAnswers)assert.match(savedOptions,/战役保留单人，在线演示采用双人/);
    await click("暂停并返回预审");
    await button("继续预审访谈").waitFor();
    await verifyChoice("继续预审访谈",green);
    await page.reload();
    await ready();
    assert.equal(await dialog.count(),0);
    await reopen();
    await click("继续预审访谈");
    await answers.waitFor();
    assert.equal(await answers.innerText(),savedOptions);
    const custom="Campaign and online demo use different modes.";
    await review.getByLabel("你的决定").fill(custom);
    await verifyChoice("记录回答",green);
    if(sample.modelAnswers)await preferred.click();
    else await click("记录回答");
    await review.getByText(/已明确本次原型/).waitFor();
    const recorded=review.locator("section[aria-label=预审访谈]").getByText(/已回答/);
    await recorded.waitFor();
    assert.equal(await recorded.innerText(),"已回答 · "+(sample.modelAnswers?"战役保留单人，在线演示采用双人。":custom));
    assert.equal(await answers.count(),0);
    await verifyChoice("结束访谈，返回预审",red);
    await click("结束访谈，返回预审");
    await review.getByText(/已回到预审/).waitFor();
    await conflict.locator("summary").click();
    await conflict.getByLabel(/引文起始位置/).fill("410");
    await conflict.getByLabel("说明排除理由").fill("The campaign rule explicitly excludes the separately scoped online demo.");
    await click("记录依据，稍后复审");
    await state("incomplete");
    assert.equal(await review.locator("button[data-interview-action]").count(),0);
    async function passedReview(){
      await state("passed");
      await progress.waitFor({state:"detached"});
      assert.equal(await review.locator("section[aria-label=预审访谈],button[data-interview-action],button.primary,textarea").count(),0);
      const history=review.locator("details.ls-preflight-history");
      const title=history.locator("summary");
      assert.equal(await title.innerText(),"预审访谈记录 · 1 条");
      assert.equal(await history.evaluate(e=>e.open),false);
      await title.click();
      assert.equal(await history.locator("small").innerText(),"已回答 · "+(sample.modelAnswers?"战役保留单人，在线演示采用双人。":custom));
      assert.equal(await history.locator("button,input,textarea").count(),0);
      await verifyChoice("前往创作者签认",green);
    }
    let release;
    const hold=new Promise(done=>{release=done});
    await page.route("**/delivery/preflight",async route=>{await hold;await route.continue()},{times:1});
    await click("手动复审 · 复用有效证据");
    try{await visibleProgress()}finally{release()}
    await passedReview();
    assert.deepEqual(await lights(),["rgb(22, 134, 76)",gray,gray]);
    await guide.filter({hasText:"签认"}).waitFor();
    await click("前往创作者签认");
    await dialog.waitFor({state:"hidden"});
    const ownerDialog=page.getByRole("dialog",{name:"创作者签认（H1）"});
    await ownerDialog.waitFor();
    await button("关闭交付操作").click();
    const signedAction=at("#project-chat-actions .action-go").filter({hasText:"创作者签认"});
    await signedAction.waitFor();
    assert.deepEqual(await selector.evaluate(el=>[getComputedStyle(el).backgroundColor,getComputedStyle(el).textDecorationLine]),["rgb(8, 118, 79)","line-through"]);
    await ask(/已登录的用户/);
    assert.equal(await summary.getByRole("button",{name:/签认.*H1|H1.*签认/}).first().getAttribute("data-reason"),null);
    const exportShortcut=summary.getByRole("button",{name:/导出交付包/});
    assert.ok(await exportShortcut.getAttribute("data-reason"));
    await exportShortcut.click();
    await at(".ls-summary-tip").filter({hasText:/签认/}).waitFor();
    await signedAction.click();
    await ownerDialog.waitFor();
    assert.ok(await button("确认所见版本并签认 H1").isDisabled());
    assert.equal(await at("#delivery-owner").getByRole("checkbox").isChecked(),false);
    await button("关闭交付操作").click();
    await reopen();
    await passedReview();
    await close();
    await next("passed");
    await page.reload();
    await ready();
    await reopen();
    await passedReview();
    assert.equal(await at('#project-flow [data-step="review"]').getAttribute("data-status"),"done");
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),skipped:true,conflict:original,returned:true,
      progressAcrossModal:true,progressBeyondFiveSeconds:true,progressCleared:true,lost_start_response:true,retry_unsent:true,reconciled_unknown:true,closed:true,anchor:sample.anchor,restored:true,explicit_recheck:true,manual_consent_required:true,unsigned_export_blocked:true}));
  }catch(error){
    console.error(error,errors,(await review.innerText({timeout:800}).catch(()=>"Missing preflight")).slice(0,930));
    process.exitCode=1;
  }finally{
    await context.close();
    input.close();
  }
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1});
