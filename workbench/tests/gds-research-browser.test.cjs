// Covers the Local 01 execution feedback contract (AD-3, ADR-0031).
"use strict";

const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element } = require("./handoff-browser-fixture.cjs");

function setup(executor, workflow, supportsOpenCodeResearch = false) {
  const note = new Element("p");
  const input = new Element("textarea");
  const form = new Element("form");
  const submit = new Element("button");
  form.append(submit);
  form.reset = () => { input.value = ""; };
  const mockControls = () => ({ update() {}, reset() {}, render() {} });
  const gds = { ...mockControls(), supportsOpenCodeResearch: () => supportsOpenCodeResearch,
    request: () => ({ workflow_id: workflow, base_revision: 0, adapted: true }) };
  const project = { id: "project", name: "Harbor", revision: 0, options: { executor } };
  const getElementById = id => ({ "execution-form": form, "execution-prompt": input, "execution-note": note })[id];
  const sent = [];
  const api = async (route, body) => {
    sent.push({ route, body });
    return { project_id: project.id, task_id: "test-task" };
  };
  const held = new Map();
  const context = vm.createContext({
    api, gds, project, document: { getElementById }, crypto, TextEncoder, clearTimeout,
    sessionStorage: { getItem: key => held.get(key) ?? null, setItem: (key, value) => held.set(key, value),
      removeItem: key => held.delete(key) },
    bindExecutionHistory: mockControls,
    bindMechanicsControls: mockControls,
    bindPillarControls: mockControls,
    bindDesignPortfolio: mockControls,
    bindRuleChecks: mockControls,
    loadExecutionSnapshot: () => new Promise(() => {}),
  });
  for (const file of ["gds.js", "execution-controls.js", "execution.js"]) {
    vm.runInContext(readFileSync(path.join(__dirname, "../web", file), "utf8"), context);
  }
  vm.runInContext("bindTasks(document, api, () => project, () => 1, gds).update()", context);
  input.value = "Synthetic topic";
  return { note, input, form, submit, sent };
}

test("OpenCode research shows the restriction beside the submit button and preserves the topic", async () => {
  const page = setup("opencode", "gds-domain-research");
  await page.form.trigger("submit");
  assert.equal(page.sent.length, 0);
  assert.equal(page.note.hidden, false);
  assert.match(page.note.textContent, /OpenCode.*Codex/);
  assert.equal(page.input.value, "Synthetic topic");
  assert.equal(page.submit.disabled, false);
});

test("Codex research and other OpenCode workflows keep the normal submission path", async () => {
  for (const [executor, workflow] of [["codex", "gds-domain-research"], ["opencode", "gds-gdd"]]) {
    const page = setup(executor, workflow);
    await page.form.trigger("submit");
    assert.equal(page.sent.length, 1);
    assert.equal(page.sent[0].route, "/api/projects/execution/gds-adapter");
    assert.equal(page.sent[0].body.workflow_id, workflow);
    assert.equal(page.sent[0].body.prompt, "Synthetic topic");
  }
});

test("OpenCode submits the same research workflow when the server advertises support", async () => {
  const page = setup("opencode", "gds-domain-research", true);
  await page.form.trigger("submit");
  assert.equal(page.sent.length, 1);
  assert.equal(page.sent[0].route, "/api/projects/execution/gds-adapter");
  assert.equal(page.sent[0].body.workflow_id, "gds-domain-research");
  assert.equal(page.sent[0].body.prompt, "Synthetic topic");
});
