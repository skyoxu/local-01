"use strict";

// AD-8 / ADR-0035. Derive each displayed duration from that turn alone.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser,turn} = require("./project-chat-fixture.cjs");

const created_utc="2026-01-02T03:04:05.100000+00:00";
function answer(end, fields={}) {
  return turn("completed",{created_utc,reply:"Result",task:{...turn("completed").task,updated_utc:end},...fields});
}
test("main reply headings show elapsed time while retaining the original completion timestamp",async()=>{
  for (const [end,label] of [
    ["2026-01-02T03:04:05.250000Z","用时不足 1 秒"],
    ["2026-01-02T03:04:17.900000Z","用时 12 秒"],
    ["2026-01-02T03:06:08.100000Z","用时 2 分 3 秒"],
    ["2026-01-02T04:04:05.100000Z","用时 1 小时"],
  ]) {
    const page=browser();
    page.chat.update();
    await page.response({thread_id:"thread-a",turns:[answer(end)]});
    const row=page.get("-timeline").children[1];
    assert.equal(row.children[0].textContent,label);
    assert.equal(row.children[0].dataset.elapsed,"final");
    assert.equal(row.children[2].children.at(-1).dateTime,new Date(end).toISOString());
  }
});
test("old, invalid, retried and unrelated timestamps do not produce a synthetic duration",async()=>{
  const end="2026-01-02T03:04:22Z";
  for (const fields of [{created_utc:undefined},{created_utc:"invalid"},{created_utc:"2026-01-02T03:05:00Z"},
    {original_task:{}},{task:{...answer(end).task,run:{generation:1}}},{task:{...answer(end).task,operation_id:"other"}}]) {
    const page=browser();
    page.chat.update();
    await page.response({thread_id:"thread-a",turns:[answer(end,fields)]});
    const heading=page.get("-timeline").children.find(row=>row.dataset.role==="assistant").children[0];
    assert.equal(heading.hidden,true);
    assert.equal(heading.textContent,"");
  }
});
test("the child clock uses the discussion turn, independent of the parent activity",async()=>{
  const page=browser();
  page.chat.update();
  const discussion=answer("2026-01-02T03:04:13.500Z",{kind:"child_chat",thread_id:"child:workflow",operation_id:"ask"});
  const parent=turn("completed",{kind:"design",operation_id:"start",task:{...turn("completed").task,task_id:"workflow"},
    created_utc:"2025-01-02T03:04:00Z",discussion:[discussion]});
  await page.response({thread_id:"thread-a",turns:[parent]});
  page.get("-children-toggle").trigger("click");
  const row=page.get("-child-timeline").children.at(-1);
  assert.equal(row.children[0].textContent,"用时 8 秒");
  assert.equal(row.children.at(-1).dateTime,"2026-01-02T03:04:13.500Z");
});

// AD-8 / ADR-0035. Animation follows the status, independently of the reply clock.
test("only active task labels animate, never the draft, preview or final text",async()=>{
  for(const status of ["queued","starting","session_ready","running","stopping","paused","cancelled","awaiting_answer","completed"]){
    const page=browser();
    page.chat.update();
    const item=turn(status,status==="completed"?{reply:"Final"}:{preview:"Preview"});
    await page.response({thread_id:"thread-a",turns:[item]});
    const rows=page.get("-timeline").children;
    const working=rows.filter(row=>row.children[1]?.dataset.working);
    const expected=["starting","session_ready","running"].includes(status);
    assert.equal(working.length,Number(expected),status);
    if (expected) assert.equal(working[0].dataset.role,"status");
    assert.ok(rows.some(row=>row.dataset.role==="assistant" && !row.children[1].dataset.working));
  }
});
test("child discussion marks its own running status when the parent is finished",async()=>{
  const page=browser();
  page.chat.update();
  const discussion=turn("running",{kind:"child_chat",thread_id:"child:workflow",operation_id:"ask",preview:"Draft body"});
  const parent=turn("completed",{kind:"design",operation_id:"start",task:{...turn("completed").task,task_id:"workflow"},
    discussion:[discussion]});
  await page.response({thread_id:"thread-a",turns:[parent]});
  page.get("-children-toggle").trigger("click");
  const working=key=>page.get(key).children.filter(row=>row.children[1]?.dataset.working);
  assert.equal(working("-timeline").length,0);
  assert.equal(working("-child-timeline").length,1);
  assert.equal(working("-child-timeline")[0].children[1].textContent,"正在执行");
});
