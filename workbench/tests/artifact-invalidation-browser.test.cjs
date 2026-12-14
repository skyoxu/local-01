"use strict";

// AD-6, ADR-0031. Exercise browser controllers across imports, option generations and task events.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

test("the active selection invalidates on a generation, an import and a completed GDS publication", () => {
  const events = [];
  const context = vm.createContext({ CustomEvent: class { constructor(type) { this.type = type; } } });
  vm.runInContext(readFileSync(path.join(__dirname, "../web/execution.js"), "utf8"), context);
  const invalidate = context.artifactInvalidation({dispatchEvent:event=>events.push(event.type)});
  const state = { research: { generation: 1 }, narrative: { generation: 1 } };
  const tick = (revision=0, published=false, selection=1) => invalidate(selection, revision, state, published);
  tick();
  tick();
  assert.equal(events.length, 0);
  state.research.generation++;
  tick();
  state.narrative.generation++;
  tick();
  tick(1);
  tick(1);
  tick(1,true);
  tick(0,false,2);
  assert.deepEqual(events,Array(4).fill("local01-artifacts"));
  invalidate(2,0,state,false,[{ id:"old" }]);
  invalidate(2,0,state,false,[{ id:"old" }]);
  invalidate(2,0,state,false,[]);
  assert.deepEqual(events,Array(6).fill("local01-artifacts"));
});
