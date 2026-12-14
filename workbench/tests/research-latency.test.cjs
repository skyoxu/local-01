// ADR-0035. A latency spike on invited access must not consume an explicit send.
"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const {browser, turn, tick} = require("./project-chat-fixture.cjs");

async function ready() {
  const page = browser();
  page.chat.update();
  await page.response({thread_id:"thread-a", research:{choice:"enabled", generation:1},
    turns:[turn("completed",{kind:"chat",reply:"Ready.",operation_id:"prior"})]});
  page.get("-mode-toggle").trigger("click");
  page.get("-mode-research").trigger("click");
  page.get("-text").value = "Study deck building";
  page.get("-text").trigger("input");
  return page;
}
function result(request) {
  const task = {...turn("queued").task, task_id:"a".repeat(32), operation_id:request.operation_id,
    role:"design-child", directory:"isolated",gds:{workflow_id:"gds-domain-research",
      checkpoint:{id:"first",step:"scope",choices:[],question:""}}};
  return turn("queued",{kind:"research",text:request.text,sequence:2,activity:task,operation_id:request.operation_id});
}

for (const lost of [true,false]) test("research send wins over a slow history read, failed="+lost,async()=>{
  const page = await ready();
  await page.poll();
  const stale = page.calls.shift();
  assert.equal(stale.route,"/api/projects/chat/history");
  assert.equal(page.get("-send").disabled,false);
  page.get("-form").trigger("submit");
  await tick();
  assert.equal(page.calls.length,1);
  const send = page.calls[0];
  assert.equal(send.route,"/api/projects/chat/send");
  assert.equal(send.body.kind,"research");
  assert.equal(send.body.previous_operation,"prior");
  await page.response({turn:result(send.body)});
  assert.equal(page.get("-children").hidden,false);
  if (lost) stale.reject(new TypeError("Failed to fetch"));
  else stale.resolve({workspace_id:"workspace",project_id:"a",thread_id:"thread-a",
    main_thread_id:"thread-a",turns:[],threads:[]});
  await tick();
  assert.equal(page.get("-children").hidden,false);
  assert.doesNotMatch(page.get("-note").textContent,/Failed to fetch/);
  assert.equal(page.calls.length,0);
});

test("an interrupted research send only reads the original receipt and opens that child",async()=>{
  const page = await ready();
  page.get("-form").trigger("submit");
  await tick();
  const send = page.calls.shift();
  send.reject(new TypeError("Failed to fetch"));
  await tick();
  assert.match(page.get("-note").textContent,/公开研究.*核对/);
  await page.poll();
  const receipt = page.calls[0];
  assert.equal(receipt.route,"/api/projects/chat/history");
  assert.equal(receipt.body.operation_id,send.body.operation_id);
  const study = result(send.body);
  await page.response({turn:study});
  await page.response({thread_id:"thread-a",turns:[study]});
  assert.equal(page.get("-children").hidden,false);
  assert.equal(page.get("-check").hidden,true);
  assert.equal(page.calls.length,0);
});
