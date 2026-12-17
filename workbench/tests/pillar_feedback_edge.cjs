// Paired Edge and Studio controls in an isolated, synthetic workspace (AD-10, ADR-0031/35).
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
const stream=input[Symbol.asyncIterator]();
async function next(phase){
  if(phase)process.stdout.write(phase+"\n");
  return JSON.parse((await stream.next()).value);
}
async function run(){
  const sample=await next();
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1490,height:980}});
  const at=selector=>page.locator(selector), errors=[], calls=[];
  let stage="pair";
  page.setDefaultTimeout(14000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",req=>{
    const route=new URL(req.url()).pathname.split("/").pop();
    if(["run","resume","send","control","check-gdd","retry-evidence","extract-mechanics","revise",
        "review-pillars","dispose-pillar-finding"].includes(route))calls.push(route);
  });
  async function open(){
    await at("#live-studio .ls-nav").waitFor();
    const folder=at(".ls-folder button[title=Harbor]");
    if(await folder.getAttribute("aria-expanded")==="true")await folder.click();
    await folder.click();
    await at('.ls-evidence[data-version="'+sample.review.version_id+'"]').waitFor();
  }
  const completed=at('[data-job=pillars][data-state=completed]');
  const retry=page.getByRole("button",{name:"仅重试支柱评审",exact:true});
  const labels=["individual_validation","proposed_rewrite","whole_set_coverage",
    "cross_pillar_conflicts","additional_pillar","mechanic_fit"];
  async function inspect(){
    const shortcut=at(".ls-summary").getByRole("button",{name:"查看六类支柱建议",exact:true});
    await shortcut.waitFor();
    assert.equal(await shortcut.count(),1);
    assert.deepEqual(await shortcut.evaluate(el=>{
      const icon=el.querySelector(':scope > svg[aria-hidden="true"]');
      const box=icon.getBoundingClientRect(),range=document.createRange();
      range.selectNodeContents(el.lastChild);
      return [box.width,box.height,Math.round(range.getBoundingClientRect().left-box.right)];
    }),[20,20,11]);
    assert.ok(await shortcut.evaluate(el=>el.previousElementSibling.matches("[data-prototype-focus],h2") &&
      el.nextElementSibling.contains(document.getElementById("flow-summary"))));
    const colors=()=>shortcut.evaluate(el=>[getComputedStyle(el).backgroundColor,getComputedStyle(el).color]);
    await page.mouse.move(1,1);
    await shortcut.evaluate(el=>el.blur());
    assert.deepEqual(await colors(),["rgb(36, 77, 140)","rgb(255, 255, 255)"]);
    await shortcut.focus();
    await page.keyboard.press("Shift+Tab");
    await page.keyboard.press("Tab");
    assert.ok(await shortcut.evaluate(el=>el.matches(":focus-visible")));
    assert.deepEqual(await colors(),["rgb(23, 58, 111)","rgb(255, 255, 255)"]);
    await shortcut.hover();
    assert.deepEqual(await colors(),["rgb(23, 58, 111)","rgb(255, 255, 255)"]);
    await shortcut.click();
    await completed.locator("dialog[data-advice][open]").waitFor();
    const aspects=completed.locator("[data-pillar-aspect]");
    assert.deepEqual(await aspects.evaluateAll(items=>items.map(el=>el.dataset.pillarAspect)),labels);
    for(const label of labels){
      const evidence=completed.locator('[data-pillar-aspect="'+label+'"]');
      assert.match(await evidence.innerText(),/原文 .*第 [0-9]+ 行/);
      assert.ok((await evidence.locator("blockquote").first().innerText()).length>0);
    }
  }
  async function decide(aspect, value, reason){
    const section=completed.locator('[data-pillar-aspect="'+aspect+'"]');
    await section.locator("details > summary").click();
    await section.locator("[name=choice]").selectOption(value);
    if(value==="retain_tension")await section.locator("[name=tension_scope]").fill("Tutorial");
    if(value==="adopt")await section.locator("[name=option_id]").selectOption("proposed_wording");
    await section.locator("[name=reason]").fill(reason);
    await section.getByRole("button",{name:"保存决定",exact:true}).click();
    await section.locator("[data-pillar-disposition]").filter({hasText:reason}).waitFor();
  }
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await open();
    stage="failure";
    await retry.waitFor();
    assert.match(await at('[data-job=pillars]').innerText(),/未完成/);
    await page.reload();
    await open();
    await retry.waitFor();
    assert.deepEqual(calls,[]);
    await next("refreshed");
    stage="retry";
    await retry.click();
    await inspect();
    await next("retried");
    stage="decisions";
    const draft=completed.locator("[data-pillar-aspect=individual_validation] details");
    const reason=draft.locator("[name=reason]");
    async function editDraft(){
      await draft.locator("summary").click();
      await draft.locator("[name=choice]").selectOption("modify");
      await draft.locator("[name=wording]").fill("Sample wording");
      await reason.fill("Unsaved draft");
    }
    await editDraft();
    await page.keyboard.press("Escape");
    await inspect();
    assert.equal(await reason.inputValue(),"Unsaved draft");
    await page.route("**/dispose-pillar-finding",async route=>{
      await reason.focus();
      await route.continue();
    },{times:1});
    await decide("cross_pillar_conflicts","retain_tension","Keep discovery");
    assert.ok(await reason.evaluate(el=>el===document.activeElement));
    assert.equal(await draft.locator("[name=choice]").inputValue(),"modify");
    assert.equal(await draft.locator("[name=wording]").inputValue(),"Sample wording");
    assert.equal(await reason.inputValue(),"Unsaved draft");
    assert.ok(await draft.evaluate(el=>el.open));
    await decide("proposed_rewrite","adopt","Use estimate");
    await decide("additional_pillar","reject","Covered elsewhere");
    await page.reload();
    await open();
    await inspect();
    assert.equal(await completed.locator("[data-pillar-disposition]").count(),3);
    assert.match(await completed.innerText(),/Keep discovery/);
    stage="new revision";
    await editDraft();
    const revised=await next("decided");
    await at("[data-job=pillars][data-state=historical]").waitFor();
    assert.ok((await completed.textContent()).includes(revised.event_id));
    await inspect();
    assert.equal(await completed.locator("[data-pillar-disposition]").count(),0);
    assert.equal(await reason.inputValue(),"");
    assert.ok(!await draft.evaluate(el=>el.open));
    await page.reload();
    await open();
    await inspect();
    assert.ok((await completed.textContent()).includes(revised.event_id));
    assert.deepEqual(calls,["retry-evidence",...Array(3).fill("dispose-pillar-finding")]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),calls,aspects:labels,decisionCount:3,
      preservedDraftAndFocus:true,draftCrossedEvents:false,historical:1,newReviewDecisions:0,refreshRequests:0,retries:1}));
  }catch(error){
    throw new Error(stage+" "+JSON.stringify({calls,errors,summary:(await at(".ls-summary").allTextContents())
      .join("").slice(0,550)})+" "+error.stack);
  }finally{await browser.close();input.close();}
}
run().catch(error=>{console.error(error);input.close();process.exitCode=1;});
