"use strict";

// AD-8, ADR-0035. A workflow can advance during registration, before history refreshes.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser, turn, tick} = require("./project-chat-fixture.cjs");

const taskId = "e".repeat(32);
function activity(id, operation_id = "start") {
  return {...turn("awaiting_answer").task, task_id:taskId, operation_id, role:"design-child",
    gds:{workflow_id:"gds-domain-research",checkpoint:{id,step:id,question:"Approve "+id+"?",choices:["C"]}}};
}
function child(task) {
  return turn("completed",{operation_id:"research",kind:"research",activity:task});
}
const draft = {slot:"child",child:"research",checkpoint:"first",text:"C",versions:[]};
const view = {mode:"chat",panel:"child",selected:"research",discussion:false,
  right_open:true,hidden:[],reference:null,drafts:[draft]};

async function load(storage, task, revision, saved) {
  const page = browser(storage,"workspace",null,"owner");
  page.chat.update();
  await page.response({thread_id:"thread-a",turns:[child(task)]});
  await page.response({...page.calls[0].body,revision,issues:[],references:[],view:saved,children:[
    {id:"research",operation_id:"research",kind:"research",title:"Task",checkpoint:task.gds.checkpoint.id}]});
  return page;
}
async function dispatch(page) {
  const done = page.get("-child-form").trigger("submit");
  for (let i=0;i<100 && !page.calls.length;i++) await tick();
  const action = page.calls.shift();
  assert.equal(action?.route,"/api/projects/execution/resume");
  assert.equal(action.body.prompt,"C");
  assert.equal(action.body.checkpoint_id,"first");
  return {done,action};
}
function edit(page, value) {
  const input = page.get("-child-text");
  input.value = value;
  input.trigger("input");
}

test("Registration advances a linked task while a late edit stays with the previous question", async () => {
  for (const scenario of ["received","lost","conflict"]) {
    const storage = new Map();
    let page = await load(storage,activity("first"),4,view);
    const {done,action} = await dispatch(page);
    edit(page,"still editing");
    const next = activity("second",action.body.operation_id);
    if (scenario === "received") {
      action.resolve({...next,status:"queued",view_revision:5});
      await done;
    } else {
      action.reject(new Error("lost"));
      await done;
      page = await load(storage,next,scenario === "lost" ? 5 : 6,
        {...view,drafts:scenario === "lost" ? [] : [{...draft,text:"other tab"}]});
    }
    assert.equal(page.get("-child-text").value,"");
    assert.match(page.get("-previous-draft").textContent,/first.*still editing/);
    if (scenario === "conflict") {
      assert.equal(page.get("-discard-local").hidden,false);
      assert.equal(page.calls.length,0);
      continue;
    }
    const save = page.calls[0];
    assert.equal(save.route,"/api/projects/chat/view");
    assert.equal(save.body.revision,5);
    assert.deepEqual(JSON.parse(JSON.stringify(save.body.view.drafts)),[{...draft,text:"still editing"}]);
    await page.response({...save.body,revision:6});
    const again = await load(storage,next,6,save.body.view);
    assert.equal(again.calls.length,0);
    assert.equal(again.get("-child-text").value,"");
    assert.match(again.get("-previous-draft").textContent,/still editing/);
    await again.get("-child-form").trigger("submit");
    assert.equal(again.calls.length,0);
    edit(again,"new question");
    const changed = again.calls[0];
    assert.deepEqual(Array.from(changed.body.view.drafts,d=>[d.checkpoint,d.text]),
      [["second","new question"],["first","still editing"]]);
    await again.response({...changed.body,revision:7});
    again.get("-right-close").trigger("click");
    assert.equal(again.calls[0].body.view.right_open,false);
    await again.response({...again.calls[0].body,revision:8});
  }
});

test("Equivalent history during a pending save allows exactly one submission, real changes stop it", async () => {
  for (const change of ["same","step","task","owner","edit","selection","attempt"]) {
    const page = await load(new Map(),activity("first"),4,{...view,drafts:[]});
    edit(page,"C");
    const save = page.calls.shift();
    assert.equal(save.route,"/api/projects/chat/view");
    const form = page.get("-child-form");
    const sending = form.trigger("submit");
    await form.trigger("submit");
    const refreshed = activity(change === "step" ? "second" : "first");
    if (change === "task") refreshed.task_id = "f".repeat(32);
    if (change === "owner") refreshed.session_id = "another session";
    if (change === "attempt") refreshed.run = {generation:2};
    await page.poll();
    assert.equal(page.calls[0].route,"/api/projects/chat/history");
    await page.response({thread_id:"thread-a",turns:[child(refreshed)]});
    if (change === "selection") page.get("-children-list").children[0].children[0].trigger("click");
    if (change === "edit") edit(page,"new input");
    save.resolve({...save.body,workspace_id:"workspace",revision:5});
    await tick();
    if (change === "edit") await page.response({...page.calls[0].body,revision:6});
    if (change === "same") {
      for (let i=0;i<100 && !page.calls.length;i++) await tick();
      assert.deepEqual(page.calls.map(c=>c.route),["/api/projects/execution/resume"]);
      const action = page.calls[0];
      assert.equal(action.body.checkpoint_id,"first");
      assert.equal(action.body.view_guard.revision,5);
      await page.response({...activity("first",action.body.operation_id),view_revision:6});
    }
    await sending;
    assert.deepEqual(page.calls.map(c=>c.route),[],change);
    if (change !== "same") {
      assert.match(page.get("-child-note").textContent,/未发送.*核对/,change);
      if (change === "step") assert.match(page.get("-previous-draft").textContent,/first.*C/);
      else assert.equal(page.get("-child-text").value,change === "edit" ? "new input" : "C");
    }
  }
});

test("A discussion can submit once after the same task is re-read during its view save", async () => {
  const page = await load(new Map(),activity("first"),4,{...view,discussion:true,drafts:[]});
  edit(page,"aside");
  const save = page.calls.shift();
  const done = page.get("-child-form").trigger("submit");
  await page.poll();
  await page.response({thread_id:"thread-a",turns:[child(activity("first"))]});
  save.resolve({...save.body,workspace_id:"workspace",revision:5});
  await tick();
  assert.deepEqual(page.calls.map(c=>c.route),["/api/projects/chat/send"]);
  const request = page.calls[0].body;
  assert.equal(request.view_guard.checkpoint,null);
  assert.equal(request.text,"aside");
  assert.equal(request.child_task_id,taskId);
  await page.response({turn:turn("completed",{thread_id:"child:"+taskId,kind:"child_chat",text:"aside"}),view_revision:6});
  await done;
  assert.equal(page.calls.length,0);
});

test("Running-task discussion never becomes an answer when the same checkpoint starts waiting", async () => {
  for (const reopen of [false,true]) {
    const storage = new Map();
    const running = {...activity("first"),status:"running"};
    let page = await load(storage,running,4,{...view,drafts:[]});
    assert.match(page.get("-child-text").placeholder,/提问/);
    edit(page,"aside only");
    const save = page.calls[0];
    assert.equal(save.body.view.drafts[0].checkpoint,null);
    await page.response({...save.body,revision:5});
    if (reopen) {
      page = await load(storage,running,5,save.body.view);
      assert.equal(page.get("-child-text").value,"aside only");
    }
    await page.poll();
    await page.response({thread_id:"thread-a",turns:[child(activity("first"))]});
    assert.match(page.get("-child-text").placeholder,/回复当前步骤/);
    assert.equal(page.get("-child-text").value,"");
    await page.get("-child-form").trigger("submit");
    assert.equal(page.calls.length,0);
    page.get("-discussion").trigger("click");
    assert.equal(page.get("-child-text").value,"aside only");
    assert.equal(page.calls[0].body.view.drafts[0].checkpoint,null);
    await page.response({...page.calls[0].body,revision:6});
  }
});
