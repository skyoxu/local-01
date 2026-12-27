"use strict";

// AD-8, ADR-0035. Exercise delayed saves and reads without a native executor.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const vm = require("node:vm");
const fs = require("node:fs");
const context = vm.createContext({sessionStorage:new Map()});
vm.runInContext(fs.readFileSync(__dirname + "/../web/gds.js", "utf8"), context);
vm.runInContext(fs.readFileSync(__dirname + "/../web/execution-controls.js", "utf8"), context);
context.sessionStorage.getItem = key => context.sessionStorage.get(key) ?? null;
context.sessionStorage.setItem = (key, data) => context.sessionStorage.set(key, data);
context.sessionStorage.removeItem = key => context.sessionStorage.delete(key);
vm.runInContext(fs.readFileSync(__dirname + "/../web/conversation-dispatch.js", "utf8"), context);
vm.runInContext(fs.readFileSync(__dirname + "/../web/conversation-state.js", "utf8"), context);

vm.runInContext(fs.readFileSync(__dirname + "/../web/project-chat-resume.js", "utf8"), context);
context.projectChildId = turn => turn.operation_id;

function setup() {
  const input = {value:""};
  const calls = [];
  const notes = [];
  const api = (route, body) => new Promise((resolve, reject) => {
    assert.equal(route, "/api/projects/chat/view");
    calls.push({body, reject, finish:(args={}) => resolve({
      workspace_id:"home", revision:0, children:[], issues:[], references:[], view:null, ...body, ...args,
    })});
  });
  api.operation = {role:"operator"};
  const views = context.conversationViews(api, () => "root", input, s => !s.gone, text => notes.push(text));
  const state = {workspace:"home", project:{id:"project", name:"Harbor"}, threadId:"a",
    loaded:true, mode:"chat", drafts:new Map(), pins:new Map(), hiddenChildren:new Set(),
    earlierDrafts:[], skills:[], childReplies:new Map()};
  return {input, calls, notes, views, state, api};
}
function saved(overrides={}) {
  return {mode:"design", discussion:false, right_open:false, panel:"summary", selected:null,
    hidden:[], reference:null, drafts:[], ...overrides};
}

test("A delayed read cannot fill the active composer or select a discarded thread", async () => {
  const {views,state,calls,input} = setup();
  const loaded = views.load(state);
  state.gone = true;
  input.value = "in B";
  calls.shift().finish({view:saved()});
  await loaded;
  assert.equal(input.value, "in B");
  assert.equal(state.record, undefined);
});

test("A saved empty mode survives and history rendering alone never writes", async () => {
  const {views,state,calls} = setup();
  state.threadId = "";
  const loaded = views.load(state);
  assert.equal(calls[0].body.thread_id, "");
  calls.shift().finish({view:saved(),revision:8});
  await loaded;
  assert.equal(state.mode,"design");
  assert.equal(state.rightOpen,false);
  views.save(state);
  assert.equal(calls.length,0);
  state.mode = "chat";
  views.save(state);
  assert.equal(calls[0].body.revision,8);
  assert.equal(calls[0].body.view.mode,"chat");
  calls.shift().finish({revision:9});
  await state.record.saving;
  assert.equal(state.record.revision,9);
});

test("New chat saves serialize changes, coalesce typing and keep pins without text", async () => {
  const {views,state,calls,input} = setup();
  state.threadId = null;
  const loaded = views.load(state);
  assert.equal(calls[0].body.thread_id,null);
  calls.shift().finish({view:saved({drafts:[{slot:"chat", text:"", versions:["version"]}]})});
  await loaded;
  state.rightOpen = true;
  views.save(state);
  input.value = "work";
  views.save(state);
  input.value = "latest";
  views.save(state);
  assert.equal(calls.length,1);
  assert.equal(calls[0].body.view.drafts[0].versions[0],"version");
  calls.shift().finish({revision:1});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(calls[0].body.revision,1);
  assert.equal(calls[0].body.view.drafts[1].text,"latest");
  calls.shift().finish({revision:2});
  await state.record.saving;
  assert.equal(state.record.revision,2);
});

test("Conflict retains the old page input and never retries against a newer revision", async () => {
  const {views,state,calls,notes,input} = setup();
  const loaded = views.load(state);
  calls.shift().finish({revision:5});
  await loaded;
  input.value = "local";
  views.save(state);
  calls.shift().reject({code:"operation_conflict"});
  await state.record.saving;
  assert.match(notes.pop(), /刷新/);
  assert.equal(input.value,"local");
  input.value = "more";
  views.save(state);
  assert.equal(calls.length,0);
  assert.match(context.sessionStorage.getItem(state.record.key),/more/);
  const other = setup();
  const restored = other.views.load(other.state);
  other.calls.shift().finish({revision:6, view:saved({mode:"chat"})});
  await restored;
  assert.equal(other.input.value,"more");
  assert.equal(other.state.mode,"chat");
  assert.equal(other.state.record.halted,true);
  other.views.save(other.state);
  other.input.value = "edited again";
  other.views.save(other.state);
  assert.equal(other.calls.length,0);
  const second = setup();
  const loadedAgain = second.views.load(second.state);
  second.calls.shift().finish({revision:6, view:saved({mode:"chat"})});
  await loadedAgain;
  assert.equal(second.input.value,"edited again");
  assert.equal(second.state.record.halted,true);
  second.input.value = "still local";
  second.views.save(second.state);
  assert.equal(second.calls.length,0);
  assert.match(context.sessionStorage.getItem(second.state.record.key),/still local/);
  context.sessionStorage.removeItem(second.state.record.key);
  const discarded = setup();
  const afterDiscard = discarded.views.load(discarded.state);
  discarded.calls.shift().finish({revision:6, view:saved({mode:"chat"})});
  await afterDiscard;
  assert.equal(discarded.input.value,"");
  assert.ok(!discarded.state.record.halted);
  context.sessionStorage.clear();
});

test("Observer controllers never request a private draft", async () => {
  const {views,state,calls,api} = setup();
  api.operation.role = "observer";
  await views.load(state);
  views.save(state);
  assert.equal(calls.length,0);
});

test("Discussion preserves the question, and changed checkpoints never reuse its answer", () => {
  const {state} = setup();
  const turn = {operation_id:"instance",activity:{status:"awaiting_answer",session_id:"session",gds:{checkpoint:{id:"one"}}}};
  let entry = {text:"first answer", checkpoint:"one", versions:["pin"], edit:1};
  state.discussion = true;
  entry = context.resumeDraft(state, turn, entry);
  assert.equal(entry.text, "");
  entry.text = "aside";
  state.discussion = false;
  entry = context.resumeDraft(state, turn, entry);
  assert.equal(entry.text, "first answer");
  assert.equal(entry.versions[0], "pin");
  turn.activity.gds.checkpoint.id = "two";
  entry = context.resumeDraft(state, turn, entry);
  assert.equal(entry.text, "");
  assert.equal(entry.checkpoint, "two");
  state.discussion = true;
  entry = context.resumeDraft(state, turn, entry);
  assert.equal(entry.text, "aside");
  assert.equal(state.earlierDrafts[0].text,"first answer");
});

test("A completed instance keeps its independent discussion text and version pins", () => {
  const {state} = setup();
  const turn = {operation_id:"done",activity:{status:"completed",gds:{checkpoint:{id:"closed"}}}};
  const entry = {text:"preserve", versions:["fixed"], checkpoint:null, edit:0};
  assert.equal(context.resumeDraft(state, turn, entry), entry);
});

test("A pending request, early research edit and original task choice preserve other server slots", async () => {
  const {views,state,calls,input} = setup();
  const loaded = views.load(state);
  state.request = {text:"check", kind:"chat"};
  state.mode = "research";
  state.earlyMode = true;
  state.earlyInput = new Map([["research","new topic"]]);
  const activity = {kind:"design", activity:{task_id:"external"}};
  state.externalActivity = activity;
  state.replyTaskId = "external";
  state.earlyChild = true;
  input.value = "new topic";
  calls.shift().finish({revision:6, children:[{id:"old",kind:"design",operation_id:"old"},
    {id:"other",kind:"design",operation_id:"other"}],
    references:[{version_id:"v",filename:"brief"}], view:saved({selected:"old", hidden:["other"], drafts:[
      {slot:"design",text:"keep",versions:["v"]}, {slot:"research",text:"prior",versions:["v"]},
      {slot:"child",child:"old",checkpoint:null,text:"child",versions:[]}]})});
  await loaded;
  assert.equal(input.value,"new topic");
  assert.equal(state.versions.get("v").filename,"brief");
  assert.equal(state.childReplies.get("old").text,"child");
  assert.equal(state.drafts.get("design"),"keep");
  assert.equal(state.drafts.get("chat"),"check");
  assert.equal(state.pins.get("research")[0],"v");
  assert.equal(state.hiddenChildren.has("other"),true);
  assert.equal(state.replyTaskId,"external");
  assert.equal(state.skillOperation,undefined);
  views.save(state);
  assert.equal(calls[0].body.view.selected,"external");
  assert.equal(calls[0].body.revision,6);
  calls.shift().finish({revision:7});
  await state.record.saving;
});

test("Lost save receipts compare unordered object fields but retain ordered version lists", async () => {
  for (const reversed of [false,true]) {
    const {views,state,calls} = setup();
    const loaded = views.load(state);
    const key = "local01.unsaved." + JSON.stringify(calls[0].body);
    const view = saved({drafts:[{slot:"design",child:null,checkpoint:null,text:"text",versions:["v1","v2"]}]});
    context.sessionStorage.setItem(key, JSON.stringify({revision:3,view}));
    const draft = Object.fromEntries(Object.entries(view.drafts[0]).reverse());
    if (reversed) draft.versions.reverse();
    calls.shift().finish({revision:4,view:{...view,drafts:[draft]}});
    await loaded;
    assert.equal(Boolean(state.record.halted), reversed);
    if (!reversed) assert.equal(context.sessionStorage.getItem(key), null);
    views.save(state);
    assert.equal(calls.length,0);
    context.sessionStorage.clear();
  }
});

test("A pending discussion protects only its slot while restoring prior pinned answers", async () => {
  const {views,state,calls} = setup();
  const entry = {text:"aside", edit:2, checkpoint:null, request:{operation_id:"aside"}};
  state.childReplies.set("task", entry);
  const loaded = views.load(state);
  const answer = {slot:"child",child:"task",checkpoint:"one",text:"answer",versions:["pin"]};
  calls.shift().finish({revision:4, children:[{id:"task",checkpoint:"one"}], view:saved({discussion:true,
    drafts:[answer, {...answer,checkpoint:null,text:"previous aside",versions:[]}]})});
  await loaded;
  assert.equal(entry.text, "aside");
  assert.equal(state.earlierDrafts.length, 1);
  state.rightOpen = true;
  views.save(state);
  assert.equal(calls[0].body.view.drafts.length, 2);
  calls.shift().finish({revision:5});
  await state.record.saving;
  entry.request = null;
  entry.text = "";
  state.discussion = false;
  const restored = context.resumeDraft(state, {operation_id:"task",activity:{status:"awaiting_answer",session_id:"session",gds:{checkpoint:{id:"one"}}}}, entry);
  assert.equal(restored.text, "answer");
  assert.equal(restored.versions[0], "pin");
});

test("A to B to A records the final selection even if B finishes late or loses its receipt", async () => {
  for (const lost of [true,false]) {
    const {views,state,calls,api,input} = setup();
    api.recovery = context.conversationRecovery(api, () => "root", [
      {navigation:{project_id:"project",resume:{thread_id:"a",selected:"1"}}}]);
    const b = {...state,threadId:"b"};
    const middle = views.load(b);
    const waiting = calls.shift();
    assert.equal(waiting.body.remember,true);
    b.gone = true;
    const back = views.load(state);
    assert.equal(calls.length,0);
    if (lost) {
      waiting.reject(new Error("lost"));
      await assert.rejects(middle,/lost/);
    } else {
      waiting.finish({view:saved()});
      await middle;
    }
    await new Promise(resolve => setImmediate(resolve));
    const last = calls.shift();
    assert.equal(last.body.remember,true);
    assert.equal(last.body.thread_id,"a");
    last.finish({view:saved({mode:"chat"})});
    await back;
    assert.equal(api.recovery.get("project").thread_id,"a");
    assert.equal(b.record,undefined);
    assert.equal(input.value,"");
  }
});

vm.runInContext(fs.readFileSync(__dirname + "/../web/execution-cursors.js", "utf8"), context);

test("A failed initial cursor write leaves the snapshot usable and an empty replay retries it", async () => {
  const scope = {project_id:"project",workspace_id:"workspace"};
  const task = {...scope,task_id:"task",status:"awaiting_answer"};
  const request = {projectId:"project",name:"Harbor",tasks:new Map(),taskCursors:new Map()};
  const writes = [];
  const polls = [];
  const api = async (route,body) => {
    if (route === "/api/projects/chat/view") {
      writes.push(body.cursor);
      assert.equal(request.tasks.get("task"),task);
      if (writes.length === 1) throw new Error("temporary write failure");
      return {...scope,cursor:body.cursor};
    }
    assert.equal(route,"/api/projects/execution/events");
    polls.push(body.cursor);
    if (body.cursor === undefined) return {...scope,cursor:7,before:2,tasks:[{cursor:7,task}]};
    return {...scope,cursor:7,events:[]};
  };
  api.recovery = context.conversationRecovery(api, () => "root", [
    {navigation:{project_id:"project",resume:{thread_id:"a",selected:"1",cursor:null}}}]);
  const snapshot = await context.loadExecutionSnapshot(api,request,()=>true);
  assert.equal(snapshot.cursor,7);
  assert.equal(request.before,2);
  assert.equal(request.tasks.get("task"),task);
  assert.equal(api.recovery.get("project").cursor,null);
  await context.replayExecutionEvents(api,request,()=>true);
  await context.replayExecutionEvents(api,request,()=>true);
  assert.deepEqual(polls,[undefined,7,7]);
  assert.deepEqual(writes,[7,7]);
  assert.equal(api.recovery.get("project").cursor,7);
  assert.equal(request.tasks.size,1);
});

test("a rejected draft can be corrected without discarding siblings or silently sending", async () => {
  for (const queued of [false, true]) {
    context.sessionStorage.clear();
    const {views, state, calls, input, notes} = setup();
    const loaded = views.load(state);
    calls.shift().finish({revision:5});
    await loaded;
    state.drafts.set("design", "Keep my design");
    input.value = "Rejected draft";
    views.save(state);
    const refused = calls.shift();
    if (queued) {
      input.value = "Corrected";
      views.save(state);
    }
    refused.reject({code:"restricted_request"});
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(state.record.restricted, true);
    assert.equal(Boolean(state.record.halted), false);
    assert.match(notes.at(-1), /修改/);
    assert.throws(() => views.bind(state, {}, () => "key"), {code:"restricted_request"});
    if (!queued) {
      assert.equal(calls.length, 0);
      input.value = "Corrected";
      views.save(state);
    }
    assert.equal(calls.length, 1);
    const next = calls.shift();
    assert.equal(next.body.revision, 5);
    assert.deepEqual(Array.from(next.body.view.drafts, x => x.text), ["Corrected","Keep my design"]);
    next.finish({revision:6});
    await state.record.saving;
    assert.equal(state.record.restricted, false);
    assert.equal(state.record.revision, 6);
    assert.equal(state.viewError, "");
    assert.equal(calls.length, 0);
    assert.equal(context.sessionStorage.getItem(state.record.key), null);
  }
});

test("ADR-0035. Late receipts consume only the same ordered reference and original text", () => {
  const {state,input} = setup();
  const a = "a".repeat(64), b = "b".repeat(64);
  state.versions = new Map([[a, {sha256:"1".repeat(64)}],[b, {sha256:"2".repeat(64)}]]);
  state.pins.set("chat",[a]);
  input.value = "Discuss";
  const guard = context.mentionFields(state,[a]);
  const request = {text:input.value, view_guard:guard};
  assert.equal(context.sameMentions(guard,context.mentionFields(state,[b])),false);
  assert.equal(context.sameMentions(guard,{mentions:[{version_id:a,sha256:"0".repeat(64)}]}),false);
  assert.equal(context.sameMentions(guard,context.mentionFields(state,[a])),true);
  state.pins.set("chat",[b]);
  context.clearSentDraft(state,request,input);
  assert.equal(input.value,"Discuss");
  assert.deepEqual(state.pins.get("chat"),[b]);
  state.pins.set("chat",[a]);
  context.clearSentDraft(state,request,input);
  assert.equal(input.value,"");
  assert.equal(state.pins.has("chat"),false);
});

test("Reload before a pin save binds the recovered digest without reselecting", async () => {
  context.sessionStorage.clear();
  const {views,state,calls,input} = setup(), loaded = views.load(state);
  const version_id = "a".repeat(64), sha256 = "b".repeat(64);
  const draft = {slot:"chat", child:null, checkpoint:null, text:"Ask", versions:[version_id]};
  context.sessionStorage.setItem("local01.unsaved." + JSON.stringify(calls[0].body),
    JSON.stringify({revision:0, view:saved({mode:"chat", drafts:[draft]})}));
  calls.shift().finish();
  await loaded;
  views.save(state);
  const request = state.freshRequest = {operation_id:"ask", text:input.value};
  views.hold(state, request);
  calls.shift().finish({revision:1, references:[{version_id,sha256},{version_id:"foreign",sha256}]});
  await state.record.saving;
  views.bind(state, request, () => "key");
  assert.deepEqual({...request.view_guard.mentions[0]}, {version_id,sha256});
  assert.equal(state.versions.size,1);
});

test("paired queue saves B under its own view revision and leaves C in the composer",async()=>{
  for (const typed of ["", "C", "B"]) {
    context.sessionStorage.clear();
    const {views,state,calls,input}=setup();
    const loaded=views.load(state);
    calls.shift().finish();
    await loaded;
    input.value=typed;
    const request={text:"B",operation_id:"send-b"};
    state.request=state.freshRequest=state.queuedRequest=request;
    views.hold(state,request);
    assert.equal(calls.length,1,"queue needs a saved dispatch view");
    const save=calls.shift();
    assert.equal(save.body.view.drafts[0].text,"B");
    assert.equal(input.value,typed);
    save.finish({revision:1});
    await state.record.saving;
    views.bind(state,request,()=>"sending");
    assert.equal(request.view_guard.revision,1);
    const staged=views.release(state,request,{thread_id:"a"});
    assert.equal(staged,true);
    const next=JSON.parse(context.sessionStorage.getItem(state.record.key));
    assert.equal(next.view.drafts[0]?.text || "",typed);
    assert.equal(next.revision,2);
  }
});
