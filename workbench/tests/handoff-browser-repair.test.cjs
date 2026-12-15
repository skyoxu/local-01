"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { harness, response, currentPassage, passage, text, Element } = require("./handoff-browser-fixture.cjs");

test("open same-head reviews refresh without replacing unchanged controls or losing a draft", async () => {
  const h = harness();
  const initial = await currentPassage(h);
  const ready = { ...initial, review_id: "d".repeat(64),
    combination: { ...initial.combination, ready_for_review: true, blockers: [] } };
  const open = h.get("handoff-review");
  open.open = true;
  const read = open.trigger("toggle");
  h.requests.at(-1).resolve(ready);
  await read;
  const output = h.get("handoff-review-output");
  const picker = h.get("handoff-return-item");
  const reason = h.get("handoff-return-reason");
  picker.value = passage.item_id;
  picker.trigger("change");
  reason.value = "Keep this draft";
  reason.trigger("input");
  const oldNodes = output.children;
  const oldItems = picker.children;
  const count = h.requests.length;
  h.advance(4999);
  h.controller.update();
  assert.equal(h.requests.length, count);
  h.advance(1);
  const identical = h.controller.update();
  h.controller.update();
  assert.equal(h.requests.length, count + 1);
  assert.equal(output.children, oldNodes);
  h.requests.at(-1).resolve(structuredClone(ready));
  await identical;
  assert.equal(output.children, oldNodes);
  assert.equal(picker.children, oldItems);

  h.advance(5000);
  const update = h.controller.update();
  const changed = "c".repeat(64);
  h.requests.at(-1).resolve({ ...initial, review_id: changed });
  await update;
  assert.match(text(output), new RegExp(changed));
  assert.equal(output.children[0].dataset.reviewEligibility, "blocked");
  assert.equal(reason.value, "Keep this draft");
  assert.equal(picker.value, passage.item_id);

  open.open = false;
  h.advance(5000);
  h.controller.update();
  assert.equal(h.requests.length, count + 2);
});

test("failed and expired refreshes withdraw eligibility and cannot publish late reports", async () => {
  for (const timedOut of [false, true]) {
    const h = harness();
    const initial = await currentPassage(h);
    const view = { ...initial, review_id: "d".repeat(64),
      combination: { ...initial.combination, ready_for_review: true, blockers: [] } };
    const panel = h.get("handoff-review");
    panel.open = true;
    const opening = panel.trigger("toggle");
    h.requests.at(-1).resolve(view);
    await opening;
    const output = h.get("handoff-review-output");
    assert.equal(output.children[0].dataset.reviewEligibility, "ready");
    const reason = h.get("handoff-return-reason");
    reason.value = "Preserve this input";
    reason.trigger("input");
    h.advance(5000);
    const pending = h.controller.update();
    if (timedOut) {
      h.advance(15000);
      assert.equal(output.children.length, 0);
      assert.match(h.get("handoff-review-note").textContent, /超时/);
      const request = h.requests.at(-1);
      h.controller.update();
      assert.equal(h.requests.at(-1), request);
      request.resolve(view);
    } else {
      h.requests.at(-1).reject(new Error("Connection failed"));
    }
    await pending;
    assert.equal(output.children.length, 0);
    assert.equal(h.get("handoff-return-form").hidden, true);
    const retry = h.get("handoff-refresh").trigger("click");
    h.requests.at(-1).resolve(view);
    await retry;
    assert.equal(reason.value, "Preserve this input");
  }
});

test("a late same-project receipt refreshes the displayed composition and preserves another draft", async () => {
  for (const switchedProjects of [false, true]) {
    const h = harness();
    const prior = await currentPassage(h);
    h.get("handoff-return-item").value = passage.item_id;
    h.get("handoff-return-reason").value = "Return the first GDD passage.";
    const posting = h.get("handoff-return-form").trigger("submit");
    const original = h.requests.at(-1);
    const selector = h.get("handoff-source");
    selector.value = "other-gdd";
    const change = selector.trigger("change");
    const selected = { ...response(h.requests.at(-1)), review_id: "d".repeat(64) };
    h.requests.at(-1).resolve(selected);
    await change;
    if (switchedProjects) {
      h.change("two", "Clock", 4);
      const other = h.controller.update();
      h.requests.at(-1).resolve(response(h.requests.at(-1)));
      await other;
      h.change("one", "Harbor", 4);
      const reopened = h.controller.update();
      h.requests.at(-1).resolve(selected);
      await reopened;
    }
    const draft = h.get("handoff-defer-observation");
    draft.value = "A draft for the second GDD.";
    draft.trigger("input");
    const count = h.requests.length;
    assert.equal(original.body.source_id, "gdd");
    assert.equal(original.body.review_id, prior.review_id);
    original.resolve({ ...original.body, workspace_id: "workspace-1", decision: "return", item: passage,
      person: "Creator", recorded_utc: "2026-12-10T12:00:00Z" });
    await new Promise(setImmediate);
    assert.equal(h.requests.length, count + 1);
    const refreshed = h.requests.at(-1);
    assert.equal(refreshed.route, "/api/projects/handoff/review");
    assert.equal(refreshed.body.source_id, "other-gdd");
    refreshed.resolve({ ...selected, review_id: "c".repeat(64) });
    await posting;
    assert.equal(draft.value, "A draft for the second GDD.");
    assert.equal(selector.value, "other-gdd");
  }
});

test("a lost deferral target requires an explicit new target or independent observation", async () => {
  for (const changedSource of [false, true]) {
    const h = harness();
    const item = { kind: "direction", label: "interaction", item_id: "d".repeat(64) };
    const view = await currentPassage(h, { review_items: [item], defer_targets: [item.item_id] });
    const picker = h.get("handoff-defer-item");
    picker.value = item.item_id;
    picker.trigger("change");
    const values = { observation: "Revisit the caption", reason: "The caption is secondary",
      owner: "Design", "next-verification": "Read the revised caption" };
    for (const [field, value] of Object.entries(values)) {
      const input = h.get("handoff-defer-" + field);
      input.value = value;
      input.trigger("input");
    }
    const sources = h.get("handoff-source");
    sources.value = "other-gdd";
    const update = changedSource ? sources.trigger("change") : h.get("handoff-refresh").trigger("click");
    const fresh = changedSource ? response(h.requests.at(-1), { review_items: [item] }) : view;
    h.requests.at(-1).resolve({ ...fresh, review_id: "c".repeat(64), defer_targets: changedSource ? [item.item_id] : [] });
    await update;
    assert.match(text(picker), /原关联材料已失效/);
    assert.notEqual(picker.value, "");
    for (const [field, value] of Object.entries(values)) assert.equal(h.get("handoff-defer-" + field).value, value);
    const form = h.get("handoff-defer-form");
    const count = h.requests.length;
    await form.trigger("submit");
    assert.equal(h.requests.length, count);
    assert.match(h.get("handoff-defer-note").textContent, /明确选择独立非核心观察/);
    picker.value = "";
    picker.trigger("change");
    const post = form.trigger("submit");
    const request = h.requests.at(-1);
    assert.equal(h.requests.length, count + 1);
    assert.equal(request.route, "/api/projects/handoff/defer");
    assert.equal("item_id" in request.body, false);
    assert.equal(request.body.observation, values.observation);
    request.reject(new Error("Receipt unavailable"));
    await post;
  }
});

test("mechanic facts identify their dependencies and labeled quantities on the fact itself", async () => {
  const h = harness();
  const view = await currentPassage(h);
  const reload = h.get("handoff-refresh").trigger("click");
  const fact = { id: "payout", detail: "Award coins", kind: "result", depends_on: ["cap", "balance"],
    quantity_id: "q-cap" };
  const extraction = { result_id: "result", quantities: [{ id: "q-cap", label: "Coin cap" }], dispositions: [],
    mechanisms: [{ id: "payout-mechanic", title: "Payout", scope: { kind: "selected_gdd", citations: [] },
      facts: [fact], pending_facts: [], prerequisites: [], review_lines: [], pending_spans: [] }] };
  h.requests.at(-1).resolve({ ...view, review_id: "c".repeat(64), combination: { ...view.combination, mechanics: extraction } });
  await reload;
  const matches = node => node.tagName === "li" && node.textContent?.includes("payout")
    ? [node] : node.children.flatMap(matches);
  const [row] = matches(h.get("handoff-review-output"));
  assert.match(text(row), /依赖事实 · cap、balance/);
  assert.match(text(row), /关联数量 · Coin cap \(q-cap\)/);
});

test("legacy tab storage recovers an independent operation after reading its exact original projection", async () => {
  const h = harness();
  const view = await currentPassage(h);
  const original = { ...h.requests.at(-1).body, review_id: view.review_id, base_revision: view.project_revision,
    operation_id: "legacy-operation", observation: "Check the subtitle.", owner: "Design",
    next_verification: "Read the updated subtitle.", reason: "Secondary text." };
  const key = "local01.handoff.pending.defer.workspace-1.one";
  h.session.set(key, JSON.stringify({ body: original, workspaceId: "workspace-1", target: null }));
  const reopening = h.bind().update();
  h.requests.at(-1).resolve(view);
  await reopening;
  assert.equal(h.session.has(key), false);
  assert.equal(h.storage.has(key), true);
  const post = h.get("handoff-defer-retry").trigger("click");
  const lookup = h.requests.at(-1);
  assert.equal(lookup.route, "/api/projects/handoff/review");
  assert.equal(lookup.body.source_id, original.source_id);
  lookup.resolve(view);
  await new Promise(setImmediate);
  const replay = h.requests.at(-1);
  assert.equal(replay.route, "/api/projects/handoff/defer");
  assert.equal(JSON.stringify(replay.body), JSON.stringify(original));
  replay.reject(new Error("Uncertain receipt"));
  await post;
  assert.equal(JSON.parse(h.storage.get(key)).portfolioTargetId, view.defer_portfolio_target_id);
});

test("when no pending record is readable, an already observed identical decision is shown without writing again", async () => {
  const h = harness();
  const content = { observation: "Review the subtitle.", owner: "Design", reason: "Secondary text.",
    next_verification: "Read the revised subtitle." };
  const receipt = { ...content, workspace_id: "workspace-1", project_id: "one", decision: "defer",
    source_id: "gdd", source_revision: 2, base_revision: 4, operation_id: "previous-operation",
    target: { kind: "portfolio", label: "Selected design", item_id: "f".repeat(64) },
    item: { kind: "observation", label: content.observation, item_id: "e".repeat(64) },
    person: "Creator", recorded_utc: "2026-12-10T12:00:00Z" };
  await currentPassage(h, { decisions: [receipt] });
  h.storage.clear();
  for (const [field, value] of Object.entries(content)) h.get("handoff-defer-" + field.replaceAll("_", "-")).value = value;
  const count = h.requests.length;
  await h.get("handoff-defer-form").trigger("submit");
  assert.equal(h.requests.length, count);
  assert.match(h.get("handoff-defer-note").textContent, /已有相同记录 · Creator/);
});

test("the rule sidebar count follows its own named GDD and source revision", async () => {
  const h = harness();
  const request = { name: "Harbor", projectId: "one", projectRevision: 4 };
  const first = { id: "gdd", revision: 2, filename: "design.md" };
  const second = { id: "other-gdd", revision: 3, filename: "alternate.md" };
  const project = { status: "ready", revision: 4, design_inputs: [first, second] };
  h.get("rule-check-form").append(new Element("button"));
  const scripts = vm.createContext({ document: h.document, api: h.api, project: () => project,
    request: () => request, isCurrent: item => item === request, currentGddSources: list => list.filter(item=>!item.edit_blocked) });
  for (const file of ["rule-checks.js","handoff-review-view.js"]) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, "../web", file), "utf8"), scripts);
  }
  const controller = vm.runInContext("bindRuleChecks(document, api, project, request, isCurrent)", scripts);
  const summary = h.get("summary-check-counts");
  let inspection;
  h.get("project-flow").observe=state=>{inspection=state.inspection;};
  const result = (source, passed) => ({ project_id: "one", source, project_revision: 4,
    source_status: "current", counts: { passed, applicable: 4, unknown: 0 }, layers: {} });
  controller.update();
  assert.match(summary.textContent, /alternate\.md · 原稿 v3 · 读取中/);
  h.requests.at(-1).resolve(result(second, 4));
  await new Promise(setImmediate);
  assert.match(summary.textContent, /alternate\.md · 原稿 v3 · 4 \/ 4/);

  const [controls,version,hash] = h.get("rule-check-output").children.at(-1).children;
  assert.deepEqual(controls.children.map(item=>item.textContent),["版本","哈希"]);
  assert.ok(version.hidden && hash.hidden);
  controls.children[0].trigger("click");
  assert.ok(!version.hidden && hash.hidden);
  controls.children[1].trigger("click");
  assert.ok(!version.hidden && !hash.hidden);
  controls.children[0].trigger("click");
  assert.ok(version.hidden && !hash.hidden);
  const picker = h.get("rule-check-source");
  picker.value = "gdd";
  picker.trigger("change");
  assert.equal(inspection.id,first.id);
  assert.equal(inspection.projectId,"one");
  assert.match(summary.textContent, /design\.md · 原稿 v2 · 读取中/);
  h.requests.at(-1).resolve(result(first, 2));
  await new Promise(setImmediate);
  assert.match(summary.textContent, /design\.md · 原稿 v2 · 2 \/ 4/);
  const third={id:"new",revision:3,filename:"new.md"};
  project.design_inputs.push(third);
  controller.update();
  assert.equal(inspection.id,third.id);
  assert.equal(h.get("rule-checks").selectSource(second.id),true);
  assert.equal(inspection.id,second.id);
  assert.equal(picker.value,second.id);
  first.edit_blocked=true;
  controller.update();
  picker.value=first.id;
  picker.trigger("change");
  assert.equal(inspection.current,false);
  project.design_inputs.push({id:"newer",revision:3,filename:"newer.md"});
  controller.update();
  assert.equal(picker.value,first.id);
  assert.equal(inspection.id,first.id);
});
