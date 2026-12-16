// AD-8/10 and ADR-0031/35. Re-enter the real UI without consuming the creator's account.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const at=s=>page.locator(s),errors=[],writes=[];
  const actions=at(".chat-actions");
  const button=name=>actions.getByRole("button",{name,exact:true});
  const row=at("#project-flow [data-step=direction]");
  const done=()=>at('#project-flow [data-step=direction][data-status=done]').waitFor();
  const pending=()=>at('#project-flow [data-step=mechanics][data-status=answer]').waitFor();
  page.setDefaultTimeout(11000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    const route=new URL(r.url()).pathname.split("/").pop();
    if(["send","resume","run","retry","control","retry-evidence","extract-mechanics","check-gdd","gdd-focus","preflight","confirm","export"].includes(route))
      writes.push(route);
  });
  let phase="start";
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title=Harbor]').click();
    await pending();
    phase="GDD stage status";
    const stages=at('.ls-summary [data-job="layers"] [data-check-stage]');
    await stages.nth(3).waitFor();
    for(const [i,expected] of ["pass","pending","pending","pending"].entries()){
      assert.equal(await stages.nth(i).getAttribute("data-status"),expected);
      assert.ok((await stages.nth(i).innerText()).includes(i?"待判定":"通过"));
    }
    await stages.nth(1).click();
    const modal=at("dialog[open] [data-stage-details] [data-layer=G2][open]");
    await modal.waitFor();
    assert.match(await modal.innerText(),/未识别到可核对的规则表/);
    await page.keyboard.press("Escape");
    phase="first start";
    await at("#project-chat-mode-toggle").click();
    await at("#project-chat-mode-design").click();
    await button("核对视觉与交互").click();
    const answers=["Rotate dial","Show time first","Disable while rotating","Flash when locked"];
    for(const [i,[step,label]] of Object.entries(sample.labels).entries()){
      phase=step;
      await at("#project-chat-timeline").getByText(label+" Check "+step+"?",{exact:false}).first().waitFor();
      await at("#project-chat-text").fill(answers[i]);
      await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
      await at("#project-chat-send").click();
    }
    phase="verified pair";
    await done();
    await pending();
    await button("查看待核对机制").waitFor();
    assert.equal(await button("核对视觉与交互").count(),0);
    assert.equal(await at("#project-flow [data-step=review]").getAttribute("data-status"),"waiting");
    const first=writes.length;
    phase="reload";
    await page.reload();
    await done();
    await button("查看待核对机制").waitFor();
    assert.equal(writes.length,first);
    phase="explicit repeat only";
    await row.click();
    await button("查看项目成果").waitFor();
    const repeat=button("另做一版视觉与交互");
    const cancelled=page.waitForEvent("dialog").then(d=>d.dismiss());
    await repeat.click();
    await cancelled;
    assert.equal(writes.length,first);
    const prompted=page.waitForEvent("dialog").then(d=>d.accept());
    await repeat.click();
    await prompted;
    phase="existing first-question duplicate";
    await button("沿用已有成果").waitFor();
    await done();
    const second=writes.length;
    assert.equal(second,first+1);
    phase="reload existing duplicate";
    await page.reload();
    await done();
    await button("沿用已有成果").click();
    await button("查看待核对机制").waitFor();
    assert.equal(await button("核对视觉与交互").count(),0);
    await done();
    await pending();
    phase="open the outstanding mechanics without re-dispatch";
    await button("查看待核对机制").click();
    await at("#project-chat-mechanism").getByRole("button",{name:"查看本版核验"}).click();
    await at("dialog[data-mechanisms][open]").waitFor();
    assert.equal(writes.length,second);
    await page.keyboard.press("Escape");
    phase="preflight preparation with outstanding evidence";
    await at("#project-flow [data-step=review]").click();
    await at("#flow-summary [data-action=review]:not([data-reason])").click();
    const dialog=page.getByRole("dialog",{name:"交付预审",exact:true});
    await dialog.waitFor();
    const summary=dialog.locator("[data-eligible=false]");
    assert.equal(await dialog.evaluate(el=>el.matches(":modal")),true);
    const bounds=await dialog.boundingBox();
    assert.ok(Math.abs(bounds.width-1560*.8)<2 && Math.abs(bounds.height-970*.8)<2);
    await dialog.locator("[data-review-next]").filter({hasText:"机制"}).waitFor();
    await summary.waitFor();
    assert.equal(await summary.locator("[data-review-issues='GDD 各阶段核验'] li").count(),3);
    assert.ok(await summary.locator("[data-review-issues='机制与规则'] li").count()>=1);
    assert.ok(await summary.locator("[data-review-issues='视觉与交互']").count());
    assert.match(await summary.innerText(),/待判定/);
    const inferred=summary.locator("li").filter({hasText:"可能需要先到岸边"});
    assert.match(await inferred.innerText(),/拾取.*生效条件.*推断待确认/);
    await inferred.getByText("查看原文",{exact:true}).click();
    assert.match(await inferred.locator("blockquote").innerText(),/第 3 行.*按 E/);
    for(const [index,name] of ["DBT","RT","LED"].entries()){
      const row=summary.locator('[data-review-issues="GDD 各阶段核验"] li').filter({hasText:"G"+(index+2)});
      await row.locator("summary").click();
      assert.ok((await row.locator("pre").innerText()).startsWith("## "+name));
    }
    assert.equal(await at("#delivery-preflight").getByRole("button",{name:"启动交付预审"}).count(),0);
    assert.equal(await at("#flow-summary [data-action=sign][data-reason]").count(),1);
    assert.equal(await at("#flow-summary [data-action=export][data-reason]").count(),1);
    assert.equal(writes.length,second);
    await dialog.getByRole("button",{name:"查看机制与各阶段核验"}).click();
    await at("dialog[data-mechanisms][open]").waitFor();
    await page.keyboard.press("Escape");
    await dialog.waitFor();
    await dialog.getByRole("button",{name:"关闭交付预审"}).click();
    await dialog.waitFor({state:"hidden"});
    await at("#flow-summary [data-action=review]").click();
    await dialog.waitFor();
    await page.keyboard.press("Escape");
    await dialog.waitFor({state:"hidden"});
    await button("查看交付材料").click();
    await dialog.waitFor();
    await dialog.getByRole("button",{name:"返回项目目录"}).click();
    await dialog.waitFor({state:"hidden"});
    await at('.ls-delivery[data-root=""]').waitFor({state:"attached"});
    assert.equal(writes.length,second);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),first,second,preflightGaps:true,stagePending:true,retained:true,reopened:true,mechanismReceipt:true,duplicates:0,reloadWrites:0}));
  }catch(e){
    console.error(phase,errors,writes,await at("#flow-summary [data-action=review]").getAttribute("data-reason"),
      (await at(".ls-delivery").allTextContents()).join("").slice(0,400),await row.getAttribute("data-status"),(await actions.allTextContents()).join("").slice(0,320),
      (await at("#project-chat-guide-text").allTextContents()).join("").slice(-200));
    throw e;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1;});
