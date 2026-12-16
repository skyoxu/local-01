// AD-8 / ADR-0035. No dispatch until the explicit answer to the saved question.
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const sample = JSON.parse(require("node:fs").readFileSync(0,"utf8"));

async function run() {
  const browser = await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1450,height:970}});
  page.setDefaultTimeout(6500);
  const at = s => page.locator(s);
  const input = at("#project-chat-text");
  const next = at("#project-chat-next-action");
  const reply = at('#project-chat-timeline [data-role="assistant"][data-saved-research]');
  const button = name => reply.getByRole("button",{name,exact:true});
  const requests = [], errors = [];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if (/\/(send|resume|run|retry|control|gds-adapter|design-flow)$/.test(r.url())) requests.push(r.postDataJSON());
  });
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    const folder=at(".ls-folder button[title=Harbor]");
    if (await folder.getAttribute("aria-expanded")==="true") await folder.click();
    await folder.click();
    await page.waitForFunction(id=>studioNavigation().active===id && !document.getElementById("project-chat-threads").disabled,sample.project);
    await next.filter({hasText:"查看已保存的公开研究"}).waitFor();
    await input.fill("Draft to keep");
    let interrupted=0;
    if (sample.hidden) {
      await page.route("**/api/projects/execution/events",route=>{
        const body=route.request().postDataJSON();
        if (body.task_id===sample.task && body.cursor===0 && !body.operation_id && interrupted<2) {
          interrupted++;
          return route.fulfill({status:503,body:""});
        }
        return route.continue();
      });
    }
    await next.click();
    if (sample.hidden) {
      await button("重新读取").waitFor();
      assert.equal(interrupted,2);
      assert.match(await reply.innerText(),/连接中断/);
      assert.equal(await input.inputValue(),"Draft to keep");
      assert.equal(requests.length,0);
      await button("重新读取").click();
    }
    await button("继续聊天").waitFor();
    assert.match(await reply.innerText(),/Harbor puzzle games/);
    assert.match(await reply.innerText(),/Confirm public scope/);
    assert.equal(await at("#project-view").evaluate(e=>e.open),false);
    assert.equal(await at("#project-chat-mode-label").isVisible(),false);
    await button("继续聊天").click();
    assert.equal(await input.inputValue(),"Draft to keep");
    await next.click();
    await button("激活公开研究").click();
    await at("#project-chat-mode-name").filter({hasText:"公开研究"}).waitFor();
    if (sample.hidden) {
      assert.match(await at("#project-chat-timeline").innerText(),/New conversation/);
      assert.doesNotMatch(await reply.innerText(),/无法在此会话核对任务归属/);
    }
    await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
    assert.equal(await reply.count(),1);
    assert.equal(await at("#project-view").evaluate(e=>e.open),false);
    assert.equal(await input.inputValue(),"");
    assert.equal(requests.length,0);
    await at("#project-chat-checkpoint textarea").fill("Focus on short harbor puzzles");
    await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
    const done=page.waitForResponse(r=>r.url().endsWith("/execution/resume"));
    await at("#project-chat-checkpoint").getByRole("button",{name:"提交答复"}).click();
    const receipt=await done;
    assert.ok(receipt.ok(),String(receipt.status())+" "+(await receipt.text()).slice(0,250));
    assert.equal(requests.length,1);
    assert.equal(requests[0].task_id,sample.task);
    assert.equal(requests[0].checkpoint_id,sample.checkpoint);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({assistant_reply:true,other_actions_closed:true,chat_draft_preserved:true,
      interrupted_snapshot_reads:interrupted,dispatches_before_send:0,explicit_resumes:1,original_checkpoint:true}));
  } catch(error) {
    console.error("diagnostics",errors,requests.length,await next.textContent({timeout:300}).catch(()=>""),
      (await at("#project-chat").innerText({timeout:500}).catch(()=>"")).slice(0,850));
    throw error;
  } finally {await browser.close();}
}
run().catch(e=>{console.error(e.message);process.exitCode=1;});
