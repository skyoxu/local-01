"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element } = require("./handoff-browser-fixture.cjs");

test("the interview retries a confirmed original native session and uses its observed generation", async () => {
  const elements = new Map();
  const document = { getElementById(id) {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  } };
  const context = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/interview-recovery.js"), "utf8"), context);
  const actions = [];
  const original = { task_id: "original-attempt", status: "paused", diagnostic: "interview_not_dispatched",
    session_id: "original-native", retry_allowed: true, generation: 6 };
  const session = { id: "interview", status: "active", in_flight: original };
  let state = { interview: session, current_source: true };
  const view = context.bindInterviewRecovery(document, (action, fields) => actions.push({ action, fields: { ...fields } }),
    () => state);
  const button = document.getElementById("interview-retry-dispatch");
  view.draw(session, false, true);
  assert.equal(button.hidden, false);
  await button.trigger("click");
  assert.deepEqual(actions, [
    { action: "retry_dispatch", fields: { interview_id: "interview", task_id: "original-attempt", generation: 6 } },
  ]);

  for (const attempt of [
    { ...original, generation: 7 },
    { ...original, retry_allowed: false },
    { ...original, task_id: "another-attempt" },
  ]) {
    state = { interview: { ...session, in_flight: attempt }, current_source: true };
    await button.trigger("click");
  }
  assert.equal(actions.length, 1);

  view.draw(state.interview, false, true);
  const unknown = { ...original, retry_allowed: false, diagnostic: "outcome_unknown" };
  state = { interview: { ...session, in_flight: unknown }, current_source: true };
  view.draw(state.interview, false, true);
  assert.equal(button.hidden, true);
  assert.equal(document.getElementById("interview-close-attempt").hidden, false);
});

test("stage recovery binds a confirmed retry or explicit closure to the observed attempt", async () => {
  const make = id => Object.assign(new Element(),{id});
  const elements = ["original-attempt","attempt-reason","retry-dispatch","close-attempt","close-attempt-button"]
    .map(s => make("interview-"+s));
  const panel = make("interview-recovery");
  panel.querySelectorAll = () => elements;
  panel.querySelector = () => ({});
  const document = {createElement:make,getElementById:()=>({cloneNode:()=>panel})};
  const session = {id:"stage",status:"active",source:{filename:"brief.md",version_id:"original"},version:2,
    offer:{task_id:"brief"},project_revision:3,in_flight:{task_id:"attempt",generation:7,status:"paused",retry_allowed:true}};
  const state = {project:{id:"harbor"},threadId:"harbor-original"};
  const context = vm.createContext({projectChatMessage:()=>{
    const card = new Element();
    card.append(new Element("p"),new Element("p"));
    return card;
  },projectChatStatuses:{},
    crypto:require("node:crypto"),stageInterview:()=>session});
  for (const file of ["project-materials","interview-recovery","project-chat-grill"])
    vm.runInContext(readFileSync(path.join(__dirname,"../web/"+file+".js"),"utf8"),context);
  const calls = [];
  const api = async (route,body) => {
    calls.push({route,body});
    const retry = body.action === "retry_dispatch";
    return {...body,status:retry?"queued":"attempt_closed",generation:body.generation + Number(retry)};
  };
  context.projectChatSkillTurn = () => null;
  let redraws = 0;
  const view = context.bindStageInterview(document,api,()=>true,()=>({project_id:"harbor"}),()=>{},()=>{},()=>redraws++);
  view.append(state,session,[]);
  assert.equal(calls.length,0);
  await elements[2].trigger("click");
  assert.equal(calls.length,1);
  assert.equal(calls[0].route,"/api/projects/execution/interview-recovery");
  assert.equal(calls[0].body.thread_id,"harbor-original");
  assert.equal(calls[0].body.generation,7);
  assert.equal(calls[0].body.task_id,"attempt");
  assert.equal(calls[0].body.interview_id,"stage");
  assert.equal(calls[0].body.base_revision,3);
  session.in_flight.retry_allowed = false;
  await elements[2].trigger("click");
  assert.equal(calls.length,1);
  elements[1].value = "Checked original receipt";
  await elements[3].trigger("submit");
  assert.equal(calls.length,2);
  // The form dispatches asynchronously without returning the change promise.
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(redraws,2);
  assert.equal(calls[1].body.thread_id,"harbor-original");
  assert.equal(calls[1].body.action,"close_attempt");
  assert.equal(calls[1].body.reason,elements[1].value);
  assert.equal(calls[1].body.generation,7);
});

// ADR-0055. The publication and first question use the same captured thread.
test("a stage acceptance and next question keep the current owner", async () => {
  const offer = {task_id:"stage",stage:"gds-gdd",materials:[{version_id:"gdd",native_name:"gdd.md"}]};
  const session = {id:"interview",version:0,status:"offered",project_revision:2,offer};
  const state = {threadId:"owner",project:{id:"project"},guideInputs:{interviews:{stage:session}}};
  const context = vm.createContext({crypto:require("node:crypto"),projectChatSkillTurn:()=>null,
    stageInterview:()=>state.guideInputs.interviews.stage});
  for (const file of ["research-resume","project-chat-grill"])
    vm.runInContext(readFileSync(path.join(__dirname,"../web/"+file+".js"),"utf8"),context);
  const calls = [], actions = [];
  const api = async (path,body) => {
    calls.push({path,body});
    if(path.endsWith("interview-next"))return {interview_id:session.id,project_id:"project"};
    return {...session,operation_id:body.operation_id,version:1,status:"active",project_id:"project"};
  };
  const view = context.bindStageInterview({},api,()=>true,()=>({project_id:"project"}),()=>{},()=>{},()=>{});
  view.controls(state,session,{},(_,run)=>{actions.push(run);return {};});
  await actions[0]();
  assert.deepEqual(calls.map(c=>c.body.thread_id),["owner","owner"]);
  assert.equal(calls[0].body.version_id,"gdd");
  assert.equal(calls[1].path,"/api/projects/execution/interview-next");
  assert.equal(calls[1].body.interview_id,session.id);
});

// ADR-0035. Keep the selected publication bound to its topic even if presentation order changes.
test("UX interview labels follow material identity, including after skipping", async () => {
  const materials = [
    {native_name:"EXPERIENCE.md", filename:"experience-v2.md", version_id:"ux-2"},
    {native_name:"DESIGN.md", filename:"design-v3.md", version_id:"visual-3"},
  ];
  const session = {id:"ux", version:1, status:"offered", offer:{stage:"gds-ux", task_id:"task", materials}};
  const context = vm.createContext({crypto:require("node:crypto"), stageInterview:()=>session,
    projectChatSkillTurn:()=>null, projectChatMessage:()=>new Element()});
  for (const file of ["research-resume","project-chat-grill"])
    vm.runInContext(readFileSync(path.join(__dirname,"../web/"+file+".js"),"utf8"),context);
  const calls = [], buttons = [];
  const view = context.bindStageInterview({createElement:tag=>new Element(tag)}, async (_,body)=>{
    calls.push([body.action, body.version_id]);
    return {...session,project_id:"sample",operation_id:body.operation_id,version:2};
  },()=>true,()=>({}),()=>{},()=>{},()=>{});
  const state = {project:{id:"sample"},guideInputs:{interviews:{task:session}}};
  view.controls(state,session,{},(textContent,click)=>{
    const button = {textContent,click};
    buttons.push(button);
    return button;
  });
  const labels = list => list.map(b=>b.textContent);
  assert.deepEqual(labels(buttons),["交互体验访谈","视觉设计访谈","跳过访谈"]);
  const rows = [];
  view.append(state,session,rows);
  assert.deepEqual(labels(rows[0].children),labels(buttons));
  assert.equal(calls.length,0);
  for (const button of buttons) await button.click();
  assert.deepEqual(calls,[["accept","ux-2"],["accept","visual-3"],["decline",undefined]]);
  view.append(state,{...session,status:"declined"},rows);
  assert.deepEqual(labels(rows[1].children),["重新打开交互体验访谈","重新打开视觉设计访谈"]);
  view.append(state,{...session,offer:{stage:"gds-gdd",materials:[{native_name:"gdd.md"}]}},rows);
  assert.deepEqual(labels(rows[2].children),["进入访谈","跳过访谈"]);
});
