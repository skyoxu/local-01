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
