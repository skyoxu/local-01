"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const {browser, turn} = require("./project-chat-fixture.cjs");

async function open(child, panel, skills=[]) {
  const page = browser(new Map(), "workspace", null, true);
  page.chat.update();
  await page.response({thread_id:"thread-a", skills});
  await page.response({...page.calls[0].body, children:[child], revision:1, issues:[], references:[],
    view:{mode:"chat", panel, selected:child.id, discussion:false, right_open:true, hidden:[], reference:null, drafts:[]}});
  return page;
}

test("Opening the summary before a detached tab still restores the selected older instance", async () => {
  const old = {id:"older", operation_id:"older", kind:"design", sequence:1, title:"Original"};
  const page = await open(old, "summary", [{kind:"design", operation_id:"new", sequence:8, title:"New"}]);
  assert.equal(page.calls[0].body.operation_id, "older");
  await page.response({turn:turn("completed", {...old, text:"Original"})});
  assert.equal(page.get("-children").hidden, true);
  page.get("-children-toggle").trigger("click");
  assert.match(page.get("-child-title").textContent, /Original/);
  assert.equal(page.calls[0].body.view.selected, "older");
});

test("Standalone checkpoints show the verified answer after reopening", async () => {
  const id = "e".repeat(32);
  const workflow_id = "gds-gdd";
  const page = await open({id, task_id:id, workflow_id, external:true}, "child");
  assert.equal(page.calls[0].body.task_id, id);
  const task = {...turn("awaiting_answer").task, task_id:id, operation_id:"answer", role:"design-child",
    gds:{workflow_id, checkpoint:{id:"current", step:"pillars", question:"Which pillars?", choices:[]}},
    replies:[{operation_id:"answer", text:"Facilitative"}]};
  await page.response({task, discussion:[]});
  const rows = page.get("-child-timeline").children;
  assert.equal(rows[0].children[1].textContent, "Facilitative");
  assert.equal(rows[1].dataset.taskId, id);
  assert.equal(page.calls.length, 0);
});

test("Missing child drafts remain copyable in the main pane and cannot be redirected", async () => {
  const page = browser(new Map(), "workspace", null, true);
  page.chat.update();
  await page.response({thread_id:"thread-a"});
  const draft = {slot:"child", child:"lost", checkpoint:null, text:"Original draft", versions:["v".repeat(64)]};
  await page.response({...page.calls[0].body, children:[], revision:2, issues:["missing_child"], references:[],
    view:{mode:"chat", panel:"child", selected:"lost", discussion:false, right_open:true,
      hidden:["gone"], reference:"lost", drafts:[draft]}});
  const warning = page.get("-resume-warning");
  assert.equal(warning.hidden, false);
  assert.match(warning.textContent,/Original draft/);
  assert.ok(warning.textContent.includes(draft.versions[0]));
  assert.equal(page.get("-children").hidden,true);
  assert.equal(page.get("-reference").hidden,true);
  page.get("-text").value = "New draft";
  page.get("-text").trigger("input");
  const snapshot = page.calls[0].body.view;
  assert.equal(snapshot.selected,null);
  assert.equal(snapshot.reference,null);
  assert.equal(snapshot.hidden.length,0);
  assert.equal(snapshot.drafts[0].text,"New draft");
  assert.deepEqual(JSON.parse(JSON.stringify(snapshot.drafts[1])), draft);
});

function question() {
  return {...turn("awaiting_answer").task, task_id:"e".repeat(32), operation_id:"answer", role:"design-child",
    gds:{workflow_id:"gds-gdd", checkpoint:{id:"point", step:"pillars", question:"Which pillars?", choices:[]}}};
}

test("Child discussions and answers wait for draft persistence and stop at conflict", async () => {
  for (const discussion of [false, true]) {
    const page = browser(new Map(), "workspace", null, true);
    const activity = question();
    const child = turn("completed", {kind:"design", activity});
    page.chat.update();
    await page.response({thread_id:"thread-a", turns:[child]});
    await page.response({...page.calls[0].body, children:[{id:child.operation_id,operation_id:child.operation_id,title:"Task",kind:"design",checkpoint:"point"}],
      revision:2, issues:[], references:[], view:{mode:"chat", panel:"child", selected:child.operation_id,
        discussion, right_open:true, hidden:[], reference:null, drafts:[]}});
    const input = page.get("-child-text");
    input.value = "not sent";
    input.trigger("input");
    const result = page.get("-child-form").trigger("submit");
    assert.equal(page.calls.length, 1);
    const save = page.calls.shift();
    assert.equal(save.route, "/api/projects/chat/view");
    save.reject({code:"operation_conflict"});
    await result;
    assert.equal(input.value, "not sent");
    assert.match(page.get("-child-note").textContent, /刷新/);
    assert.equal(page.calls.length, 0);
  }
});

test("Continue locates off-page tasks, reuses detached turns and rejects foreign owners", async () => {
  const page = browser(new Map(), "workspace", null, true);
  page.chat.update();
  await page.response({thread_id:"thread-a"});
  await page.response({...page.calls[0].body, children:[], revision:0, issues:[], references:[], view:null});
  const activity = question();
  page.chat.focusCheckpoint(activity);
  assert.equal(page.calls[0].body.locate_task, activity.task_id);
  page.calls.shift().reject({code:"session_mismatch"});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(page.calls.length, 0);
  assert.match(page.get("-note").textContent,/原会话/);
  page.chat.focusCheckpoint(activity);
  const owner = {id:"original",operation_id:"original",title:"Task",kind:"design",task_id:activity.task_id,sequence:1};
  await page.response({...page.calls[0].body,owner});
  assert.equal(page.calls[0].body.operation_id, "original");
  await page.response({turn:turn("completed",{...owner, activity})});
  assert.equal(page.calls[0].body.view.selected,"original");
  page.chat.focusCheckpoint(activity);
  assert.equal(page.calls.length,1);
});

test("An unchanged restored discussion or answer sends its original view guard and retains newer edits", async () => {
  for (const discussion of [true,false]) {
    for (const outcome of ["conflict","sent","reopen","reopenAfterEdit","anotherTab"]) {
      const storage = new Map();
      const page = browser(storage,"workspace",null,"owner");
      const activity = question();
      const child = turn("completed",{kind:"design",activity,task:{...turn("completed").task,task_id:"parent"}});
      const id = child.operation_id;
      const checkpoint = discussion ? null : "point";
      const draft = {slot:"child",child:id,checkpoint,text:"message",versions:[]};
      async function load(target, revision, drafts) {
        target.chat.update();
        await target.response({thread_id:"thread-a",turns:[child]});
        await target.response({...target.calls[0].body,children:[{id,operation_id:id,title:"Task",kind:"design",
          checkpoint:"point"}],revision,issues:[],references:[],view:{mode:"chat",panel:"child",selected:id,
          discussion,right_open:true,hidden:[],reference:null,drafts}});
      }
      await load(page,4,[draft]);
      const input = page.get("-child-text");
      assert.equal(input.value,"message");
      const done = page.get("-child-form").trigger("submit");
      for (let i=0;i<50 && !page.calls.length;i++) await new Promise(resolve=>setImmediate(resolve));
      const action = page.calls.shift();
      assert.equal(action.route,discussion ? "/api/projects/chat/send" : "/api/projects/execution/resume");
      assert.deepEqual(JSON.parse(JSON.stringify(action.body.view_guard)),{
        child:id,thread_id:"thread-a",revision:4,checkpoint});
      if (outcome === "conflict") {
        action.reject({status:409,code:"operation_conflict",message:"stale"});
        await done;
        assert.equal(page.get("-discard-local").hidden,false);
        assert.equal(input.value,"message");
        continue;
      }
      const operation_id = action.body.operation_id;
      const item = turn("completed",{thread_id:"child:parent",kind:"child_chat",operation_id,text:"message"});
      if (outcome !== "sent") {
        if (outcome === "reopenAfterEdit") {
          input.value = "after dispatch";
          input.trigger("input");
        }
        if (discussion) child.discussion = [item];
        else activity.replies = [{operation_id,text:"message"}];
        action.reject(new Error("lost"));
        await done;
        const fresh = browser(storage,"workspace",null,"owner");
        if (outcome === "anotherTab") {
          await load(fresh,6,[draft]);
          assert.equal(fresh.get("-child-text").value,"message");
          assert.equal(fresh.calls.length,0);
        } else {
          await load(fresh,5,[]);
          if (outcome === "reopenAfterEdit") {
            assert.equal(fresh.get("-child-text").value,"after dispatch");
            assert.equal(fresh.calls.length,1);
            const save = fresh.calls[0];
            assert.equal(save.route,"/api/projects/chat/view");
            assert.equal(save.body.revision,5);
            assert.equal(save.body.view.drafts[0].text,"after dispatch");
            await fresh.response({...save.body,revision:6});
            const again = browser(storage,"workspace",null,"owner");
            await load(again,6,save.body.view.drafts);
            assert.equal(again.get("-child-text").value,"after dispatch");
            assert.equal(again.calls.length,0);
          } else {
            assert.equal(fresh.get("-child-text").value,"");
            assert.equal(fresh.calls.length,0);
          }
        }
        continue;
      }
      input.value = "new edit";
      input.trigger("input");
      assert.equal(page.calls.length,0);
      action.resolve({workspace_id:"workspace",project_id:"a",task_id:activity.task_id,operation_id,
        view_revision:5,turn:item});
      await done;
      assert.equal(input.value,"new edit");
      assert.equal(page.calls[0].body.revision,5);
      assert.equal(page.calls[0].body.view.drafts[0].text,"new edit");
    }
  }
});

test("Completed tasks restore the pinned discussion and expose the prior step even at the last point", async () => {
  for (const reverse of [false,true]) {
    const page = browser(new Map(),"workspace",null,"owner");
    const activity = {...question(),status:"completed"};
    const child = turn("completed",{kind:"design",activity});
    const id = child.operation_id;
    page.chat.update();
    await page.response({thread_id:"thread-a",turns:[child]});
    const drafts = [
      {slot:"child",child:id,checkpoint:"point",text:"former answer",versions:["answer-pin"]},
      {slot:"child",child:id,checkpoint:null,text:"discussion",versions:["fixed-pin"]},
    ];
    await page.response({...page.calls[0].body,children:[{id,operation_id:id,kind:"design",status:"completed",
      title:"Done",checkpoint:"point"}],revision:6,issues:[],references:[{version_id:"fixed-pin",filename:"Brief"}],
      view:{mode:"chat",panel:"child",selected:id,discussion:false,right_open:true,
        hidden:[],reference:null,drafts:reverse ? drafts.reverse() : drafts}});
    assert.equal(page.get("-child-text").value,"discussion");
    assert.match(page.get("-child-pins").children[0].textContent,/Brief.*fixed-pin/);
    assert.equal(page.get("-previous-draft").hidden,false);
    assert.match(page.get("-previous-draft").textContent,/former answer.*answer-pin/);
    assert.deepEqual(page.calls.map(call => call.route), ["/api/projects/execution/parent-result"]);
    assert.equal(page.calls[0].body.task_id,activity.task_id);
  }
});

// AD-8, ADR-0035. Reading a TXT must never change the destination of an answer.
test("A discussion-only TXT remains in its own composer during and after file reading", async () => {
  for (const during of [true,false]) {
    const page = browser();
    const activity = question();
    const child = turn("completed",{kind:"design",activity});
    page.chat.update();
    await page.response({thread_id:"thread-a",turns:[child]});
    page.get("-children-toggle").trigger("click");
    const field = page.get("-child-text");
    field.value = "my answer";
    field.trigger("input");
    const toggle = page.get("-discussion");
    toggle.trigger("click");
    const picker = page.get("-child-attachment-file");
    let finish;
    picker.files = [{name:"topic.txt",size:4,arrayBuffer:() => new Promise(resolve => {finish=resolve;})}];
    const reading = picker.trigger("change");
    if (during) toggle.trigger("click");
    finish(Buffer.from("test"));
    await reading;
    if (!during) toggle.trigger("click");
    assert.equal(field.value,"my answer");
    assert.equal(page.get("-child-attachment").hidden,true);
    assert.equal(page.get("-child-send").disabled,false);
    assert.equal(field.placeholder,"回复当前步骤");
    toggle.trigger("click");
    assert.equal(field.value,"");
    assert.match(page.get("-child-attachment-name").textContent,/topic.txt/);
    const sending = page.get("-child-form").trigger("submit");
    assert.equal(page.calls[0].body.text,"");
    assert.equal(page.calls[0].body.attachment.filename,"topic.txt");
    await page.response({turn:turn("completed",{thread_id:"child:"+activity.task_id,kind:"child_chat",
      text:"",attachment:{filename:"topic.txt"}})});
    await sending;
    toggle.trigger("click");
    const reply = page.get("-child-form").trigger("submit");
    for (let i=0;i<50 && !page.calls.length;i++) await new Promise(resolve=>setImmediate(resolve));
    assert.equal(page.calls[0].route,"/api/projects/execution/resume");
    assert.equal(page.calls[0].body.prompt,"my answer");
    assert.equal(page.calls[0].body.attachment,undefined);
    await page.response({task_id:activity.task_id,operation_id:"stable-operation"});
    await reply;
  }
});

test("Pending child sends keep independent edits and explicit exit through repeated reloads", async () => {
  for (const discussion of [false,true]) for (const conflict of [false,true]) {
    const storage = new Map();
    const activity = question();
    const child = turn("completed",{operation_id:"original",kind:"design",activity,
      task:{...turn("completed").task,task_id:"parent"}});
    const other = turn("completed",{operation_id:"other",sequence:2,kind:"design",
      activity:{...question(),task_id:"f".repeat(32)}});
    const children = [child,other].map(t=>({id:t.operation_id,operation_id:t.operation_id,title:t.operation_id,
      kind:"design",checkpoint:"point",sequence:t.sequence}));
    const draft = {slot:"child",child:"original",checkpoint:discussion ? null : "point",text:"send",versions:[]};
    const base = {mode:"design",panel:"child",selected:"original",discussion,right_open:true,hidden:[],reference:null};
    async function reopen(revision,drafts,choices=base) {
      const target = browser(storage,"workspace",null,"owner");
      target.chat.update();
      await target.response({thread_id:"thread-a",turns:[child,other]});
      await target.response({...target.calls[0].body,children:children.filter(c=>c.id === choices.selected),
        revision,issues:[],references:[],view:{...choices,drafts}});
      return target;
    }
    const page = await reopen(4,[draft]);
    const done = page.get("-child-form").trigger("submit");
    for (let i=0;i<50 && !page.calls.length;i++) await new Promise(resolve=>setImmediate(resolve));
    const action = page.calls.shift();
    const operation_id = action.body.operation_id;
    page.get("-mode-exit").trigger("click");
    page.get("-text").value="main edit";
    page.get("-text").trigger("input");
    page.get("-children-list").children[0].trigger("click");
    page.get("-child-text").value="other edit";
    page.get("-child-text").trigger("input");
    assert.equal(page.calls.length,0);
    action.reject(new Error("lost"));
    await done;
    const waiting = await reopen(4,[draft]);
    assert.equal(waiting.calls.length,0);
    assert.equal(waiting.get("-text").value,"main edit");
    assert.equal(waiting.get("-child-text").value,"other edit");
    if (discussion) child.discussion=[turn("completed",{operation_id,text:"send",kind:"child_chat"})];
    else activity.replies=[{operation_id,text:"send"}];
    const reloaded = await reopen(conflict ? 6 : 5,conflict ? [{...draft,text:"remote edit"}] : []);
    assert.equal(reloaded.get("-mode-label").hidden,true);
    assert.equal(reloaded.get("-text").value,"main edit");
    assert.equal(reloaded.get("-child-text").value,"other edit");
    if (conflict) {
      assert.equal(reloaded.get("-discard-local").hidden,false);
      assert.equal(reloaded.calls.length,0);
    } else {
      assert.equal(reloaded.calls.length,1);
      const save = reloaded.calls[0];
      assert.equal(save.route,"/api/projects/chat/view");
      assert.equal(save.body.revision,5);
      assert.deepEqual(Array.from(save.body.view.drafts,d=>d.text),["main edit","other edit"]);
      await reloaded.response({...save.body,revision:6});
      const last = await reopen(6,save.body.view.drafts,save.body.view);
      assert.equal(last.calls.length,0);
      assert.equal(last.get("-child-text").value,"other edit");
    }
  }
});

test("Earlier answers are loaded only for the displayed task and project without any send", async () => {
  for (const wrong of ["task_id","project_id","workspace_id","answers_before",null]) {
    const id = "e".repeat(32);
    const workflow_id = "gds-gdd";
    const page = await open({id,task_id:id,workflow_id,external:true},"child");
    const replies = Array.from({length:12},(_,i)=>({operation_id:"op-"+(i+2),text:"answer "+(i+2)}));
    const task = {...question(),task_id:id,replies,replies_before:"op-2"};
    await page.response({task,discussion:[]});
    const log = page.get("-child-timeline");
    const button = log.children[0];
    assert.equal(button.textContent,"查看更早的回答");
    const loading = button.trigger("click");
    assert.equal(page.calls[0].route,"/api/projects/execution/events");
    assert.equal(page.calls[0].body.answers_before,"op-2");
    await page.response({task_id:id,answers_before:"op-2",replies_before:null,
      replies:[{operation_id:"op-1",text:"answer 1"}],...(wrong && {[wrong]:"wrong"})});
    await loading;
    if (wrong) {
      assert.equal(log.children[0],button);
      assert.match(button.textContent,/重试/);
    } else {
      assert.deepEqual(Array.from(log.children.slice(0,-1),row=>row.children[1].textContent),
        Array.from({length:13},(_,i)=>"answer "+(i+1)));
      assert.equal(log.children.at(-1).dataset.taskId,id);
    }
    assert.equal(page.calls.length,0);
  }
});
