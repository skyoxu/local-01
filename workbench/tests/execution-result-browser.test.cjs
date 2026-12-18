"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element, text } = require("./handoff-browser-fixture.cjs");

test("the workbench serves the recovery controls before building the task history", () => {
  const read = name => readFileSync(path.join(__dirname, "../", name), "utf8");
  assert.match(read("browser.py"), /"\/execution-controls\.js":/);
  const page = read("web/index.html");
  assert.ok(page.includes('/execution-controls.js"') &&
    page.indexOf('/execution-controls.js"') < page.indexOf('/execution-history.js"'));
  assert.match(read("web/execution-history.js"), /bindExecutionResultRecovery\(document, api, current/);
});

function setup(assessment) {
  const document = {
    getElementById: id=>id==="rule-checks" ? assessment : undefined,
    createElement(tag) {
      const node = new Element(tag);
      node.setAttribute = () => {};
      return node;
    },
  };
  const context = vm.createContext({ executionScope: ({ name, projectId }) => ({ name, project_id: projectId }) });
  vm.runInContext(readFileSync(path.join(__dirname, "../web/execution-controls.js"), "utf8"), context);
  const attempt = {
    workspace_id: "workspace", project_id: "project", task_id: "task",
    operation_id: "original", base_revision: 3, executor: "opencode",
    session_id: "exact-session", updated_utc: "2026-12-10T01:00:00Z",
    status: "paused", diagnostic: "outcome_unknown",
    run: { generation: 2, dispatch_state: "uncertain", process_state: "exited" },
  };
  const request = { workspaceId: "workspace", projectId: "project", name: "Harbor", tasks: new Map([["task", attempt]]) };
  const sent = [];
  const api = (route, body) => new Promise(resolve => sent.push({ route, body: { ...body }, resolve }));
  const view = context.bindExecutionResultRecovery(document, api, request, () => true, () => view.update(request.tasks.get("task")));
  view.update(attempt);
  const [button, note, difference] = view.panel.children;
  return { request, attempt, view, sent, button, note, difference };
}

test("an unsent mechanism retry uses the shared lock and confirmation, unlike a receipt read",async()=>{
  let busy=true,accept=false,dispatches=0;
  const h=setup({
    assessmentBusy:()=>busy,
    confirmMechanics:async()=>accept,
    runMechanics:(request,source,send)=>{assert.equal(source,"draft");dispatches++;return send()},
  });
  const task={...h.attempt,mechanics:{source_id:"draft"},diagnostic:"dispatch_not_sent",
    run:{...h.attempt.run,dispatch_state:"not_sent"}};
  h.request.tasks.set("task",task);
  h.view.update(task);
  assert.equal(h.button.disabled,true);
  busy=false;
  h.view.update(task);
  assert.equal(h.button.disabled,false);
  await h.button.trigger("click");
  assert.equal(dispatches,0);
  accept=true;
  const pending=h.button.trigger("click");
  await new Promise(setImmediate);
  assert.equal(dispatches,1);
  assert.equal(h.sent[0].body.action,"retry_unsent");
  h.sent[0].resolve(task);
  await pending;
});

test("a paused uncertain result uses the original recovery control once and shows receipt completion", async () => {
  const h = setup();
  const waiting = h.button.trigger("click");
  await h.button.trigger("click");
  assert.equal(h.sent.length, 1);
  assert.equal(h.sent[0].route, "/api/projects/execution/control");
  assert.deepEqual(h.sent[0].body, {
    name: "Harbor", project_id: "project", task_id: "task", operation_id: "original", generation: 2, action: "reconcile",
  });
  h.sent[0].resolve({ ...h.attempt, status: "completed", diagnostic: null, updated_utc: "2026-12-10T01:01:00Z" });
  await waiting;
  assert.match(h.note.textContent, /原任务回执已恢复/);
  assert.equal(h.button.hidden, true);
  assert.equal(h.request.tasks.get("task").status, "completed");
});

test("an OpenCode task blocked before dispatch can retry only the exact operation after login", async () => {
  const h = setup();
  const paused = { ...h.attempt, diagnostic: "opencode_chat_login_required",
    run: { ...h.attempt.run, dispatch_state: "not_sent" } };
  h.request.tasks.set("task", paused);
  h.view.update(paused);
  assert.equal(h.button.textContent, "登录后重试原任务");
  const waiting = h.button.trigger("click");
  assert.equal(h.sent[0].body.action, "retry_unsent");
  assert.equal(h.sent[0].body.operation_id, paused.operation_id);
  assert.equal(h.sent[0].body.generation, paused.run.generation);
  h.sent[0].resolve({ ...paused, status: "queued", diagnostic: null,
    run: { ...paused.run, generation: 3 }, updated_utc: "2026-12-10T01:01:00Z" });
  await waiting;
  assert.equal(h.request.tasks.get("task").run.generation, 3);
  assert.equal(h.note.textContent, "原任务已重新排队。");
  assert.equal(h.button.hidden, true);
});

test("unsent first research can retry only the original operation without a native session", async () => {
  for (const diagnostic of ["opencode_research_login_required", "opencode_research_model_unavailable"]) {
    const h = setup();
    const task = { ...h.attempt, session_id: null, status: "retryable", diagnostic,
      gds: { workflow_id: "gds-domain-research" }, run: { generation: 0, dispatch_state: "not_sent" } };
    h.request.tasks.set("task", task);
    h.view.update({ ...task, run: { ...task.run, dispatch_state: "uncertain" } });
    assert.equal(h.button.hidden, true);
    h.view.update(task);
    assert.equal(h.button.hidden, false);
    assert.match(h.button.textContent, /重试原任务/);
    const pending = h.button.trigger("click");
    assert.equal(h.sent[0].body.operation_id, "original");
    assert.equal(h.sent[0].body.generation, 0);
    h.sent[0].resolve({ ...task, status: "queued", run: { ...task.run, generation: 1 } });
    await pending;
    assert.equal(h.button.hidden, true);
  }
});

test("a stopped task distinguishes explicit unsent retry from uncertain readback", () => {
  const h = setup();
  const stopped = { ...h.attempt, diagnostic: "stopped_outcome_unknown" };
  h.view.update(stopped);
  assert.equal(h.button.hidden, false);
  assert.equal(h.button.textContent, "核对原结果");
  h.view.update({ ...stopped, diagnostic: "dispatch_not_sent", run: { ...stopped.run, dispatch_state: "not_sent" } });
  assert.equal(h.button.hidden, false);
  assert.equal(h.button.textContent, "重试原任务");
  h.view.update({ ...stopped, diagnostic: "dispatch_not_sent" });
  assert.equal(h.button.hidden, true);
  assert.equal(h.sent.length, 0);
});

test("sent OpenCode verification pauses offer readback only", async () => {
  for (const diagnostic of ["executor_contract_unverified", "opencode_native_skill_unverified"]) {
    const h = setup();
    const paused = {...h.attempt, role:"project-chat", diagnostic};
    h.request.tasks.set("task", paused);
    h.view.update({...paused, run:{generation:2, dispatch_state:"not_sent"}});
    assert.equal(h.button.hidden, true);
    h.view.update({...paused, executor:"codex"});
    assert.equal(h.button.hidden, true);
    h.view.update(paused);
    assert.equal(h.button.hidden, false);
    assert.equal(h.button.textContent, "核对原结果");
    assert.equal(h.view.panel.children[3].hidden, true);
    const check = h.button.trigger("click");
    assert.equal(h.sent[0].body.action, "reconcile");
    assert.equal(h.sent[0].body.operation_id, "original");
    h.sent[0].resolve(paused);
    await check;
    assert.equal(h.sent.length, 1);
  }
});

test("an unverified write shows the reason and both summaries", async () => {
  const h = setup();
  const waiting = h.button.trigger("click");
  h.sent[0].resolve({
    ...h.attempt, diagnostic: "write_outcome_review", updated_utc: "2026-12-10T01:01:00Z",
    write_review: { target: "original.result.json", reason: "target_changed",
      expected: { bytes: 130, sha256: "a".repeat(64) }, observed: { bytes: 53, sha256: "b".repeat(64) } },
  });
  await waiting;
  assert.match(text(h.difference), /原因 .*target_changed/);
  assert.match(text(h.difference), /期望摘要 130 字节/);
  assert.match(text(h.difference), /观察摘要 53 字节/);
  assert.equal(h.request.tasks.get("task").status, "paused");
});

test("a late recovery receipt does not overwrite a different observed attempt", async () => {
  const h = setup();
  const waiting = h.button.trigger("click");
  const next = { ...h.attempt, operation_id: "newer", run: { ...h.attempt.run, generation: 3 } };
  h.request.tasks.set("task", next);
  h.view.update(next);
  h.sent[0].resolve({ ...h.attempt, status: "completed", updated_utc: "2026-12-10T01:01:00Z" });
  await waiting;
  assert.equal(h.request.tasks.get("task"), next);
  assert.doesNotMatch(h.note.textContent, /原任务回执已恢复/);
});

test("no later timestamp can undo a completed CLI receipt for this operation", async () => {
  const h = setup();
  const waiting = h.button.trigger("click");
  const completed = {...h.attempt, status:"completed", updated_utc:"2026-12-10T01:02:00Z"};
  h.request.tasks.set("task", completed);
  h.view.update(completed);
  h.sent[0].resolve({...h.attempt, updated_utc:"2026-12-10T01:03:00Z"});
  await waiting;
  assert.equal(h.request.tasks.get("task"), completed);
  assert.equal(h.button.hidden, true);
});

test("recovery rejects another native identity or directory before replacing the card", async () => {
  for (const key of ["workspace_id", "project_id", "session_id", "directory", "executor", "base_revision", "role"]) {
    const h = setup();
    const waiting = h.button.trigger("click");
    h.sent[0].resolve({...h.attempt, [key]:"changed", status:"completed", updated_utc:"2026-12-10T01:01:00Z"});
    await waiting;
    assert.equal(h.request.tasks.get("task"), h.attempt, key);
    assert.match(h.note.textContent, /不匹配/);
  }
});

test("changed chat context offers exact retry or cancellation only while verified unsent", async () => {
  const h = setup();
  const cancel = h.view.panel.children[3];
  const changed = { ...h.attempt, role: "project-chat", diagnostic: "chat_context_changed", session_id: null };
  h.view.update(changed);
  assert.equal(cancel.hidden, true);
  assert.equal(h.button.hidden, true);
  await cancel.trigger("click");
  assert.equal(h.sent.length, 0);
  const task = { ...changed, run: { generation: 2, dispatch_state: "not_sent" } };
  h.request.tasks.set("task", task);
  h.view.update(task);
  assert.equal(cancel.hidden, false);
  assert.equal(h.button.textContent, "核对并重试原消息");
  const pending = cancel.trigger("click");
  await h.button.trigger("click");
  assert.equal(h.sent.length, 1);
  assert.deepEqual(h.sent[0].body, { name: "Harbor", project_id: "project", task_id: "task",
    operation_id: "original", generation: 2, action: "cancel_unsent" });
  h.sent[0].resolve({ ...task, status: "cancelled", diagnostic: "unsent_cancelled" });
  await pending;
  assert.equal(cancel.hidden, true);
  assert.equal(h.button.hidden, true);
  assert.equal(h.request.tasks.get("task").status, "cancelled");
});

test("unsent write review checks first, then offers an explicit retry", async () => {
  const h = setup();
  const task = {...h.attempt, role:"project-chat", diagnostic:"write_outcome_review",
    run:{generation:0, dispatch_state:"not_sent"}, write_review:{reason:"input_mismatch"}};
  h.request.tasks.set("task", task);
  h.view.update(task);
  const cancel = h.view.panel.children[3];
  assert.equal(h.button.hidden, false);
  assert.equal(h.button.textContent, "核对原结果");
  assert.equal(cancel.hidden, true);
  const check = h.button.trigger("click");
  assert.equal(h.sent[0].body.action, "reconcile");
  h.sent[0].resolve({...task, diagnostic:"dispatch_not_sent", write_review:undefined});
  await check;
  assert.equal(h.sent.length, 1);
  assert.equal(h.button.textContent, "重试原任务");
  assert.equal(cancel.hidden, false);
  assert.match(h.note.textContent, /未发送/);
  h.view.update({...task, diagnostic:"dispatch_not_sent", replacement:{initial_retry:true}});
  assert.equal(cancel.hidden, true);
});

test("replacement controls follow the service's first-send ownership", () => {
  const h = setup();
  const task = {...h.attempt, role:"project-chat", diagnostic:"dispatch_not_sent",
    run:{generation:0, dispatch_state:"not_sent"}, replacement:{initial_retry:false}};
  h.view.update(task);
  assert.equal(h.button.hidden, true);
  h.view.update({...task, replacement:{initial_retry:true}});
  assert.equal(h.button.hidden, false);
  assert.equal(h.view.panel.children[3].hidden, true);
  assert.equal(h.button.textContent, "重试原任务");
  for (const diagnostic of ["dispatch_not_sent", "chat_context_changed"]) {
    h.view.update({...task, diagnostic, replacement:{initial_retry:true}});
    assert.equal(h.view.panel.children[3].hidden, true);
    h.view.update({...task, diagnostic, operation_id:"later", replacement:{reopenable:false}});
    assert.equal(h.view.panel.children[3].hidden, false);
  }
});

test("only a bound legacy OpenCode lookup with proof of no dispatch offers retry", () => {
  const h = setup();
  const prior = {...h.attempt, role:"project-chat", run:{generation:2, dispatch_state:"not_sent"}};
  h.view.update({...prior, session_id:null});
  assert.equal(h.button.hidden, true);
  h.view.update({...prior, executor:"codex"});
  assert.equal(h.button.hidden, true);
  h.view.update(prior);
  assert.equal(h.button.hidden, false);
  assert.equal(h.button.textContent, "重试原任务");
  assert.equal(h.view.panel.children[3].hidden, true);
  h.view.update(h.attempt);
  assert.equal(h.button.textContent, "核对原结果");
});
