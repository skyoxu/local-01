"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element } = require("./handoff-browser-fixture.cjs");

test("the reply details render literal accumulated text with a generation-specific identity", () => {
  const document = { createElement(tag) {
    const node = new Element(tag);
    node.textContent = "";
    return node;
  } };
  const context = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/execution-controls.js"), "utf8"), context);
  const answer = context.makeExecutionAnswer(document);
  const [, body] = answer.details.children;
  assert.equal(answer.details.hidden, true);

  answer.update({ text: "<b>reply" });
  assert.equal(answer.details.hidden, false);
  assert.equal(answer.engaged(), true);
  assert.equal(body.textContent, "<b>reply");
  answer.details.open = false;
  answer.update({ text: "<b>reply</b>" });
  assert.equal(answer.details.open, false);
  assert.equal(body.textContent, "<b>reply</b>");
  assert.equal(body.children.length, 0);

  answer.update(undefined);
  assert.equal(answer.details.hidden, true);
  assert.equal(body.textContent, "");
  assert.notEqual(context.executionAnswerKey("task", "operation", 1), context.executionAnswerKey("task", "operation", 2));
});
