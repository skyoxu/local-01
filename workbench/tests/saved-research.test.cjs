"use strict";

// AD-8 / ADR-0035. Reviewing a receipt must never open the legacy panel or send a message.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser, turn, tick, waitForChildRequest} = require("./project-chat-fixture.cjs");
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
test("activation alone sends nothing and ordinary main text never answers a checkpoint",async()=>{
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
  assert.equal(page.calls[0].route,"/api/projects/chat/send");
  assert.equal(page.calls[0].body.text,"Puzzle fans");
  assert.equal(page.calls[0].body.checkpoint_id,undefined);
  assert.equal(page.calls[0].body.child_task_id,undefined);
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

async function interrupt(page, code, status) {
  const call = page.calls.shift();
  assert.equal(call.route,"/api/projects/execution/events");
  assert.equal(call.body.cursor,0);
  assert.equal(call.body.task_id,id);
  assert.equal(call.body.operation_id,undefined);
  call.reject(Object.assign(new Error("private transport details"),{code,status}));
  await tick();
  return call.body;
}
const latest = page => page.get("-timeline").children.at(-1);

test("a recovered connection reads the same saved snapshot once without activating",async()=>{
  const page=await start();
  const first=await interrupt(page,"connection_interrupted");
  assert.equal(page.calls.length,1);
  assert.deepEqual(page.calls[0].body,first);
  await page.response({task});
  assert.match(latest(page).children[1].textContent,/Which audience/);
  assert.equal(page.get("-mode-label").hidden,true);
  assert.equal(page.calls.length,0);
});

test("two interruptions offer one local retry preserving the draft and checking the returned scope",async()=>{
  const page=await start();
  const input=page.get("-text");
  input.value="Unsent draft";
  input.trigger("input");
  const first=await interrupt(page,"gateway_unavailable",503);
  assert.deepEqual(await interrupt(page,"connection_interrupted"),first);
  assert.equal(page.calls.length,0);
  assert.match(latest(page).children[1].textContent,/连接中断/);
  assert.doesNotMatch(latest(page).children[1].textContent,/private/);
  const retry=latest(page).children[2];
  assert.equal(retry.textContent,"重新读取");
  retry.trigger("click");
  retry.trigger("click");
  assert.equal(page.calls.length,1);
  assert.deepEqual(page.calls[0].body,first);
  await page.response({task:{...task,project_id:"other"}});
  assert.match(latest(page).children[1].textContent,/归属/);
  assert.equal(latest(page).children.length,2);
  assert.equal(page.calls.length,0);
  assert.equal(input.value,"Unsent draft");
});

test("no replay on access denial, missing task, changed selection or switched project",async()=>{
  for(const [code,status] of [["unknown_task",404],["invitation_required",403],["connection_interrupted",401],["outcome_unknown",502]]) {
    const page=await start();
    await interrupt(page,code,status);
    assert.equal(page.calls.length,0);
    assert.equal(latest(page).children.length,2);
    assert.doesNotMatch(latest(page).children[1].textContent,/private|连接中断/);
  }
  const page=await start();
  page.change({option_state:{research_task:{current:true,task_id:"b".repeat(32)}}});
  await interrupt(page,"connection_interrupted");
  assert.equal(page.calls.length,0);
  assert.match(latest(page).children[1].textContent,/已变化/);
  const other=await start();
  other.select("b","Clock");
  await interrupt(other,"connection_interrupted");
  await other.response();
  assert.equal(other.calls.length,0);
  assert.equal(other.get("-timeline").children.length,0);
});
