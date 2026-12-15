"use strict";

// AD-8 / ADR-0035. Reviewing a receipt must never open the legacy panel or send a message.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser, turn, waitForChildRequest} = require("./project-chat-fixture.cjs");
const id = "a".repeat(32);
const task = {...turn("awaiting_answer").task, role:"design-child", task_id:id, operation_id:"original",
  option_current:true, gds:{workflow_id:"gds-domain-research",checkpoint:{id:"checkpoint",question:"Which audience?"}}};
async function start(status="awaiting_answer") {
  const page = browser();
  page.change({option_state:{research_task:{current:true,task_id:id,status,topic:"Puzzle games"}}});
  page.chat.update();
  await page.response({research:{choice:"enabled",generation:1}});
  const next = page.get("-next-action");
  assert.match(next.textContent,/已保存/);
  next.trigger("click");
  assert.equal(page.calls[0].route,"/api/projects/execution/events");
  assert.equal(page.calls[0].body.task_id,id);
  return page;
}
test("saved research is an assistant reply with a local choice and preserves the chat draft",async()=>{
  const page = await start();
  const input=page.get("-text");
  input.value="Draft";
  input.trigger("input");
  await page.response({task});
  const row=page.get("-timeline").children.at(-1);
  assert.equal(row.dataset.role,"assistant");
  assert.match(row.children[1].textContent,/Puzzle games[\s\S]+Which audience/);
  const choices=row.children[2].children;
  assert.deepEqual(choices.map(b=>b.textContent),["激活公开研究","继续聊天"]);
  await choices[1].trigger("click");
  assert.equal(input.value,"Draft");
  assert.equal(page.get("-mode-label").hidden,true);
  assert.equal(page.calls.length,0);
  assert.deepEqual(page.opened,[]);
  assert.equal(page.get("-timeline").children.at(-1).children.length,2);
});
test("activation alone sends nothing, then an explicit reply resumes the verified checkpoint",async()=>{
  const page=await start();
  await page.response({task});
  await page.get("-timeline").children.at(-1).children[2].children[0].trigger("click");
  assert.equal(page.get("-mode-name").textContent,"公开研究");
  assert.equal(page.calls.length,0);
  assert.deepEqual(page.opened,[]);
  const input=page.get("-text");
  input.value="Puzzle fans";
  input.trigger("input");
  page.get("-form").trigger("submit");
  await waitForChildRequest(page);
  assert.equal(page.calls.length,1);
  assert.equal(page.calls[0].route,"/api/projects/execution/resume");
  assert.equal(page.calls[0].body.checkpoint_id,"checkpoint");
  assert.equal(page.calls[0].body.task_id,id);
});
test("finished research recalls only the verified report and citations without another generation",async()=>{
  const page=await start("completed");
  await page.response({task:{...task,status:"completed",gds:{workflow_id:"gds-domain-research"}}});
  assert.equal(page.calls[0].route,"/api/projects/execution/parent-result");
  await page.response({task_id:id,status:"completed",history:[{tool:"private tool",citations:["https://example.org/source"],
    records:[{conclusion:"A verified finding"}]}]});
  const timeline=page.get("-timeline");
  const all = el => [el.textContent,...el.children.map(all)].join(" ");
  assert.match(all(timeline),/A verified finding.*example.org/);
  assert.doesNotMatch(all(timeline),/private tool/);
  await timeline.children.at(-1).children[0].trigger("click");
  assert.equal(page.get("-mode-name").textContent,"公开研究");
  assert.equal(page.calls.length,0);
  assert.deepEqual(page.opened,[]);
});
test("foreign receipts and stale project responses cannot enter the active conversation",async()=>{
  for (const override of [{task_id:"foreign"},{workspace_id:"foreign"},{project_id:"foreign"},
       {gds:{workflow_id:"wrong"}},{option_current:false}]) {
    const page=await start();
    await page.response({task:{...task,...override}});
    const row=page.get("-timeline").children.at(-1);
    assert.match(row.children[1].textContent,/无法核对/);
    assert.equal(row.children.length,2);
    assert.deepEqual(page.opened,[]);
  }
  const page=await start();
  page.select("b","Clock");
  await page.response({task});
  await page.response();
  assert.equal(page.get("-timeline").children.length,0);
  assert.equal(page.calls.length,0);
});
