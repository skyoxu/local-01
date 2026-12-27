"use strict";

// ADR-0035. A suspended queue is editable local text, not an authorization to dispatch.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser, turn, tick} = require("./project-chat-fixture.cjs");
const task = {...turn("running").task,role:"project-chat",task_id:"task",operation_id:"work",run:{generation:2}};
const feed = (page,changes={},thread_id="thread-a") =>
  page.response({thread_id,turns:[turn("running",{operation_id:"work",task:{...task,...changes}})]});

function write(page,text) {
  page.get("-text").value=text;
  page.get("-text").trigger("input");
}
function push(page,text) {
  write(page,text);
  page.get("-form").trigger("submit");
}
function install(page) {
  const form=page.get("-form");
  form.requestSubmit=()=>{
    const input=page.get("-text");
    if (!input.required || input.value) form.trigger("submit");
  };
  page.chat.update();
}
test("restored queue waits for explicit resume and stays in the original tab scope and thread",async()=>{
  const storage = new Map(), original=browser(storage);
  install(original);
  await feed(original);
  push(original,"Local item");
  assert.equal(original.get("-text").value,"");
  assert.equal(original.calls.length,0);
  const other=browser(storage);
  install(other);
  await feed(other,{status:"completed"},"thread-b");
  assert.equal(other.get("-queue").hidden,true);
  assert.equal(other.calls.length,0);
  const reload=browser(storage);
  install(reload);
  await feed(reload,{status:"completed"});
  await tick();
  assert.equal(reload.calls.length,0);
  assert.equal(reload.get("-queue-pause").textContent,"继续队列");
  reload.get("-queue-pause").trigger("click");
  await tick();
  assert.equal(reload.calls.length,1);
  assert.equal(reload.calls[0].body.thread_id,"thread-a");
  assert.equal(reload.calls[0].body.text,"Local item");
  assert.equal(reload.calls[0].body.previous_operation,"work");
});
test("a changed attempt, uncertain receipt or manual stop cannot flush queued text",async()=>{
  for (const change of [{status:"paused"},{status:"completed",operation_id:"other"},
    {status:"completed",run:{generation:3}},{status:"completed",task_id:"other"}]) {
    const page=browser();
    install(page);
    await feed(page);
    push(page,"Wait");
    await page.poll();
    await feed(page,change);
    await tick();
    assert.equal(page.calls.length,0);
    assert.match(page.get("-queue-status").textContent,/已暂停/);
  }
});
test("an extra Enter while awaiting the first receipt never duplicates the first message",async()=>{
  const page=browser();
  install(page);
  await page.response();
  push(page,"First");
  assert.equal(page.get("-text").value,"");
  page.get("-form").trigger("submit");
  push(page,"Second");
  assert.equal(page.calls.length,1);
  assert.equal(page.get("-queue-list").children.length,1);
  assert.equal(page.get("-queue-list").children[0].children[0].textContent,"1. Second");
  page.calls.shift().reject(new Error("lost receipt"));
  await tick();
  assert.match(page.get("-queue-status").textContent,/已暂停/);
  assert.equal(page.calls.length,0);
});
test("a stale queue control cannot move a draft to a different project",async()=>{
  const page=browser();
  install(page);
  await feed(page);
  push(page,"A only");
  const remove=page.get("-queue-list").children[0].children.at(-1);
  page.select("b","Clock");
  await page.response();
  remove.trigger("click");
  assert.equal(page.get("-queue").hidden,true);
  assert.equal(page.get("-text").value,"");
  assert.equal(page.calls.length,0);
});
test("a definite rejection keeps both a later draft and the unsent queue item",async()=>{
  const page=browser();
  install(page);
  await feed(page);
  push(page,"Reject");
  write(page,"New draft");
  await page.poll();
  await feed(page,{status:"completed"});
  await tick();
  assert.equal(page.calls.length,1);
  page.calls.shift().reject({status:400,code:"restricted_request",message:"Rejected"});
  await tick();
  assert.equal(page.get("-text").value,"New draft");
  assert.equal(page.get("-queue-list").children[0].children[0].textContent,"1. Reject");
  assert.match(page.get("-queue-status").textContent,/已暂停/);
});

test("typing changes stop to send, never stops on a stale press and returns to stop after enqueue",async()=>{
  const page=browser();
  install(page);
  await feed(page);
  const button=page.get("-send");
  assert.equal(button.dataset.action,"stop");
  button.trigger("pointerdown");
  write(page,"Next");
  await button.trigger("click");
  assert.equal(page.calls.length,0);
  assert.equal(button.dataset.action,"send");
  assert.equal(button.disabled,false);
  assert.equal(page.get("-text").value,"Next");
  page.get("-form").trigger("submit");
  assert.equal(page.get("-text").value,"");
  assert.equal(button.dataset.action,"stop");
  assert.equal(page.get("-queue-list").children.length,1);
  write(page,"More");
  button.trigger("pointerdown");
  write(page,"  ");
  await button.trigger("click");
  assert.equal(button.dataset.action,"stop");
  assert.equal(page.calls.length,0);
});

test("a queued design discussion cannot overwrite later typing",async()=>{
  const page=browser();
  install(page);
  await feed(page);
  page.get("-mode-toggle").trigger("click");
  page.get("-mode-design").trigger("click");
  push(page,"Discuss combat options");
  write(page,"Independent draft");
  await page.poll();
  await feed(page,{status:"completed"});
  await tick();
  assert.equal(page.calls[0]?.body.text,"Discuss combat options");
  assert.equal(page.get("-text").value,"Independent draft");
  page.calls.shift().reject({status:400,code:"restricted_request",message:"Rejected"});
  await tick();
  assert.equal(page.get("-text").value,"Independent draft");
  assert.equal(page.get("-queue-list").children.length,1);
});
