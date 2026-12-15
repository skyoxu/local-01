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
  assert.equal(page.get("-children").hidden,true);
  if (lost) stale.reject(new TypeError("Failed to fetch"));
  else stale.resolve({workspace_id:"workspace",project_id:"a",thread_id:"thread-a",
    main_thread_id:"thread-a",turns:[],threads:[]});
  await tick();
  assert.equal(page.get("-children").hidden,true);
  assert.doesNotMatch(page.get("-note").textContent,/Failed to fetch/);
  assert.equal(page.calls.length,0);
});

test("an interrupted research send only reads the original receipt without moving focus",async()=>{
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
  assert.equal(page.get("-children").hidden,true);
  assert.equal(page.get("-check").hidden,true);
  assert.equal(page.calls.length,0);
});

test("a lost view receipt only permits an unchanged revision to save the same draft again",async()=>{
  for (const revision of [4,5,6]) {
    const page=browser(new Map(),"workspace",null,true);
    page.chat.update();
    await page.response();
    const view={mode:"chat",discussion:false,right_open:true,panel:"summary",selected:null,hidden:[],reference:null,drafts:[]};
    const reply=async(revision,view)=>page.response({...page.calls[0].body,revision,view,children:[],references:[],issues:[]});
    await reply(4,view);
    page.get("-text").value="Private draft";
    page.get("-text").trigger("input");
    const save=page.calls.shift();
    assert.equal(save.route,"/api/projects/chat/view");
    save.reject({code:"connection_interrupted"});
    await tick();
    assert.equal(page.calls[0].route,save.route);
    assert.equal(page.calls[0].body.view,undefined);
    await reply(revision,view);
    if(revision===4) {
      assert.equal(page.calls[0].route,save.route);
      assert.deepEqual(page.calls[0].body,save.body);
      await reply(5,save.body.view);
    } else assert.equal(page.get("-discard-local").hidden,false);
    assert.equal(page.calls.length,0);
    assert.equal(page.get("-text").value,"Private draft");
  }
});

// AD-8 / ADR-0035. Reconciliation is bound to the child operation, not the conversation turn.
async function pausedStudy(overrides={}) {
  const page=browser();
  page.chat.update();
  const study=result({operation_id:"original",text:"Research"});
  const activity=study.activity;
  // A research turn and its activity both describe the same underlying task.
  study.task=activity;
  Object.assign(activity,{status:"paused",executor:"opencode",operation_id:"last-search",base_revision:4,
    diagnostic:"outcome_unknown",run:{generation:2,dispatch_state:"uncertain"},updated_utc:"2026-12-15T08:39:40Z",...overrides});
  Object.assign(activity.gds.checkpoint,{step:"domain-steps/step-06-research-synthesis.md",completed_steps:["a","b","c","d","e"]});
  await page.response({thread_id:"thread-a",turns:[study],research:{choice:"enabled",generation:1}});
  const row=page.get("-timeline").children.find(item=>item.children[0]?.textContent==="公开研究");
  assert.ok(row);
  return {page,row,activity};
}

test("a paused research summary exposes progress and only checks the original receipt",async()=>{
  const {page,row,activity}=await pausedStudy();
  assert.match(row.children[1].textContent,/第 6 步.*研究汇总已暂停.*可能已发送.*5 个.*找回上次的答复.*不会重新发送/);
  const [check,note]=row.children[3].children;
  assert.equal(check.textContent,"核对原结果");
  assert.equal(check.hidden,false);
  assert.equal(page.calls.length,0);
  const pending=check.trigger("click");
  check.trigger("click");
  assert.equal(page.calls.length,1);
  const call=page.calls.shift();
  assert.equal(call.route,"/api/projects/execution/control");
  assert.deepEqual({...call.body},{name:"Harbor",project_id:"a",task_id:activity.task_id,
    operation_id:"last-search",generation:2,action:"reconcile"});
  call.resolve({...activity});
  await pending;
  assert.match(note.textContent,/第 6 步.*上次请求的答复未能找回.*已保存的 5 个步骤仍在.*没有重新搜索/);
  assert.doesNotMatch(note.textContent,/未找到可恢复的研究结果/);
  assert.equal(page.calls.length,0);
});
test("stale, superseded and confirmed unsent research cannot issue an uncertain check",async()=>{
  const {page,row}=await pausedStudy();
  page.select("b","Other");
  const n=page.calls.length;
  await row.children[3].children[0].trigger("click");
  assert.equal(page.calls.length,n);
  const old=await pausedStudy({option_current:false});
  assert.equal(old.row.children[3],undefined);
  const unsent=await pausedStudy({diagnostic:"dispatch_not_sent",run:{generation:2,dispatch_state:"not_sent"}});
  assert.match(unsent.row.children[1].textContent,/已确认原请求未发送/);
  assert.equal(unsent.row.children[3],undefined);
});

test("continuing paused research reselects the skill on every visit without dispatching",async()=>{
  const {page}=await pausedStudy();
  const next=page.get("-next-action"),input=page.get("-text");
  input.value="Ordinary draft";
  input.trigger("input");
  for(const n of [0,1]) {
    assert.equal(next.textContent,"继续公开研究");
    assert.equal(next.disabled,false);
    await next.trigger("click");
    assert.equal(page.get("-mode-label").hidden,false);
    assert.equal(page.get("-mode-name").textContent,"公开研究");
    assert.equal(page.get("-children").hidden,true);
    assert.match(input.placeholder,/研究已暂停/);
    assert.equal(input.value,n?"继续":"");
    input.value="继续";
    input.trigger("input");
    page.get("-form").trigger("submit");
    await tick();
    assert.match(page.get("-note").textContent,/核对原结果/);
    assert.equal(input.value,"继续");
    page.get("-mode-exit").trigger("click");
    assert.equal(input.value,"Ordinary draft");
    assert.equal(page.get("-mode-label").hidden,true);
    assert.equal(page.calls.length,0);
  }
});

// ADR-0035. A new clarification task must not capture a command targeting the older research.
async function researchPair(extra=[],mode="research") {
  const page=browser();
  const study=(id,n,step,overrides={})=>{
    const task={...turn("paused").task,task_id:id.repeat(32),role:"design-child",operation_id:"op"+id,
      executor:"opencode",diagnostic:"outcome_unknown",run:{generation:0,dispatch_state:"uncertain"},
      gds:{workflow_id:"gds-domain-research",checkpoint:{id:"p"+id,step:"domain-steps/step-0"+step+"-study.md",
        completed_steps:Array(step-1).fill("section"),choices:[],question:"Confirm?"}},...overrides};
    return turn(task.status,{sequence:n,operation_id:id,kind:"research",text:step===1?"那继续第六步":"Study "+id,task,activity:task});
  };
  page.chat.update();
  const turns=[study("a",1,6), ...extra.map((override,i)=>study("c",2+i,6,override)),
    study("b",2+extra.length,1,{status:"awaiting_answer",diagnostic:null})];
  await page.response({thread_id:"thread-a",turns,research:{choice:"enabled",generation:1}});
  if(mode==="research") {
    page.get("-mode-toggle").trigger("click");
    page.get("-mode-research").trigger("click");
  }
  return page;
}

for(const mode of ["research","chat"]) test("route the sixth step from "+mode+" to the older task without sending",async()=>{
  const page=await researchPair([],mode);
  const input=page.get("-text");
  input.value=mode==="chat"?"请继续第 6 步":"那继续第六步";
  input.trigger("input");
  await page.get("-form").trigger("submit");
  await tick();
  assert.equal(page.calls.length,0);
  assert.match(page.get("-note").textContent,/原研究第 6 步.*暂停/);
  assert.equal(page.get("-mode-name").textContent,"公开研究");
  assert.match(input.placeholder,/暂停/);
  assert.equal(input.value,"");
  assert.equal(page.get("-children").hidden,true);
  page.get("-mode-exit").trigger("click");
  await page.get("-next-action").trigger("click");
  assert.match(input.placeholder,/暂停/);
  assert.equal(page.calls.length,0);
});

test("ambiguous and missing step commands never dispatch or select a different project",async()=>{
  const page=await researchPair([{}, {project_id:"other"}, {option_current:false}]);
  const input=page.get("-text");
  input.value="继续第六步";
  await page.get("-form").trigger("submit");
  const note=page.get("-note");
  assert.match(note.textContent,/多条研究/);
  assert.equal(note.children.length,2);
  note.children[0].trigger("click");
  assert.match(note.textContent,/原研究第 6 步/);
  input.value="继续第五步";
  await page.get("-form").trigger("submit");
  assert.match(note.textContent,/未新建研究/);
  assert.equal(input.value,"继续第五步");
  assert.equal(page.calls.length,0);
});

test("repeating a search needs fresh confirmation and advances only the paused attempt",async()=>{
  const {page,row,activity}=await pausedStudy({can_repeat_search:true});
  const [button,note]=row.children.slice(-2);
  assert.equal(button.textContent,"重新搜索并继续第 6 步");
  await button.trigger("click");
  assert.equal(page.calls.length,0);
  page.approve();
  const pending=button.trigger("click");
  button.trigger("click");
  assert.equal(page.calls.length,1);
  const call=page.calls.shift();
  assert.equal(call.route,"/api/projects/execution/control");
  assert.deepEqual({...call.body},{name:"Harbor",project_id:"a",task_id:activity.task_id,
    operation_id:"last-search",generation:2,action:"repeat_search"});
  call.resolve({...activity,status:"queued",run:{generation:3}});
  await pending;
  assert.match(note.textContent,/已提交第 6 步/);
  assert.equal(page.calls.length,0);
});

test("a stale research action and a dropped reply never repeat a request",async()=>{
  const {page,row}=await pausedStudy({can_repeat_search:true});
  page.approve();
  const [button,note]=row.children.slice(-2);
  const pending=button.trigger("click");
  page.calls.shift().reject(new TypeError("Failed to fetch"));
  await pending;
  assert.match(note.textContent,/不会自动重发/);
  await button.trigger("click");
  assert.equal(page.calls.length,0);
  const other=await pausedStudy({can_repeat_search:true});
  other.page.approve();
  other.page.select("b","Other");
  const before=other.page.calls.length;
  await other.row.children.at(-2).trigger("click");
  assert.equal(other.page.calls.length,before);
});

test("reopening the mode prefers the original pause and routes open questions to discussion",async()=>{
  const page=await researchPair();
  const input=page.get("-text");
  assert.match(input.placeholder,/暂停/);
  input.value="我想了解研究内容";
  input.trigger("input");
  await page.get("-form").trigger("submit");
  await tick();
  assert.equal(page.calls.length,1);
  assert.equal(page.calls[0].route,"/api/projects/chat/send");
  assert.equal(page.calls[0].body.kind,undefined);
  assert.equal(page.calls[0].body.text,input.value);
});

test("explicit new topics still open a separate research after a pause",async()=>{
  const page=await researchPair();
  const input=page.get("-text");
  input.value="新研究：Tide game";
  input.trigger("input");
  await page.get("-form").trigger("submit");
  await tick();
  assert.equal(page.calls[0].body.kind,"research");
});

// ADR-0035. The historical first-step detour must not invite a new answer after synthesis.
async function returnedStudy({question="那继续第六步",confirmed="",later=false,kind="research"}={}) {
  const page=browser();
  const make=(n,text,status,updated,cp)=>{
    const task={...turn(status).task,task_id:String(n).repeat(32),role:"design-child",operation_id:"op"+n,
      updated_utc:"2026-12-15T10:0"+updated+":00Z",
      gds:{workflow_id:kind==="research"?"gds-domain-research":"gds-create-game-brief",checkpoint:cp}};
    return turn(status,{sequence:n,operation_id:"turn"+n,kind,text,task,activity:task,
      created_utc:"2026-12-15T10:0"+n+":00Z"});
  };
  const original=make(1,"Study A","completed",4,{step:"domain-steps/step-06-research-synthesis.md",
    completed_steps:Array(6).fill("done"),confirmed_topic:"A"});
  const detour=make(2,question,"awaiting_answer",2,{id:"detour",step:"domain-steps/step-01-init.md",
    confirmed_topic:confirmed,question:"Old request",choices:["C"]});
  const turns=[original,detour];
  for (const n of later?[3,5]:[3]) turns.push(turn("completed",{sequence:n,operation_id:"chat"+n,
    created_utc:"2026-12-15T10:0"+n+":00Z",kind:"chat",text:"Ask "+n,reply:"Reply "+n}));
  page.chat.update();
  await page.response({thread_id:"thread-a",turns,research:{choice:"enabled",generation:1}});
  return {page,rows:()=>page.get("-timeline").children};
}

test("a finished original study supersedes only the mistaken step navigation and locates its report",async()=>{
  const {page,rows}=await returnedStudy();
  const text=()=>rows().map(r=>r.children[1]?.textContent);
  assert.ok(rows().some(r=>r.children[0]?.textContent==="历史记录 · 已定位到原研究"));
  assert.ok(!text().includes("等待您确认...") && !text().includes("Old request"));
  assert.ok(!page.get("-next-action").textContent.includes("继续公开研究"));
  assert.equal(rows().at(-1).dataset.resultTask,"1".repeat(32));
  const before=page.calls.length;
  page.get("-text").value="那继续第六步";
  await page.get("-form").trigger("submit");
  assert.match(page.get("-note").textContent,/研究已完成/);
  assert.equal(page.scrolled.at(-1).dataset.resultTask,"1".repeat(32));
  assert.equal(page.calls.length,before);
});

for (const options of [{question:"Study B"},{confirmed:"B"},{kind:"design"}])
  test("retain independent prompts and put the child return between earlier and later chat "+JSON.stringify(options),async()=>{
    const {rows}=await returnedStudy({...options,later:true});
    const text=rows().map(r=>r.children[1]?.textContent);
    assert.ok(text.includes("等待您确认...") && text.some(value=>value?.includes("Old request")));
    const index=rows().findIndex(r=>r.dataset.resultTask==="1".repeat(32));
    assert.ok(text.indexOf("Reply 3")<index && index<text.indexOf("Ask 5"));
    assert.equal(text.at(-1),"Reply 5");
  });
