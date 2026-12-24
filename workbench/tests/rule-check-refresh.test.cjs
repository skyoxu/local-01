"use strict";

// AD-8, ADR-0032. Refresh may read a newer observation but never mints a new receipt.
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { harness, Element } = require("./handoff-browser-fixture.cjs");
const next = () => new Promise(setImmediate);
const source = {id:"gdd", revision:3, filename:"game.md"};
const read = "/api/projects/execution/gdd-checks";
const write = "/api/projects/execution/check-gdd";
const report = status => ({status, applicability:"applicable", findings:[]});
const record = id => ({operation_id:"op-"+id, result_id:id, project_revision:3,
  layers:{G1:report("pass"), G2:report("pending")}});
const current = {project_id:"one", project_revision:4, source, source_status:"current",
  counts:{passed:1, applicable:3, unknown:1},
  layers:{...record("a").layers, G3:report("issue"), G4:report("not_applicable")},
  history:[record("a"),record("b")]};
const changed = {...current, layers:{...current.layers, G1:report("stale")}};
const missing = {...current, history:[], layers:{G1:report("pending")}};

async function panel(view, inputs=[source], storage=new Map()) {
  const h = harness();
  const project = {status:"ready",revision:4,design_inputs:inputs};
  const request = {name:"Harbor",projectId:"one",projectRevision:4};
  const form = h.get("rule-check-form"), button = new Element("button");
  form.append(button);
  const scripts = vm.createContext({document:h.document, api:h.api, project:()=>project,
    request:()=>request, isCurrent:item=>item===request, currentGddSources:list=>list.filter(x=>!x.edit_blocked),
    crypto: require("node:crypto"), sessionStorage:{getItem:id=>storage.get(id),setItem:(id,v)=>storage.set(id,v),
      removeItem:id=>storage.delete(id)}});
  for (const file of ["rule-checks.js","handoff-review-view.js"]) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, "../web", file), "utf8"),scripts);
  }
  const controller=vm.runInContext("bindRuleChecks(document,api,project,request,isCurrent)",scripts);
  controller.update();
  const last=()=>h.requests.at(-1);
  assert.equal(last().route,read);
  last().resolve(view);
  await next();
  return {...h,button,submit:()=>form.trigger("submit"),last,storage,controller};
}


test("saving waits for earlier reads, suppresses stale polls and releases a failed save",async()=>{
  const a={...source,id:"A",thread_id:"one"}, b={...source,id:"B",thread_id:"one"};
  const h=await panel({...current,source:b},[a,b]);
  let draft={version_id:"v1",source_id:"A"};
  h.api.gddThread=()=>"one";
  h.api.gddGuide=()=>({drafts:[draft]});
  h.api.syncGddThread();
  assert.equal(h.last().body.source_id,"A");
  const started=h.requests.length;
  let attempts=0;
  const save=fn=>h.api.withDraftSave("one","one","v1",fn);
  const failure=save(()=>{attempts++;throw new Error("conflict")});
  await next();
  assert.equal(attempts,0);
  h.last().resolve({...current,source:a});
  await assert.rejects(failure,/conflict/);
  const readAgain=h.controller.refresh();
  assert.equal(h.requests.length,started+1);
  h.last().resolve({...current,source:a});
  await readAgain;
  const writing=save(()=>{attempts++;return "saved"});
  await h.controller.refresh();
  assert.equal(await writing,"saved");
  await h.controller.refresh();
  assert.equal(h.requests.length,started+1);
  assert.equal(attempts,2);
  draft={version_id:"v2",source_id:"B"};
  h.api.syncGddThread();
  assert.equal(h.last().body.source_id,"B");
  h.last().resolve({...current,source:b});
  await next();
});

test("a synchronous assessment lock blocks another submission before the first read",async()=>{
  const h=await panel(current);
  h.get("rule-checks").beginRefresh=()=>false;
  await h.submit();
  assert.deepEqual(h.requests.map(call=>call.route),[read]);
});

test("switching conversations selects their own GDD without a write or another thread's pin",async()=>{
  const a={...source,id:"A",thread_id:"one"}, b={...source,id:"B",thread_id:"two"};
  const h=await panel({...current,source:b},[a,b]);
  h.api.gddThread=()=>"one";
  h.api.syncGddThread();
  assert.equal(h.last().body.source_id,"A");
  h.last().resolve({...current,source:a});
  await next();
  h.api.gddThread=()=>"two";
  h.api.syncGddThread();
  assert.equal(h.last().body.source_id,"B");
  h.last().resolve({...current,source:b});
  await next();
  h.api.gddThread=()=>"one";
  h.api.syncGddThread();
  assert.equal(h.last().body.source_id,"A");
  assert.ok(h.requests.every(call=>call.route===read));
});

test("automatic saves follow commit order after reload while explicit source choices survive",async()=>{
  const inputs=[source];
  const first=await panel(current,inputs);
  const newer={...source,id:"bbb"}, latest={...source,id:"aaa"};
  inputs.push(newer);
  first.controller.update();
  assert.equal(first.last().body.source_id,newer.id);
  assert.equal(first.storage.size,0);
  // A later save arrived while this page was closed.
  inputs.push(latest);
  const reopened=await panel({...current,source:latest},inputs,first.storage);
  assert.equal(reopened.last().body.source_id,latest.id);
  const picker=reopened.get("rule-check-source");
  picker.value=source.id;
  picker.trigger("change");
  const explicit=await panel(current,inputs,first.storage);
  assert.equal(explicit.last().body.source_id,source.id);
  inputs.push({...source,id:"batch1"},{...source,id:"batch2"});
  explicit.controller.update();
  assert.equal(explicit.last().body.source_id,"batch2");
  assert.equal(first.storage.size,0);
  assert.ok([first,reopened,explicit].every(h=>h.requests.every(call=>call.route===read)));
});

test("same GDD refresh and repeated click retain receipt identities, expanded evidence and pending issues",async()=>{
  const h=await panel(current);
  const observed=[];
  h.get("rule-checks").beginRefresh=kind=>(result,live,previous)=>observed.push({kind,result,live,previous});
  const original=h.get("rule-check-output").children[2];
  original.open=true;
  assert.equal(h.button.textContent,"刷新核验回执");
  for(let i=0;i<2;i++){
    const click=h.submit();
    assert.equal(h.button.disabled,true);
    await h.submit();
    assert.equal(h.last().route,read);
    h.last().resolve(structuredClone(current));
    await click;
    assert.equal(h.button.disabled,false);
    assert.equal(observed[i].kind,"check");
    assert.equal(observed[i].live.history[0].result_id,"a");
    assert.notEqual(observed[i].live,observed[i].previous);
    assert.deepEqual(Object.keys(observed[i].live.layers),["G1","G2","G3","G4"]);
    assert.equal(h.get("rule-check-output").children[2],original);
    assert.ok(original.open);
    assert.match(h.get("rule-check-note").textContent,/已刷新/);
  }
  assert.deepEqual(h.requests.map(call=>call.route),[read,read,read]);
  assert.deepEqual(h.get("rule-checks").evidence.history.map(item=>item.result_id),["a","b"]);
  assert.equal(h.storage.size,0);
});

const analyzed = {...current,prototype_focus:{receipt_id:"a",state:"idle"}};
const focusRoute = "/api/projects/execution/gdd-focus";

test("only an explicit current G1 refresh starts a focus request and leaves open evidence intact",async()=>{
  const h=await panel(analyzed);
  const original=h.get("rule-check-output").children[2];
  original.open=true;
  const click=h.submit();
  h.last().resolve(analyzed);
  await next();
  const post=h.last();
  assert.equal(post.route,focusRoute);
  assert.equal(post.body.receipt_id,"a");
  assert.equal(post.body.project_id,"one");
  assert.equal(post.body.source_id,"gdd");
  assert.equal(post.body.source_revision,3);
  assert.ok(post.body.operation_id);
  const running={receipt_id:"a",state:"running",task_id:"task"};
  post.resolve(running);
  await next();
  assert.equal(h.last().route,read);
  h.last().resolve({...analyzed,prototype_focus:running});
  await click;
  const passive=h.controller.refresh();
  const completed={...running,state:"completed",answers:{experience:"Tradeoff"}};
  h.last().resolve({...analyzed,prototype_focus:completed});
  await passive;
  assert.equal(h.get("rule-checks").evidence.prototype_focus.answers.experience,"Tradeoff");
  assert.equal(h.get("rule-check-output").children[2],original);
  assert.ok(original.open);
  assert.deepEqual(h.requests.map(call=>call.route),[read,read,focusRoute,read,read]);
  assert.equal(h.storage.size,0);
});

test("running, changed, recovered and observer views are always read-only during a refresh",async()=>{
  const running={...analyzed,prototype_focus:{receipt_id:"a",state:"running",task_id:"t"}};
  const newer={...analyzed,history:[record("c")],prototype_focus:{receipt_id:"c",state:"idle"}};
  for(const [view,live,mode] of [[running,running],[running,analyzed],[analyzed,newer],
      [analyzed,analyzed,"observer"],[analyzed,analyzed,"recovered"]]){
    const h=await panel(view);
    if(mode==="observer")h.api.operation={role:"observer"};
    if(mode==="recovered")h.storage.set("local01.ruleCheck.one.4.gdd","op-a");
    const click=h.submit();
    h.last().resolve(live);
    await click;
    assert.deepEqual(h.requests.map(call=>call.route),[read,read]);
    assert.equal(h.storage.size,0);
  }
});

test("an uncertain focus submission reuses its operation for the same receipt",async()=>{
  const h=await panel(analyzed);
  let previous;
  for(let i=0;i<2;i++){
    const click=h.submit();
    h.last().resolve(analyzed);
    await next();
    assert.equal(h.last().route,focusRoute);
    if(i)assert.equal(h.last().body.operation_id,previous);
    previous=h.last().body.operation_id;
    h.last().reject(Object.assign(new Error("uncertain"),{status:i?409:503}));
    await click;
    assert.equal(h.storage.size,i?0:1);
  }
});

test("a stale observation during a refresh needs a separate explicit check before recording",async()=>{
  const h=await panel(current);
  const click=h.submit();
  assert.equal(h.last().route,read);
  h.last().resolve(changed);
  await click;
  assert.deepEqual(h.requests.map(call=>call.route),[read,read]);
  assert.equal(h.button.textContent,"重新核验变更");
  assert.match(h.get("rule-check-note").textContent,/变更/);
});

const upgraded={...current,layers:{...current.layers,G3:{...report("stale"),observed_status:"pass"}}};
for(const [label,view] of [["首次核验 GDD",missing],["重新核验变更",changed],["重新核验变更",upgraded]]){
  test(label+" checks the latest observation first, records once and returns to refresh",async()=>{
    const h=await panel(view);
    assert.equal(h.button.textContent,label);
    const click=h.submit();
    assert.equal(h.last().route,read);
    h.last().resolve(view);
    await next();
    const check=h.last();
    assert.equal(check.route,write);
    assert.equal(check.body.source_id,source.id);
    assert.equal(check.body.base_revision,4);
    const receipt={...record("new"),project_id:"one",project_revision:4,source,operation_id:check.body.operation_id};
    check.resolve(receipt);
    await next();
    assert.equal(h.last().route,read);
    h.last().resolve({...current,history:[receipt,...view.history]});
    await click;
    assert.equal(h.button.textContent,"刷新核验回执");
    assert.deepEqual(h.requests.map(call=>call.route),[read,read,write,read]);
    assert.equal(h.storage.size,0);
  });
}

test("an arriving receipt, active automatic check or a returned passage never duplicates a receipt",async()=>{
  const h=await panel(missing);
  const click=h.submit();
  assert.equal(h.last().route,read);
  h.last().resolve(current);
  await click;
  assert.equal(h.button.textContent,"刷新核验回执");
  assert.equal(h.requests.length,2);
  for(const view of ["pending","running"].map(state=>({...missing,save_evidence:{jobs:[{kind:"layers",state}]}}))
    .concat({...changed,layers:{G1:{...report("stale"),observed_status:"pass",returned_passage_ids:["r"]}}})){
    const p=await panel(view);
    assert.equal(p.button.textContent,"刷新核验回执");
    const refresh=p.submit();
    assert.equal(p.last().route,read);
    p.last().resolve(view);
    await refresh;
    assert.equal(p.requests.length,2);
  }
});

test("failed read, switched source, historical GDD and empty selection cannot record checks",async()=>{
  const h=await panel(changed,[{id:"other",revision:2},source]);
  const click=h.submit();
  assert.equal(h.last().route,read);
  h.last().reject(new Error("read failed"));
  await click;
  assert.equal(h.get("rule-check-note").textContent,"read failed");
  const again=h.submit();
  h.last().resolve(changed);
  await again;
  assert.equal(h.button.textContent,"重新核验变更");
  const pending=h.submit();
  const old=h.last();
  const picker=h.get("rule-check-source");
  picker.value="other";
  picker.trigger("change");
  old.resolve(changed);
  await pending;
  assert.equal(h.last().body.source_id,"other");
  h.last().resolve({...current,source:{id:"other",revision:2}});
  await next();
  assert.equal(h.get("rule-checks").evidence.source.id,"other");
  assert.ok(h.requests.every(call=>call.route===read));
  for(const inputs of [[{...source,edit_blocked:true}],[]]){
    const p=await panel({...current,source:null,source_status:"historical"},inputs);
    assert.ok(p.button.disabled);
    await p.submit();
    assert.equal(p.requests.length,1);
  }
});


test("prior mechanics corrections resume at the next round or confirm a pinned exhausted receipt",async()=>{
  for(const [prior,reply,valid] of [[2,3,true],[2,1,false],[5,5,true],[5,6,false]]){
    const job={kind:"mechanics",state:"stale",source_id:"gdd",event_id:"old",version_id:"v",attempt:prior+1,
      can_correct:true,can_recheck:true,task_id:"original",operation_id:"op",generation:0,correction:prior,correction_limit:5};
    const view={...current,save_evidence:{jobs:[job]}};
    const h=await panel(view), controls=h.get("rule-checks");
    controls.askMechanics=()=>true;
    const request=controls.retryEvidence(job);
    await next();
    assert.equal(h.last().route,"/api/projects/execution/retry-evidence");
    const response=prior===5 ? {event_id:"old",exhausted:true,
      task:{task_id:"original",status:"invalid_result",run:{generation:0}}} :
      {task:{task_id:"new"},prior_task:"original"};
    h.last().resolve({...response,project_id:"one",correction:reply});
    if(!valid){await assert.rejects(request,/未确认/);continue;}
    await next();
    assert.equal(h.last().route,read);
    h.last().resolve(view);
    await request;
  }
});

test("pending extraction checks only the original operation without dispatch or retry",async()=>{
  const job={kind:"mechanics",state:"unknown",source_id:"gdd",event_id:"old",version_id:"v",attempt:7,
    task_id:"original",operation_id:"op",generation:0,diagnostic:"write_outcome_review"};
  const view={...current,save_evidence:{jobs:[job]}};
  const h=await panel(view), controls=h.get("rule-checks");
  await assert.rejects(controls.reconcileMechanics({...job,task_id:"other"}));
  const check=controls.reconcileMechanics(job);
  await assert.rejects(controls.reconcileMechanics(job));
  assert.equal(h.last().route,"/api/projects/execution/control");
  assert.equal(h.last().body.action,"reconcile");
  assert.equal(h.last().body.task_id,"original");
  h.last().resolve({project_id:"one",operation_id:"op",task_id:"original",run:{generation:0},status:"completed"});
  await next();
  assert.equal(h.last().route,read);
  h.last().resolve(current);
  assert.equal(await check,true);
  assert.deepEqual(h.requests.map(r=>r.route),[read,"/api/projects/execution/control",read]);
});
