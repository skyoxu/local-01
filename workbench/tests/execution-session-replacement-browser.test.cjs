"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element } = require("./handoff-browser-fixture.cjs");

function setup() {
  const document = { createElement(tag) {
    const node = new Element(tag);
    node.setAttribute = () => {};
    return node;
  } };
  const request = { name: "Harbor", projectId: "project", workspaceId: "workspace" };
  const scope = { project_id: request.projectId, workspace_id: request.workspaceId };
  const storage = new Map();
  let sequence = 0;
  const context = vm.createContext({ crypto: { randomUUID: () => "replacement-" + ++sequence },
    sessionStorage: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key) } });
  for (const name of ["execution-cursors.js", "execution-session-history.js"]) {
    vm.runInContext(readFileSync(path.join(__dirname, "../web", name), "utf8"), context);
  }
  const sent = [];
  const api = (route, body) => new Promise((resolve, reject) => sent.push({ route, body: { ...body }, resolve, reject }));
  const proof = { original_task_id: "original", operation_id: "gap", original_session_id: "original-native",
    reason: "opencode_history_missing", reopenable: true };
  const task = { ...scope, task_id: "previous-child", status: "unavailable", executor: "opencode",
    operation_id: "previous-operation", run: { generation: 3, dispatch_state: "not_sent" }, replacement: proof };
  const view = context.makeExecutionSessionHistory(document, api, request, () => true);
  const [, , , action, message] = view.panel.children;
  return { view, action, message, task, scope, proof, sent, storage };
}

test("confirmed unsent replacement retries the original association with the exact observed generation", async () => {
  const h = setup();
  h.view.update(h.task);
  assert.equal(h.action.hidden, false);
  const lost = h.action.trigger("click");
  await h.action.trigger("click");
  assert.equal(h.sent.length, 1);
  assert.equal(h.sent[0].route, "/api/projects/execution/replace-session");
  assert.deepEqual(h.sent[0].body, {
    name: "Harbor", project_id: "project", task_id: "original", operation_id: "gap", session_id: "original-native",
    previous_replacement_id: "previous-operation", generation: 3, replacement_id: "replacement-1",
  });
  h.sent[0].reject(new TypeError("response lost"));
  await lost;
  const retry = h.action.trigger("click");
  assert.deepEqual(h.sent[1].body, h.sent[0].body);
  h.sent[1].resolve({ ...h.scope, task_id: "replacement-task", operation_id: "replacement-1", replacement: h.proof });
  await retry;
  assert.equal(h.action.hidden, true);
  assert.match(h.message.textContent, /replacement-task/);
  assert.equal(h.storage.size, 0);
});

test("the action ignores foreign, uncertain and superseded replacements", async () => {
  const h = setup();
  for (const task of [
    { ...h.task, project_id: "other" },
    { ...h.task, run: { generation: 3, dispatch_state: "uncertain" } },
    { ...h.task, replacement: { ...h.proof, reopenable: false } },
  ]) {
    h.view.update(task);
    assert.equal(h.action.hidden, true);
    await h.action.trigger("click");
  }
  assert.equal(h.sent.length, 0);
  h.view.update(h.task);
  const pending = h.action.trigger("click");
  h.view.update({ ...h.task, replacement: { ...h.proof, reopenable: false } });
  h.sent[0].reject(new TypeError("response already superseded by the event stream"));
  await pending;
  assert.equal(h.action.hidden, true);
  assert.equal(h.message.textContent, "");
});
