"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const { harness, response, currentPassage, passage, text } = require("./handoff-browser-fixture.cjs");

test("late responses cannot paint a different project or override a newer refresh", async () => {
  const h = harness();
  const old = h.controller.update();
  h.change("two", "Clock", 3);
  const latest = h.controller.update();
  const correct = h.requests[1];
  assert.equal(correct.body.project_id, "two");
  correct.resolve(response(correct, { comparison: { ...response(correct).comparison, status: "selection_required",
    baseline: { project_revision: 3, creator: "Clock creator", confirmed_utc: "2026-12-10" } } }));
  await latest;
  h.requests[0].resolve(response(h.requests[0]));
  await old;
  assert.match(h.get("summary-last-h1").textContent, /Clock creator/);
  const first = h.get("handoff-refresh").trigger("click");
  const second = h.get("handoff-refresh").trigger("click");
  h.requests[3].resolve(response(h.requests[3]));
  await second;
  h.requests[2].reject(new Error("Earlier failure"));
  await first;
  assert.equal(h.get("handoff-review-note").textContent, "");
  assert.equal(h.get("summary-last-h1").textContent, "尚无 H1");
});

test("selected material renders as text and refuses mismatched project, workspace and evidence", async () => {
  const h = harness();
  const open = h.controller.update();
  h.requests[0].resolve(response(h.requests[0]));
  await open;
  h.get("handoff-source").value = "gdd";
  const selection = h.get("handoff-source").trigger("change");
  const query = h.requests[1];
  assert.equal(query.body.source_id, "gdd");
  const selected = response(query);
  const sha256 = "0".repeat(64);
  selected.comparison = {
    status: "changed", baseline: { project_revision: 3, source_revision: 2, creator: "Creator",
      confirmed_utc: "2026-12-10", confirmation_id: "synthetic" },
    documents: [{ name: "map.txt", before: { sha256 }, after: { sha256: "1".repeat(64) } }],
    locator_rebinds: [{ name: "notes.txt", before_document_id: "old", after_document_id: "new" }],
    sections: { selection: { before: ["Before"], after: ["After"] } },
  };
  query.resolve(selected);
  await selection;
  const output = h.get("handoff-review-output");
  const view = text(output);
  assert.match(view, /<script>do not run<\/script>/);
  assert.match(view, /材料变化 · map\.txt/);
  assert.match(view, /定位更新（内容相同） · notes\.txt/);
  assert.match(view, /Branch evidence is stale/);
  assert.match(view, /G1 G2 G3 G4/);
  assert.equal(h.storage.size, 1);

  for (const altered of [{ project_id: "two" }, { workspace_id: "other" }, { project_revision: 3 },
    { combination: { ...selected.combination, selection: { ...selected.combination.selection, mechanic_ids: ["extra"] } } }]) {
    const reload = h.get("handoff-refresh").trigger("click");
    h.requests.at(-1).resolve({ ...selected, ...altered });
    await reload;
    assert.match(h.get("handoff-review-note").textContent, /不匹配/);
    assert.equal(output.children.length, 0);
  }
  const reopen = h.bind().update();
  assert.equal(h.requests.at(-1).body.source_id, "gdd");
  h.requests.at(-1).resolve(selected);
  await reopen;
  assert.match(text(output), /Branch evidence is stale/);
});

test("a returned passage keeps its draft and replays the original request after an unmatched receipt", async () => {
  const h = harness();
  const view = await currentPassage(h);
  h.get("handoff-return-item").value = passage.item_id;
  h.get("handoff-return-item").trigger("change");
  h.get("handoff-return-reason").value = "Clarify the light cue.";
  h.get("handoff-return-reason").trigger("input");
  assert.match(text(h.get("handoff-return-excerpt")), /Use a torch/);

  const refresh = h.get("handoff-refresh").trigger("click");
  h.requests.at(-1).resolve(view);
  await refresh;
  assert.equal(h.get("handoff-return-reason").value, "Clarify the light cue.");
  assert.equal(h.get("handoff-return-item").value, passage.item_id);

  const post = h.get("handoff-return-form").trigger("submit");
  const original = h.requests.at(-1);
  assert.equal(original.route, "/api/projects/handoff/return");
  assert.equal(original.body.item_id, passage.item_id);
  assert.equal(original.body.review_id, view.review_id);
  const receipt = { ...original.body, workspace_id: "workspace-1", decision: "return", item: passage,
    person: "Creator", recorded_utc: "2026-12-10T12:00:00Z" };
  original.resolve({ ...receipt, item: { ...passage, passage: { ...passage.passage, column: 4 } } });
  await post;
  assert.match(h.get("handoff-return-note").textContent, /待核对/);
  assert.equal(h.get("handoff-return-retry").hidden, false);

  h.session.set("local01.session", "tab-one-authentication");
  const reopened = h.newTab().update();
  assert.equal(h.session.has("local01.session"), false);
  assert.equal(h.storage.has("local01.session"), false);
  assert.equal(h.requests.at(-1).body.source_id, "gdd");
  h.requests.at(-1).resolve({ ...view, review_id: "c".repeat(64), decisions: [receipt] });
  await reopened;
  const replay = h.get("handoff-return-retry").trigger("click");
  const repeat = h.requests.at(-1);
  assert.equal(JSON.stringify(repeat.body), JSON.stringify(original.body));
  repeat.resolve(receipt);
  await new Promise(setImmediate);
  assert.equal(h.requests.at(-1).route, "/api/projects/handoff/review");
  h.requests.at(-1).resolve({ ...view, review_id: "c".repeat(64), decisions: [receipt] });
  await replay;
  assert.equal(h.get("handoff-return-retry").hidden, true);
  assert.match(h.get("handoff-return-note").textContent, /退回已记录 · Creator/);
  assert.match(text(h.get("handoff-review-output")), /Clarify the light cue/);
});

test("decision conflict refreshes the review without sending a new decision or discarding the reason", async () => {
  const h = harness();
  const view = await currentPassage(h);
  h.get("handoff-return-item").value = passage.item_id;
  h.get("handoff-return-reason").value = "Explain the path.";
  const post = h.get("handoff-return-form").trigger("submit");
  h.requests.at(-1).reject(Object.assign(new Error("Current material changed"), { code: "review_changed" }));
  await new Promise(setImmediate);
  assert.equal(h.requests.at(-1).route, "/api/projects/handoff/review");
  h.requests.at(-1).resolve({ ...view, review_id: "c".repeat(64) });
  await post;
  assert.equal(h.requests.filter(item => item.route.endsWith("/return")).length, 1);
  assert.equal(h.get("handoff-return-reason").value, "Explain the path.");
  assert.match(h.get("handoff-return-note").textContent, /Current material changed/);
});

test("a late return receipt cannot populate a different project's review or feedback", async () => {
  const h = harness();
  await currentPassage(h);
  h.get("handoff-return-item").value = passage.item_id;
  h.get("handoff-return-reason").value = "Resolve Harbor's location.";
  const post = h.get("handoff-return-form").trigger("submit");
  const original = h.requests.at(-1);
  h.change("two", "Clock", 4);
  const open = h.controller.update();
  h.requests.at(-1).resolve(response(h.requests.at(-1)));
  await open;
  original.resolve({ ...original.body, workspace_id: "workspace-1", decision: "return", item: passage,
    person: "Creator", recorded_utc: "2026-12-10T12:00:00Z" });
  await post;
  assert.equal(h.get("handoff-return-note").textContent, "");
  assert.equal(h.get("handoff-return-pending").hidden, true);
  assert.equal(h.requests.at(-1).body.project_id, "two");
  assert.doesNotMatch(text(h.get("handoff-review-output")), /Resolve Harbor/);
});

test("only eligible items can be deferred and a lost receipt is matched against all observation fields", async () => {
  const h = harness();
  const direction = { kind: "direction", label: "interaction", item_id: "d".repeat(64) };
  const observation = "Review secondary prompts.";
  const view = await currentPassage(h, { review_items: [passage, direction], defer_targets: [direction.item_id] });
  const input = h.get("handoff-defer-item");
  assert.deepEqual(input.children.map(option => option.value), ["", direction.item_id]);
  const report = h.get("handoff-review-output");
  assert.match(text(report), /Branch evidence is stale/);
  const form = h.get("handoff-defer-form");
  input.value = direction.item_id;
  h.get("handoff-defer-observation").value = observation;
  h.get("handoff-defer-owner").value = "Design";
  h.get("handoff-defer-next-verification").value = "Check the revised prompt in the mock-up.";
  h.get("handoff-defer-reason").value = "Secondary copy.";
  const sent = form.trigger("submit");
  const request = h.requests.at(-1);
  assert.equal(request.route, "/api/projects/handoff/defer");
  assert.equal(request.body.item_id, direction.item_id);
  assert.equal(request.body.review_id, view.review_id);
  assert.equal(request.body.next_verification, "Check the revised prompt in the mock-up.");
  request.reject(new Error("Connection closed before the receipt"));
  await sent;
  assert.match(h.get("handoff-defer-pending").textContent, /Design/);
  assert.match(h.get("handoff-defer-pending").textContent, /Check the revised prompt/);
  const receipt = { ...request.body, workspace_id: "workspace-1", decision: "defer", target: direction,
    item: { item_id: "e".repeat(64), kind: "observation", label: observation },
    person: "Creator", recorded_utc: "2026-12-10T12:00:00Z" };
  const retry = h.get("handoff-defer-retry");
  const rejected = retry.trigger("click");
  assert.equal(JSON.stringify(h.requests.at(-1).body), JSON.stringify(request.body));
  h.requests.at(-1).resolve({ ...receipt, next_verification: "Incorrect" });
  await rejected;
  assert.equal(retry.hidden, false);
  assert.match(h.get("handoff-defer-note").textContent, /待核对/);

  const recovered = retry.trigger("click");
  assert.equal(JSON.stringify(h.requests.at(-1).body), JSON.stringify(request.body));
  h.requests.at(-1).resolve(receipt);
  await new Promise(setImmediate);
  h.requests.at(-1).resolve({ ...view, review_id: "c".repeat(64), decisions: [receipt] });
  await recovered;
  assert.equal(retry.hidden, true);
  assert.match(h.get("handoff-defer-note").textContent, /延期已记录 · Creator/);
  assert.match(text(report), /负责人 · Design/);
  assert.match(text(report), /Branch evidence is stale/);
});

test("an independent non-core observation sends no target when none are eligible", async () => {
  const h = harness();
  const view = await currentPassage(h, { defer_targets: [] });
  assert.equal(h.get("handoff-defer-item").disabled, true);
  assert.equal(h.get("handoff-defer-form").hidden, false);
  h.get("handoff-defer-observation").value = "Follow up on secondary copy.";
  h.get("handoff-defer-owner").value = "Design";
  h.get("handoff-defer-next-verification").value = "Read the revised copy.";
  h.get("handoff-defer-reason").value = "No impact on core flow.";
  const post = h.get("handoff-defer-form").trigger("submit");
  const request = h.requests.at(-1);
  assert.equal("item_id" in request.body, false);
  const receipt = { ...request.body, workspace_id: "workspace-1", decision: "defer",
    target: { kind: "portfolio", label: "Selected design", item_id: "f".repeat(64) },
    item: { kind: "observation", label: request.body.observation, item_id: "e".repeat(64) },
    person: "Creator", recorded_utc: "2026-12-10T12:00:00Z" };
  request.resolve({ ...receipt, target: { ...receipt.target, item_id: "1".repeat(64) } });
  await post;
  assert.match(h.get("handoff-defer-note").textContent, /回执与原请求不匹配/);
  const recheck = h.get("handoff-defer-retry").trigger("click");
  assert.equal(JSON.stringify(h.requests.at(-1).body), JSON.stringify(request.body));
  h.requests.at(-1).resolve(receipt);
  await new Promise(setImmediate);
  h.requests.at(-1).resolve({ ...view, review_id: "c".repeat(64), decisions: [receipt] });
  await recheck;
  assert.match(text(h.get("handoff-review-output")), /独立非核心观察/);
});
