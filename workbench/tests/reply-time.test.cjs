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
