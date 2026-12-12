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

function setup() {
  const document = {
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

test("a paused uncertain result uses the original recovery control once and shows receipt completion", async () => {
  const h = setup();
  const waiting = h.button.trigger("click");
  await h.button.trigger("click");
  assert.equal(h.sent.length, 1);
  assert.equal(h.sent[0].route, "/api/projects/execution/control");
  assert.deepEqual(h.sent[0].body, {
    name: "Harbor", project_id: "project", task_id: "task", operation_id: "original", generation: 2, action: "recover",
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
  assert.equal(h.sent[0].body.operation_id, paused.operation_id);
  assert.equal(h.sent[0].body.generation, paused.run.generation);
  h.sent[0].resolve({ ...paused, status: "queued", diagnostic: null,
    run: { ...paused.run, generation: 3 }, updated_utc: "2026-12-10T01:01:00Z" });
  await waiting;
  assert.equal(h.request.tasks.get("task").run.generation, 3);
  assert.equal(h.note.textContent, "原任务已重新排队。");
  assert.equal(h.button.hidden, true);
});

test("a stopped task only offers result verification when dispatch is uncertain", () => {
  const h = setup();
  const stopped = { ...h.attempt, diagnostic: "stopped_outcome_unknown" };
  h.view.update(stopped);
  assert.equal(h.button.hidden, false);
  h.view.update({ ...stopped, diagnostic: "dispatch_not_sent", run: { ...stopped.run, dispatch_state: "not_sent" } });
  assert.equal(h.button.hidden, true);
  assert.equal(h.sent.length, 0);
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
