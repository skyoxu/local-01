"use strict";

// AD-8/9. Generic resume always delegates to creation. Research remains an explicit tool.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser,turn} = require("./project-chat-fixture.cjs");

function activity(kind, operation_id, workflow_id, sequence) {
  return turn("completed",{kind, operation_id, sequence, activity:{...turn("awaiting_answer").task,
    task_id:operation_id, operation_id, gds:{workflow_id, checkpoint:{id:operation_id, choices:[], question:operation_id+"?"}}}});
}
function choose(page, mode) {
  page.get("-mode-toggle").trigger("click");
  page.get("-mode-"+mode).trigger("click");
}
function resume(page, text) {
  page.get("-text").value=text;
  page.get("-text").trigger("input");
  page.get("-form").trigger("submit");
  assert.equal(page.get("-mode-name").textContent,"开始GDD创作");
  assert.equal(page.get("-text").value,"");
  assert.equal(page.calls.length,0);
}
const brief = () => activity("design","players","gds-create-game-brief",1);
const research = () => activity("research","research","gds-domain-research",2);
const fields = {thread_id:"thread-a",research:{choice:"enabled",generation:1}};

test("A newer research question cannot steal the brief checkpoint", async()=>{
  const page=browser();
  page.chat.update();
  await page.response({...fields,turns:[brief(),research()]});
  assert.equal(page.get("-next-action").textContent,"继续设计任务");
  choose(page,"research");
  page.get("-mode-exit").trigger("click");
  resume(page,"继续上一份工作");
  // ADR-0035. Step replies stay on the card. Resuming must leave the main composer available.
  assert.match(page.get("-text").placeholder,/给主会话发消息.*步骤答复/);
  assert.match(page.get("-guide-text").textContent,/在步骤卡里答复/);
  assert.equal(page.get("-next-action").textContent,"继续设计任务");
  assert.ok(!page.get("-text").disabled && !page.get("-text").readOnly);
  assert.doesNotMatch(page.get("-guide-text").textContent,/公开研究/);
  choose(page,"research");
  assert.equal(page.get("-mode-name").textContent,"公开研究");
  assert.equal(page.calls.length,0);
});

test("Existing project briefs take precedence over attached or saved research in another conversation",async()=>{
  for(const turns of [[],[research()]]) {
    const page=browser();
    page.change({option_state:{research_task:{task_id:"research",current:true,status:"awaiting_answer"}}});
    page.chat.update();
    await page.response({...fields,turns,guide_inputs:{briefs:[{version_id:"a",filename:"brief.md"}],drafts:[]}});
    assert.equal(page.get("-next-action").textContent,"继续设计");
    assert.doesNotMatch(page.get("-guide-text").textContent,/公开研究/);
    resume(page,"继续上次工作");
    assert.equal(page.get("-next-action").textContent,"继续设计");
    assert.equal(page.get("-research-skip").hidden,true);
    assert.equal(page.element("guide-brief-row").hidden,true);
  }
});

test("A typed generic resume never restores the last research tool or dispatches a search",async()=>{
  const page=browser();
  page.chat.update();
  await page.response({...fields,turns:[research()]});
  choose(page,"research");
  page.get("-mode-exit").trigger("click");
  resume(page,"恢复上次工作");
  assert.doesNotMatch(page.get("-next-action").textContent,/继续公开研究/);
});

test("A saved brief suppresses the initial research offer even without a child in this thread",async()=>{
  const page=browser();
  page.chat.update();
  await page.response({...fields,guide_inputs:{briefs:[{version_id:"a",filename:"brief.md"}],drafts:[]}});
  choose(page,"design");
  assert.doesNotMatch(page.get("-guide-text").textContent,/公开研究/);
  assert.equal(page.get("-next-action").textContent,"继续设计");
  assert.equal(page.calls.length,0);
});
