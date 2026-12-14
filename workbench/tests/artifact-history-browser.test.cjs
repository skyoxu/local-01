"use strict";

// Shared task and chat views for evidence from the GDS history route (AD-6, ADR-0031).
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element, text } = require("./handoff-browser-fixture.cjs");

const view = vm.createContext({});
vm.runInContext(readFileSync(path.join(__dirname, "../web/gds.js"), "utf8"), view);
const document = { createElement: tag => new Element(tag) };
const owner = { workspace_id: "w", project_id: "p", task_id: "task" };

function render(publication, chat, override = {}) {
  const verified = { publication, citations: ["https://example.com/source"], records: [] };
  const artifact = { ...owner, publication, name: "gdd.md", base_revision: 3, markdown: "Original text", ...override };
  return view.executionResultRows(document, { history: [verified], artifacts: [artifact] }, owner, chat).map(text).join(" ");
}

test("task history and chat retain unverified text, explain how to check it and distinguish late results", () => {
  for (const chat of [false, true]) {
    const unverified = render("unverified", chat);
    assert.match(unverified, /待核对/);
    assert.match(unverified, /摘要.*原件/);
    assert.match(unverified, /Original text/);
    assert.doesNotMatch(unverified, /example\.com|迟到候选/);
    assert.match(render("late", chat), /迟到候选/);
    assert.doesNotMatch(render("current", chat), /待核对|迟到候选/);
    assert.throws(() => render("current", chat, { task_id: "other" }));
  }
  assert.match(render("current", true), /example\.com/);
  const missing = { history: [{ records: [{}], publication: "unverified" }] };
  assert.match(view.executionResultRows(document, missing, owner, false).map(text).join(" "), /待核对/);
});

test("UX preview requires both members of the original verified publication on each open", () => {
  const scope = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/pillars.js"), "utf8"), scope);
  const artifacts = ["DESIGN.md", "EXPERIENCE.md"].map(name => ({ name, id: name, sha256: name, revision: 1 }));
  const pair = { operation_id: "first", artifacts };
  const files = artifacts.map(a => ({ ...a, operation_id: "first", base_revision: 1, publication: "current" }));
  const valid = { publication: "current" };
  assert.ok(scope.matchesUxPair(pair, valid, files));
  assert.ok(!scope.matchesUxPair(pair, { publication: "unverified" }, files));
  assert.ok(!scope.matchesUxPair(pair, valid, files.slice(0, 1)));
  for (const change of [{ operation_id: "other" }, { publication: "unverified" }, { sha256: "changed" }]) {
    assert.ok(!scope.matchesUxPair(pair, valid, [files[0], { ...files[1], ...change }]));
  }
});
