"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

function workbenchFetch(fetch) {
  const context = vm.createContext({ fetch });
  const script = readFileSync(join(__dirname, "../web/workspace-request.js"), "utf8");
  vm.runInContext(script, context);
  return vm.runInContext('bindWorkbenchRequest("paired-fixture")', context);
}

test("paired JSON requests preserve GET, POST, no-store, authorization, and cancellation", async () => {
  const calls = [];
  const api = workbenchFetch(async (...args) => {
    calls.push(args);
    return { ok: true, json: async () => ({ status: "ok" }) };
  });
  const { signal } = new AbortController();
  assert.deepEqual(await api("/api/browser/identity"), { status: "ok" });
  assert.deepEqual(await api("/api/projects/handoff/review", { project_id: "fixture" }, { signal }), { status: "ok" });
  assert.equal(calls[0][0], "/api/browser/identity");
  assert.equal(calls[0][1].method, undefined);
  assert.equal(calls[0][1].body, undefined);
  assert.deepEqual({ ...calls[0][1].headers }, { Authorization: "Local01Browser paired-fixture" });
  assert.equal(calls[1][0], "/api/projects/handoff/review");
  assert.equal(calls[1][1].method, "POST");
  assert.equal(calls[1][1].body, '{"project_id":"fixture"}');
  assert.deepEqual({ ...calls[1][1].headers }, {
    Authorization: "Local01Browser paired-fixture", "Content-Type": "application/json",
  });
  assert.equal(calls[1][1].cache, "no-store");
  assert.equal(calls[1][1].signal, signal);
});

test("raw responses preserve success bytes while error JSON keeps authenticated details", async () => {
  const response = { ok: true, json: () => assert.fail("Parsed a binary success as JSON") };
  const api = workbenchFetch(async () => response);
  assert.equal(await api("/api/projects/handoff/export", {}, { raw: true }), response);
  const details = { status: "review_required", changes: "paired fixture" };
  const failure = workbenchFetch(async () => ({ ok: false, status: 409,
    json: async () => ({ error: { code: "review_changed", message: "Review changed", details } }) }));
  await assert.rejects(failure("/api/projects/handoff/export", {}, { raw: true }), error =>
    error.message === "Review changed" && error.code === "review_changed" && error.status === 409 && error.details === details);
});

test("browser requests cannot send the paired session to another origin or follow redirects", async () => {
  const api = workbenchFetch(async (_url, options) => {
    assert.equal(options.redirect, "error");
    assert.equal(options.mode, "same-origin");
    return { ok: true, json: async () => ({}) };
  });
  for (const route of ["https://example.invalid/api/projects", "//example.invalid", "/api/../other", "/api/files?path=x"]) {
    await assert.rejects(api(route), /仅允许/);
  }
  await api("/api/projects");
  const denied = workbenchFetch(async () => ({ ok: false, status: 403,
    json: async () => ({ error: { code: "restricted_request" } }) }));
  await assert.rejects(denied("/api/projects/chat/send", {}), e => e.status === 403 && e.message.includes("未发送给模型"));
});
