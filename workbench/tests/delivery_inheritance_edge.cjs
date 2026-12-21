// ADR-0052. Exercise the paired application, including the review and explicit export dialogs.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(sample){
  const context=await chromium.launchPersistentContext(sample.profile,{channel:"msedge",headless:true,
    chromiumSandbox:true,acceptDownloads:true,viewport:{width:1560,height:970}});
  const page=await context.newPage(),errors=[],writes=[];
  page.setDefaultTimeout(12500);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(/\/delivery\/(confirm|export|preflight)$/.test(r.url()))writes.push(r.url().split("/").pop());
  });
  const at=s=>page.locator(s);
  const click=name=>page.getByRole("button",{name,exact:true}).click();
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await at("#flow-summary [data-action=review]:not([data-reason])").click();
    await at("[data-root-choice]").first().waitFor();
    const versions=at("dialog.ls-versions[open]");
    await versions.locator(".ls-version-list[aria-busy=false]").waitFor();
    assert.equal(await versions.locator("[data-root-choice]").count(),3);
    const own=versions.locator('[data-own="true"]');
    assert.equal(await own.count(),1);
    assert.equal(await versions.locator('[data-root-choice]').first().getAttribute('data-root-choice'),sample.root);
    assert.match(await own.innerText(),/项目主对话[\s\S]*当前会话/);
    assert.ok(await own.evaluate(el=>getComputedStyle(el).borderTopColor==='rgb(8, 134, 89)'));
    assert.match(await versions.innerText(),/历史工作稿/);
    assert.doesNotMatch(await versions.innerText(),/[0-9a-f]{12}/);
    const first=versions.locator(".ls-version-row").first();
    await first.locator("summary").click();
    assert.match(await first.innerText(),/版本编号/);
    await first.locator("summary").click();
    if(process.env.LOCAL01_PICKER_PREVIEW)await versions.screenshot({path:"logs/local01/workflow-build/checks/picker-desktop.png"});
    await page.setViewportSize({width:390,height:784});
    assert.ok(await versions.evaluate(el=>el.scrollWidth<=el.clientWidth+1&&el.scrollHeight<=el.clientHeight+1));
    if(process.env.LOCAL01_PICKER_PREVIEW)await versions.screenshot({path:"logs/local01/workflow-build/checks/picker-mobile.png"});
    await page.setViewportSize({width:1560,height:970});
    assert.ok(await at('[data-root-choice="'+sample.foreign+'"]').isDisabled());
    await click("取消");
    await page.waitForLoadState("networkidle");
    await at("#flow-summary [data-action=review]:not([data-reason])").click();
    await at('[data-root-choice="'+sample.root+'"]:enabled').waitFor();
    const selection=page.waitForResponse(r=>r.url().endsWith("/delivery/select"));
    await at('[data-root-choice="'+sample.root+'"]').click();
    const tree=await (await selection).json();
    assert.equal(tree.root_id,sample.root);
    assert.equal(tree.eligible,true,JSON.stringify(tree.gaps));
    assert.ok(!tree.files.some(i=>[sample.foreign,sample.origin].includes(i.version_id)));
    for(const kind of ["ux","narrative","supporting"]){
      assert.equal(tree.pins[kind].inheritance.origin,sample.origin);
      assert.equal(tree.pins[kind].inheritance.target,sample.root);
    }
    await at('[data-review="ready"]').waitFor();
    const modal=page.getByRole("dialog",{name:"交付预审",exact:true});
    await modal.locator("[data-inherited-materials]").waitFor();
    assert.equal(await modal.locator("[data-inherited-group]").count(),3);
    await modal.getByRole("tab",{name:/关联材料/}).click();
    for(const kind of ["ux","narrative","supporting"])
      assert.match(await modal.locator('[data-kind="'+kind+'"] [aria-pressed=true]').innerText(),/早期修订/);
    await click("关闭交付预审");
    await page.reload();
    await at("#flow-summary [data-action=review]:not([data-reason])").click();
    await modal.locator("[data-inherited-materials]").waitFor();
    assert.deepEqual(writes,[]);
    await at("#delivery-preflight").getByRole("checkbox").check();
    await click("启动交付预审");
    await at(sample.conflict?'[data-review="conflict"]':'[data-review="passed"]').waitFor();
    if(sample.conflict){
      const finding=await at('[data-finding="conflict"]').innerText();
      assert.match(finding,/keeper/);
      assert.match(finding,/without hearing/);
      assert.equal(await modal.locator(".ls-sign-next").count(),0);
      await click("关闭交付预审");
      assert.ok(await at("#flow-summary [data-action=sign]").getAttribute("data-reason"));
      assert.deepEqual(writes,["preflight"]);
    }else{
      await click("前往创作者签认");
      const owner=at("dialog[open] #delivery-owner");
      await owner.locator("[data-inherited-materials]").waitFor();
      await owner.getByRole("checkbox").check();
      await click("确认所见版本并签认 H1");
      const download=page.waitForEvent("download");
      await click("导出此快照并下载");
      await (await download).saveAs(sample.destination);
      await at("#delivery-export").getByText(/请在下载列表核对保存结果/).waitFor();
      assert.deepEqual(writes,["preflight","confirm","export"]);
    }
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),conflict:sample.conflict,writes,
      reload:true,foreignExcluded:true,inheritedGroups:3}));
  }catch(e){
    console.error(e,errors,(await at("dialog[open]").first().innerText({timeout:500}).catch(()=>"")).slice(0,620));
    process.exitCode=1;
  }finally{await context.close();input.close()}
}
input.once("line",line=>run(JSON.parse(line)).catch(e=>{console.error(e);process.exitCode=1;input.close()}));
