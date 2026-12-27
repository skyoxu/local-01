// ADR-0055. Real Edge with a single-use launcher ticket, no production data.
const {chromium}=require(process.cwd()+"/logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run({bootstrap,original,other,note,legacy}){
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1530,height:960}});
  page.setDefaultTimeout(9000);
  let stage="open Harbor";
  const errors=[],writes=[],failed=[];
  page.on("pageerror",e=>errors.push((e.stack||e.message).slice(0,240)));
  const initial=new WeakMap();
  page.on("response",async r=>{
    if(!r.ok()&&r.url().includes("/api/")){
      const record=[r.url().split("/").pop(),r.status(),initial.get(r.request()),stage];
      failed.push(record);
      record.push((await r.json().catch(()=>null))?.error?.code);
    }
  });
  const observed=[];
  page.on("request",r=>{
    if(r.url().endsWith("/gdd-checks")){
      const {thread_id,source_id}=r.postDataJSON();
      initial.set(r,[stage,thread_id?.slice(0,7),source_id?.slice(0,7)]);
    }
    if(/delivery|gdd-check|check-gdd|rule-check/.test(r.url())&&r.method()==="POST")
      observed.push([r.url().split("/").pop(),r.postDataJSON()?.thread_id?.slice(0,7)]);
    if(/\/(send|resume|run|revise|reuse|preflight|confirm|export|fork|select)$/.test(r.url()))
      writes.push(r.url().split("/").pop());
  });
  const at=s=>page.locator(s);
  const btn=(root,name)=>root.getByRole("button",{name,exact:true});
  const summary=async()=>{
    const toggle=at("#studio-summary-toggle");
    await toggle.waitFor();
    // Opening a conversation also restores its own right panel preference.
    await page.waitForTimeout(480);
    if(await toggle.getAttribute("aria-pressed")!=="true")await toggle.click();
    await at(".ls-summary").waitFor();
  };
  const report=async()=>({
    stage,edge:browser.version(),writes,errors,failed,
    flow:await at("#project-flow [data-step]").evaluateAll(rows=>Object.fromEntries(rows.map(i=>[i.dataset.step,i.dataset.status]))),
    actions:await at("#project-chat-actions button:visible").allTextContents()
  });
  try{
    await page.goto(bootstrap,{waitUntil:"commit"});
    await at(".ls-folder button[title=Harbor]").click();
    const row=id=>at('.ls-inside [data-thread-id="'+id+'"]');
    const panel=id=>at('[data-edition-thread="'+id+'"]');
    const open=async id=>{
      await row(id).locator("button").first().click();
      await at('.ls-inside [data-thread-id="'+id+'"][aria-current=true]').waitFor();
      await summary();
      await panel(id).waitFor();
    };
    if(note){
      const done=at('#project-flow [data-step="mechanics"][data-status="done"]');
      const source=at('#rule-check-source');
      stage="original after unrelated note and copy";
      await open(original);
      await done.waitFor();
      const ownerSource=await source.inputValue();
      assert.ok(ownerSource);
      stage="check detached copy";
      await open(other);
      await page.waitForFunction(key=>{
        const current=document.querySelector("#rule-check-source")?.value;
        const state=document.querySelector('#project-flow [data-step="mechanics"]')?.dataset.status;
        return current&&current!==key&&state&&state!=="done";
      },ownerSource);
      stage="return to original after unrelated note";
      await open(original);
      await done.waitFor();
      assert.equal(await source.inputValue(),ownerSource);
      assert.deepEqual(writes,[]);
      assert.deepEqual(errors,[]);
      assert.deepEqual(failed,[]);
      console.log(JSON.stringify(await report()));
      return;
    }
    const doc=(id,kind)=>panel(id).locator('[data-document="'+kind+'"]');
    const editor=at(".ls-edition-editor");
    const text=editor.locator('textarea[aria-label="正文"]');
    const field=async(id,kind)=>{
      await doc(id,kind).click();
      await text.waitFor();
      await page.waitForFunction(()=>document.querySelector(".ls-edition-editor textarea")?.value.length>0);
      return text.inputValue();
    };
    const receive=()=>page.waitForResponse(r=>r.url().endsWith("/artifacts/revise"));
    async function submit(button){
      const receipt=receive();
      await button.click();
      const response=await receipt;
      assert.equal(response.status(),200,JSON.stringify(await response.json()).slice(0,230));
      return response.json();
    }
    async function create(title,source){
      await btn(page,"新建版本 · Harbor").click();
      const modal=page.getByRole("dialog",{name:"新建版本"});
      await modal.getByLabel("版本名称").fill(title);
      const select=modal.getByLabel("复制来源");
      assert.equal(await select.inputValue(),"");
      if(source)await select.selectOption(source);
      if(source&&process.env.EDITION_QA_DIR)await page.screenshot({path:process.env.EDITION_QA_DIR+"/copy.png"});
      const {thread_id}=await submit(btn(modal,"创建版本"));
      await modal.waitFor({state:"hidden"});
      await summary();
      await panel(thread_id).waitFor();
      return thread_id;
    }
    if(legacy){
      stage="legacy archive and unrelated Brief";
      await open(other);
      assert.equal(await btn(panel(other),"确认简报关联").count(),0);
      assert.ok((await field(other,"gdd")).length>12);
      await page.keyboard.press("Escape");
      await editor.waitFor({state:"hidden"});
      await btn(page,"新建版本 · Harbor").click();
      const modal=page.getByRole("dialog",{name:"新建版本"});
      const select=modal.getByLabel("复制来源");
      const archive=select.locator('option[value="'+other+'"]');
      await archive.waitFor({state:"attached"});
      assert.equal(await select.inputValue(),"");
      assert.equal(await archive.isDisabled(),true);
      assert.match(await archive.textContent(),/缺少简报，仅供参考/);
      await select.selectOption(original);
      await modal.getByText(/保留原有的关联核对状态/).waitFor();
      const {thread_id:copied}=await submit(btn(modal,"创建版本"));
      await modal.waitFor({state:"hidden"});
      await summary();
      await panel(copied).waitFor();
      await doc(copied,"brief").waitFor();
      await doc(copied,"gdd").waitFor();
      const link=id=>btn(panel(id),"确认简报关联");
      stage="review current pair before linking";
      await link(copied).waitFor();
      const brief=await doc(copied,"brief").getAttribute("data-head");
      const draft=await doc(copied,"gdd").getAttribute("data-head");
      if(process.env.EDITION_QA_DIR)await page.screenshot({path:process.env.EDITION_QA_DIR+"/brief-before.png"});
      const post=page.waitForResponse(r=>r.url().endsWith("/artifacts/reuse"));
      const ready=page.waitForResponse(async r=>{
        if(!r.url().endsWith("/history")||r.request().postDataJSON()?.thread_id!==copied)return false;
        const guide=(await r.json()).guide_inputs;
        return guide?.drafts?.some(d=>d.version_id===draft&&d.brief_verified&&d.ready);
      });
      await link(copied).click();
      const receipt=await post;
      assert.equal(receipt.status(),200);
      const request=receipt.request().postDataJSON();
      assert.equal(request.thread_id,copied);
      assert.equal(request.target.version_id,draft);
      assert.equal(request.source.version_id,brief);
      await panel(copied).getByText("已确认本版简报与 GDD 的关联。").waitFor();
      await ready;
      await link(copied).waitFor({state:"hidden"});
      await at('#project-flow [data-step="brief"][data-status="done"]').waitFor();
      if(process.env.EDITION_QA_DIR)await page.screenshot({path:process.env.EDITION_QA_DIR+"/brief-after.png"});
      stage="sibling remains unlinked";
      await open(original);
      await link(original).waitFor();
      await open(copied);
      await doc(copied,"gdd").waitFor();
      assert.equal(await link(copied).count(),0);
      stage="reopen confirmed copy";
      await page.reload();
      await summary();
      await doc(copied,"gdd").waitFor();
      assert.equal(await link(copied).count(),0);
      assert.equal(await doc(copied,"gdd").getAttribute("data-head"),draft);
      assert.equal(await doc(copied,"brief").getAttribute("data-head"),brief);
      assert.deepEqual(errors,[]);
      assert.deepEqual(failed,[]);
      assert.deepEqual(writes,["revise","reuse"]);
      console.log(JSON.stringify({...await report(),copied,missing_brief_disabled:true,archive_readable:true,
        sibling_unlinked:true,confirmed_after_reload:true,guide_ready:true}));
      return;
    }
    const step=name=>at('#project-flow [data-step="'+name+'"]');
    const noGdd=async()=>{
      await page.waitForFunction(()=>["draft","mechanics","direction"].every(name=>{
        const el=document.querySelector('#project-flow [data-step="'+name+'"]');
        return el&&el.dataset.status!=="done";
      }));
      assert.equal(await btn(page,"查看核验").isVisible(),false);
    };
    const checkSelectors=async()=>{
      assert.equal(await btn(page,"确认简报关联").count(),0);
      for(const label of ["切换简报","切换设计稿","选择其他 GDD","选择预审 GDD","调整选材","另存到本会话"])
        assert.equal(await btn(page,label).isVisible(),false,label);
    };
    stage="switch from existing GDD to brief only";
    await open(original);
    await at('#project-flow [data-step="draft"][data-status="done"]').waitFor();
    await at('#project-flow [data-step="mechanics"][data-status="done"]').waitFor();
    await open(other);
    await noGdd();
    await checkSelectors();
    stage="edit before first GDD";
    const brief=await field(other,"brief");
    assert.ok(brief.length>10&&await text.isEditable());
    await text.fill(brief+"\nBrief only");
    for (const width of [810,1530]) {
      await page.setViewportSize({width,height:960});
      await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true)))));
      assert.ok(await editor.isVisible(),"Draft lost during resize");
      assert.equal(await text.inputValue(),brief+"\nBrief only");
    }
    await btn(editor,"保存修订").click();
    await submit(btn(editor,"确认保存"));
    await editor.waitFor({state:"hidden"});
    await page.reload();
    await summary();
    await panel(other).waitFor();
    await noGdd();
    assert.equal(await field(other,"brief"),brief+"\nBrief only");
    await page.keyboard.press("Escape");
    await editor.waitFor({state:"hidden"});
    stage="new blank version";
    const blank=await create("Empty version");
    await noGdd();
    stage="copy only Brief and GDD";
    const copied=await create("Copy of Harbor",original);
    assert.notEqual(blank,copied);
    await at('#project-flow [data-step="draft"][data-status="done"]').waitFor();
    assert.notEqual(await step("mechanics").getAttribute("data-status"),"done");
    await checkSelectors();
    stage="locked brief";
    await field(copied,"brief");
    assert.equal(await text.isEditable(),false);
    await page.keyboard.press("Escape");
    await editor.waitFor({state:"hidden"});
    stage="GDD warning";
    const gdd=await field(copied,"gdd");
    assert.ok(gdd.length>12);
    await text.fill(gdd+"\nEdited copy");
    const count=writes.length;
    await btn(editor,"保存修订").click();
    await btn(editor,"确认保存").waitFor();
    assert.match(await editor.innerText(),/重新核验/);
    assert.match(await editor.innerText(),/机制/);
    assert.equal(count,writes.length);
    if(process.env.EDITION_QA_DIR)await page.screenshot({path:process.env.EDITION_QA_DIR+"/editor.png"});
    stage="GDD save";
    const changed=await submit(btn(editor,"确认保存"));
    await editor.waitFor({state:"hidden"});
    await page.waitForFunction(()=>[...document.querySelectorAll("#project-chat-actions button")]
      .some(b=>b.offsetWidth&&/重新核验|核验 GDD|查看核验|核验设计稿/.test(b.textContent)));
    const edited=await report();
    assert.ok(!["done","answer"].includes(edited.flow.mechanics));
    assert.notEqual(edited.flow.review,"done");
    assert.notEqual(edited.flow.sign,"done");
    stage="restore exact previous GDD";
    assert.equal(await field(copied,"gdd"),gdd+"\nEdited copy");
    const history=editor.getByLabel("保存历史");
    await history.selectOption({index:1});
    await page.waitForFunction(s=>document.querySelector(".ls-edition-editor textarea")?.value===s,gdd);
    assert.equal(await text.inputValue(),gdd);
    await btn(editor,"恢复此稿").click();
    await btn(editor,"确认恢复").waitFor();
    assert.match(await editor.innerText(),/重新核验/);
    const restored=await submit(btn(editor,"确认恢复"));
    assert.notEqual(changed.artifact.version_id,restored.artifact.version_id);
    await editor.waitFor({state:"hidden"});
    stage="reload and switch back";
    await page.reload();
    await summary();
    await panel(copied).waitFor();
    assert.equal(await field(copied,"gdd"),gdd);
    await page.keyboard.press("Escape");
    await editor.waitFor({state:"hidden"});
    await open(blank);
    await noGdd();
    await open(original);
    assert.equal(await field(original,"gdd"),gdd);
    await page.keyboard.press("Escape");
    await editor.waitFor({state:"hidden"});
    stage="invalidate existing checks";
    await at('#project-flow [data-step="mechanics"][data-status="done"]').waitFor();
    await field(original,"gdd");
    await text.fill(gdd+"\nChanged after verification");
    await btn(editor,"保存修订").click();
    await btn(editor,"取消确认").click();
    assert.equal(await text.inputValue(),gdd+"\nChanged after verification");
    await btn(editor,"保存修订").click();
    const invalidated=await submit(btn(editor,"确认保存"));
    await editor.waitFor({state:"hidden"});
    await panel(original).locator('[data-head="'+invalidated.artifact.version_id+'"]').waitFor();
    await page.waitForFunction(()=>{
      const state=document.querySelector('#project-flow [data-step="mechanics"]')?.dataset.status;
      return state&&!["done","answer"].includes(state)&&[...document.querySelectorAll("#project-chat-actions button")]
          .some(b=>b.offsetWidth&&/重新核验|核验 GDD|查看核验|核验设计稿/.test(b.textContent));
    });
    const afterInvalidation=await report();
    if(process.env.EDITION_QA_DIR)await page.screenshot({path:process.env.EDITION_QA_DIR+"/saved.png"});
    stage="recheck and cancel";
    await btn(at("#project-chat-actions"),"重新核验").click();
    const prompt=at(".ls-refresh-prompt");
    await prompt.waitFor();
    await btn(prompt,"取消").click();
    await prompt.waitFor({state:"hidden"});
    const resume=new Promise(resolve=>input.once("line",line=>resolve(JSON.parse(line))));
    console.log("before-recheck");
    assert.ok((await resume).confirm_recheck);
    stage="explicit recheck";
    await btn(at("#project-chat-actions"),"重新核验").click();
    await prompt.waitFor();
    const pendingCheck=page.waitForResponse(r=>r.url().endsWith("/execution/check-gdd"));
    await btn(prompt,"确认刷新").click();
    const checked=await pendingCheck;
    assert.equal(checked.status(),200,JSON.stringify(await checked.json()).slice(0,220));
    assert.equal(checked.request().postDataJSON().thread_id,original);
    assert.equal(checked.request().postDataJSON().source_id,await at("#rule-check-source").inputValue());
    const inspect=async (thread,version)=>{
      await panel(thread).locator('[data-head="'+version+'"]').waitFor();
      const section=at('.ls-evidence[data-version="'+version+'"]');
      await btn(section,"查看核验").click();
      const dialog=page.getByRole("dialog",{name:"本版核验"});
      await dialog.waitFor();
      const layers=dialog.locator('[data-stage-details] details[data-layer]');
      await layers.first().waitFor();
      assert.deepEqual(await layers.evaluateAll(rows=>rows.map(n=>n.dataset.layer).sort()),["G1","G2","G3","G4"]);
      await layers.first().locator("summary").click();
      assert.equal(await layers.first().evaluate(n=>n.open),true);
      if(process.env.EDITION_QA_DIR)await page.screenshot({path:process.env.EDITION_QA_DIR+(thread===original?"/checked-edition.png":"/checked-copy.png")});
      await page.keyboard.press("Escape");
      await dialog.waitFor({state:"hidden"});
    };
    stage="inspect explicitly checked revision";
    await inspect(original,invalidated.artifact.version_id);
    stage="inspect explicitly checked revision after refresh";
    await page.reload();
    await summary();
    await inspect(original,invalidated.artifact.version_id);
    stage="inspect restored copy after explicit recheck";
    await open(copied);
    const restoredID=restored.artifact.version_id;
    const restoredView=at('[data-bound-evidence="'+restoredID+'"]');
    await btn(restoredView,"重新核验").click();
    await prompt.waitFor();
    const copyCheck=page.waitForResponse(r=>r.url().endsWith("/execution/check-gdd"));
    await btn(prompt,"确认刷新").click();
    const copyReceipt=await copyCheck;
    assert.equal(copyReceipt.status(),200);
    assert.equal(copyReceipt.request().postDataJSON().thread_id,copied);
    assert.notEqual(copyReceipt.request().postDataJSON().source_id,checked.request().postDataJSON().source_id);
    await inspect(copied,restoredID);
    stage="restore copy inspection after refresh";
    await page.reload();
    await summary();
    await inspect(copied,restoredID);
    stage="return to checked original";
    await open(original);
    await inspect(original,invalidated.artifact.version_id);
    assert.deepEqual(errors,[]);
    assert.deepEqual(failed,[]);
    assert.equal(writes.filter(x=>x==="revise").length,6);
    assert.equal(writes.some(x=>!["revise","select"].includes(x)),false);
    console.log(JSON.stringify({edge:browser.version(),copied,blank,writes,edited,afterInvalidation,locked:true,refresh:true,confirmed_recheck:true,opened_four_layers:true,reopened_after_reload:true,restored_copy_checked:true,original_reopened_after_switch:true}));
  }catch(error){
    console.error(await report(), observed.slice(-6),
      (await at("dialog[open], [role=dialog], .ls-summary").allInnerTexts()).join(" ").slice(0,460));
    throw error;
  }finally{await browser.close();input.close()}
}
input.once("line",line=>run(JSON.parse(line)).catch(error=>{console.error(error);input.close();process.exitCode=1}));
