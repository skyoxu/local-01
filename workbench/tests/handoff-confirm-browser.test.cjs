"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { harness, response, currentPassage, text } = require("./handoff-browser-fixture.cjs");

const root = "/api/projects/handoff/";
const preparedId = "b".repeat(64);
const confirmationId = "c".repeat(32);
const ready = (request, extra = {}) => {
  const view = response(request, extra);
  view.combination.ready_for_review = true;
  view.combination.blockers = [];
  return view;
};

async function eligible(h) {
  return currentPassage(h, { combination: ready({ body: {
    source_id: "gdd", mechanic_ids: [], mechanics_result_id: null, pillar_result_id: null, ux_result_id: null,
  } }).combination });
}

function prepared(body, extra = {}) {
  const { project_id, name, review_id, base_revision, source_id, source_revision, baseline_confirmation_id, ...selection } = body;
  return { status: "prepared", workspace_id: "workspace-1", project_id, project_name: name, preparation_id: preparedId,
    review_id, project_revision: base_revision, source_id, source_revision, baseline_confirmation_id,
    prepared_utc: "2026-12-10T00:00:00+00:00",
    portfolio: { workspace_id: "workspace-1", project_id, project_revision: base_revision,
      source: { id: source_id, revision: source_revision }, selection, readiness: { ready_for_review: true } }, ...extra };
}

async function save(h) {
  const action = h.get("handoff-prepare").trigger("click");
  const request = h.requests.at(-1);
  assert.equal(request.route, root + "prepare");
  assert.equal(Object.hasOwn(request.body, "confirmed"), false);
  const receipt = prepared(request.body);
  request.resolve(receipt);
  await action;
  assert.equal(h.get("handoff-confirm").disabled, false);
  return receipt;
}

function sign(h) {
  const action = h.get("handoff-confirm").trigger("click");
  const request = h.requests.at(-1);
  assert.equal(request.route, root + "confirm");
  assert.equal(request.body.confirmed, true);
  assert.equal(request.body.preparation_id, preparedId);
  assert.ok([...h.storage.values()].some(value => value.includes(request.body.operation_id)));
  return { action, request };
}

function confirmed(preparation, extra = {}) {
  const { workspace_id, project_id, project_name, review_id, project_revision, preparation_id, portfolio } = preparation;
  return { workspace_id, project_id, project_name, review_id, project_revision, preparation_id,
    snapshot_id: review_id, confirmation_id: confirmationId, operation_id: "original-operation",
    status: "confirmed", creator: "Fixture Creator", confirmed_utc: "2026-12-10T00:00:00+00:00",
    source: portfolio.source, ...extra };
}

const tick = () => new Promise(resolve => setImmediate(resolve));
const note = h => h.get("handoff-confirmation-status").textContent;
const confirmCount = h => h.requests.filter(request => request.route === root + "confirm").length;

test("only eligible exact preparation followed by an explicit click submits H1", async () => {
  const h = harness();
  const blocked = harness();
  await currentPassage(blocked);
  assert.equal(blocked.get("handoff-prepare").disabled, true);
  const count = blocked.requests.length;
  blocked.get("handoff-prepare").trigger("click");
  blocked.get("handoff-confirm").trigger("click");
  assert.equal(blocked.requests.length, count);

  await eligible(h);
  h.get("handoff-confirm").trigger("click");
  assert.equal(confirmCount(h), 0);
  const saved = await save(h);
  assert.equal(confirmCount(h), 0);
  assert.match(h.get("handoff-confirmation-reference").textContent, new RegExp(preparedId));
  const { action, request } = sign(h);
  h.get("handoff-confirm").trigger("click");
  assert.equal(confirmCount(h), 1);
  const alias = confirmed(saved, { preparation_id: "d".repeat(64) });
  request.resolve(alias);
  await tick();
  const lookup = h.requests.at(-1);
  assert.equal(lookup.route, root + "confirmation-receipt");
  assert.equal(lookup.body.operation_id, request.body.operation_id);
  assert.doesNotMatch(note(h), /H1 已记录/);
  assert.ok([...h.storage.values()].some(value => value.includes(request.body.operation_id)));
  lookup.resolve({ workspace_id: "workspace-1", project_id: "one", operation_id: lookup.body.operation_id,
    status: "confirmed", receipt: alias });
  await tick();
  const refresh = h.requests.at(-1);
  assert.equal(refresh.route, root + "review");
  refresh.resolve(ready(refresh, { comparison: {
    baseline: { confirmation_id: confirmationId, creator: "Fixture Creator", confirmed_utc: "2026-12-10T00:00:00+00:00",
      review_id: saved.review_id, project_revision: 4, source_revision: 2 },
    documents: [], locator_rebinds: [], sections: {}, status: "unchanged",
  } }));
  await action;
  assert.match(note(h), /Fixture Creator.*2026-12-10.*v4.*v2/);
  assert.match(note(h), new RegExp(confirmationId));
  assert.equal(h.get("handoff-confirm").disabled, true);
  assert.equal(h.get("handoff-prepare").disabled, true);
  assert.equal([...h.storage.keys()].some(key => key.includes(".pending.")), false);
});

test("a stale sign request shows actual conflicts and preserves explicit selection", async () => {
  const h = harness();
  await eligible(h);
  const saved = await save(h);
  const { action, request } = sign(h);
  request.reject(Object.assign(new Error("The review changed."), { code: "review_changed", status: 409, details: {
    previous_review_id: saved.review_id, preparation_id: preparedId, previous_confirmation_id: null,
    comparison_status: "accepted_successor_preview", preview_source: { filename: "later.md", revision: 3 },
    changes: { documents: [{ name: "later.md", before: null, after: { sha256: "new-document" } }],
      sections: { project_revision: { before: 4, after: 5 } } },
    unavailable: { source: "gdd" }, source_choices: [{ filename: "later.md", revision: 3 }],
  } }));
  await action;
  assert.match(note(h), /重新审阅/);
  const changes = text(h.get("handoff-confirmation-rejected"));
  assert.match(changes, /later\.md.*new-document.*project_revision/s);
  assert.match(changes, /已不可用/);
  assert.equal(h.get("handoff-source").value, "gdd");
  assert.equal(h.get("handoff-confirm").disabled, true);
  assert.equal(h.get("handoff-confirmation-reset").hidden, false);
  assert.equal(h.requests.at(-1), request);
  const reset = h.get("handoff-confirmation-reset").trigger("click");
  const refresh = h.requests.at(-1);
  refresh.resolve(ready(refresh, { review_id: "e".repeat(64), project_revision: 5 }));
  await reset;
  assert.equal(h.get("handoff-confirm").disabled, true);
  assert.equal(h.get("handoff-prepare").disabled, false);
});

test("reopening saved preparation checks the original identity and never signs", async () => {
  const h = harness();
  await eligible(h);
  const saved = await save(h);
  const reopened = h.newTab();
  const opened = reopened.update();
  h.requests.at(-1).resolve(ready(h.requests.at(-1), { project_revision: 5, review_id: "e".repeat(64) }));
  await opened;
  const request = h.requests.at(-1);
  assert.equal(request.route, root + "prepared");
  assert.equal(request.body.preparation_id, preparedId);
  request.resolve(saved);
  await tick();
  const comparison = h.requests.at(-1);
  assert.equal(comparison.route, root + "review");
  assert.equal(comparison.body.source_id, "gdd");
  comparison.resolve(ready(comparison, { project_revision: 5, review_id: "e".repeat(64) }));
  await tick();
  assert.match(note(h), /已找到原准备记录/);
  assert.match(text(h.get("handoff-confirmation-changes")), /project_revision/);
  assert.equal(h.get("handoff-confirm").disabled, true);
  assert.equal(h.get("handoff-confirmation-reset").hidden, false);
  assert.equal(confirmCount(h), 0);
});

test("lost H1 response reopens with read-only lookup and preserves an unknown or mismatched operation", async () => {
  const h = harness();
  await eligible(h);
  const saved = await save(h);
  const { action, request } = sign(h);
  request.reject(new Error("Lost response"));
  await action;
  assert.match(note(h), /原操作 ID/);
  const op = request.body.operation_id;
  const reopened = h.newTab();
  const opening = reopened.update();
  h.requests.at(-1).resolve(ready(h.requests.at(-1), { project_revision: 5, review_id: "e".repeat(64) }));
  await opening;
  const lookup = h.requests.at(-1);
  const outer = { workspace_id: "workspace-1", project_id: "one", operation_id: op };
  assert.equal(lookup.route, root + "confirmation-receipt");
  assert.equal(lookup.body.operation_id, op);
  lookup.resolve({ ...outer, operation_id: "wrong", status: "confirmed", receipt: confirmed(saved) });
  await tick();
  assert.match(note(h), /仍待核对/);
  const missing = h.get("handoff-confirmation-receipt").trigger("click");
  h.requests.at(-1).reject(Object.assign(new Error("Not Found"), { status: 404 }));
  await missing;
  assert.match(note(h), /仍待核对/);
  assert.equal(h.get("handoff-confirmation-reset").hidden, true);
  const notRegistered = h.get("handoff-confirmation-receipt").trigger("click");
  h.requests.at(-1).resolve({ ...outer, status: "not_registered", receipt: null });
  await notRegistered;
  assert.match(note(h), /尚未登记/);
  assert.equal(h.get("handoff-confirmation-reset").hidden, false);
  assert.match(h.get("handoff-confirmation-reference").textContent, new RegExp(op));
  const recovered = h.get("handoff-confirmation-receipt").trigger("click");
  h.requests.at(-1).resolve({ ...outer, status: "confirmed", receipt: confirmed(saved) });
  await recovered;
  assert.match(note(h), /H1 已记录.*v4/);
  assert.equal(confirmCount(h), 1);
});

test("wrong prepared fields and late H1 responses cannot update a different scope or view", async () => {
  const h = harness();
  await eligible(h);
  const invalid = h.get("handoff-prepare").trigger("click");
  const prepareRequest = h.requests.at(-1);
  prepareRequest.resolve(prepared(prepareRequest.body, { baseline_confirmation_id: confirmationId }));
  await invalid;
  assert.equal(h.get("handoff-confirm").disabled, true);
  assert.match(note(h), /不匹配/);
  const saved = await save(h);
  const first = sign(h);
  h.get("handoff-source").value = "other-gdd";
  const changed = h.get("handoff-source").trigger("change");
  h.requests.at(-1).resolve(ready(h.requests.at(-1), { project_revision: 5, review_id: "e".repeat(64) }));
  await changed;
  first.request.resolve(confirmed(saved));
  await first.action;
  assert.doesNotMatch(note(h), /H1 已记录/);
  assert.equal(h.get("handoff-confirm").disabled, true);
  const second = h.get("handoff-confirmation-receipt").trigger("click");
  const lookup = h.requests.at(-1);
  h.change("two", "Other", 5);
  const switched = h.controller.update();
  h.requests.at(-1).resolve(ready(h.requests.at(-1), { project_revision: 5 }));
  await switched;
  lookup.resolve({ workspace_id: "workspace-1", project_id: "one", operation_id: lookup.body.operation_id,
    status: "confirmed", receipt: confirmed(saved) });
  await second;
  assert.equal(note(h), "");
  assert.equal(h.get("handoff-confirmation-reference").hidden, true);
  assert.equal([...h.storage.keys()].some(key => key.includes(".one.pending.")), true);
});

test("returning to review after an unregistered read keeps the operation available for late recovery", async () => {
  const h = harness();
  await eligible(h);
  const saved = await save(h);
  const first = sign(h);
  first.request.reject(new Error("Client timed out before the server committed"));
  await first.action;
  const operation = first.request.body.operation_id;
  const outer = { workspace_id: "workspace-1", project_id: "one", operation_id: operation };
  const check = h.get("handoff-confirmation-receipt").trigger("click");
  h.requests.at(-1).resolve({ ...outer, status: "not_registered", receipt: null });
  await check;
  const reset = h.get("handoff-confirmation-reset").trigger("click");
  const refreshed = h.requests.at(-1);
  refreshed.resolve(ready(refreshed, { review_id: "e".repeat(64), project_revision: 5 }));
  await reset;
  assert.ok([...h.storage.values()].some(packet => packet.includes(operation)), "the uncertain original must remain recoverable");
  assert.equal(h.get("handoff-confirmation-receipt").hidden, false);
  assert.equal(h.get("handoff-prepare").disabled, false);

  const next = h.get("handoff-prepare").trigger("click");
  const prepareRequest = h.requests.at(-1);
  assert.equal(prepareRequest.route, root + "prepare");
  prepareRequest.resolve(prepared(prepareRequest.body, { preparation_id: "f".repeat(64) }));
  await next;
  assert.equal(h.get("handoff-confirm").disabled, false);

  const late = h.get("handoff-confirmation-receipt").trigger("click");
  const receiptRequest = h.requests.at(-1);
  assert.equal(receiptRequest.route, root + "confirmation-receipt");
  assert.equal(receiptRequest.body.operation_id, operation);
  receiptRequest.resolve({ ...outer, status: "confirmed", receipt: confirmed(saved) });
  await late;
  assert.match(note(h), /H1 已记录.*v4/);
  assert.match(h.get("handoff-confirmation-reference").textContent, new RegExp("f".repeat(64)));
  assert.equal(h.get("handoff-confirm").disabled, false);
  assert.equal(confirmCount(h), 1);
});

test("a definite stale rejection survives a same-project refresh and belongs only to its original operation", async () => {
  const h = harness();
  await eligible(h);
  const saved = await save(h);
  const old = sign(h);
  h.get("handoff-source").value = "other-gdd";
  const changed = h.get("handoff-source").trigger("change");
  h.requests.at(-1).resolve(ready(h.requests.at(-1), { review_id: "e".repeat(64), project_revision: 5 }));
  await changed;
  const rejected = { code: "review_changed", status: 409, details: {
    preparation_id: preparedId, previous_review_id: saved.review_id,
    comparison_status: "current_selection", changes: { sections: { project_revision: { before: 4, after: 5 } } },
  } };
  old.request.reject(Object.assign(new Error("The old review changed"), rejected));
  await old.action;
  const outcome = text(h.get("handoff-confirmation-rejected"));
  assert.match(outcome, new RegExp(old.request.body.operation_id));
  assert.match(outcome, /project_revision/);
  assert.match(outcome, /"after": 5/);
  assert.equal(h.get("handoff-source").value, "other-gdd");
  assert.equal(h.get("handoff-confirmation-receipt").hidden, true);
  assert.equal(confirmCount(h), 1);

  h.change("two", "Other", 5);
  const switched = h.controller.update();
  h.requests.at(-1).resolve(response(h.requests.at(-1), { project_revision: 5 }));
  await switched;
  assert.equal(text(h.get("handoff-confirmation-rejected")), "");
});

test("H1 write requires durable storage and malformed deleted records are ignored", async () => {
  const h = harness();
  await eligible(h);
  await save(h);
  const prefix = "local01.handoff.h1.workspace-1.one.pending.";
  h.storage.set(prefix + "deleted", "null");
  const write = h.durable.setItem;
  h.durable.setItem = (key, value) => { if (!key.startsWith(prefix)) write(key, value); };
  h.get("handoff-confirm").trigger("click");
  assert.match(note(h), /无法保留签认操作 ID/);
  assert.equal(h.session.size, 0);
  assert.equal(confirmCount(h), 0);
});

test("no unbound or malformed direct alias becomes a confirmation", async () => {
  const h = harness();
  await eligible(h);
  const saved = await save(h);
  const first = sign(h);
  first.request.resolve(confirmed(saved, { operation_id: undefined }));
  await first.action;
  assert.match(note(h), /未收到可核对/);
  assert.equal(h.requests.at(-1).route, root + "confirm");

  const lookup = h.get("handoff-confirmation-receipt").trigger("click");
  h.requests.at(-1).resolve({ workspace_id: "workspace-1", project_id: "one", operation_id: first.request.body.operation_id,
    status: "confirmed", receipt: confirmed(saved, { preparation_id: "d".repeat(64) }) });
  const refresh = await new Promise(resolve => setImmediate(() => resolve(h.requests.at(-1))));
  assert.equal(refresh.route, root + "review");
  refresh.resolve(ready(refresh, { comparison: { baseline: { confirmation_id: confirmationId, review_id: saved.review_id,
    project_revision: 4, source_revision: 2 }, documents: [], locator_rebinds: [], sections: {}, status: "unchanged" } }));
  await lookup;
  assert.match(note(h), /H1 已记录/);
});

test("first prepare conflict compares the exact still-available source without selecting or signing", async () => {
  const h = harness();
  await eligible(h);
  const action = h.get("handoff-prepare").trigger("click");
  h.requests.at(-1).reject(Object.assign(new Error("The observed review changed"), { code: "review_changed" }));
  await tick();
  const comparison = h.requests.at(-1);
  assert.equal(comparison.route, root + "review");
  assert.equal(comparison.body.source_id, "gdd");
  const view = ready(comparison, { project_revision: 5, review_id: "e".repeat(64) });
  view.documents[0].sha256 = "new-source-digest";
  view.rule_evidence.receipt = { result_id: "new-rule-evidence" };
  comparison.resolve(view);
  await action;
  const changes = text(h.get("handoff-confirmation-changes"));
  assert.match(changes, /new-source-digest/);
  assert.match(changes, /new-rule-evidence/);
  assert.equal(h.get("handoff-source").value, "gdd");
  assert.equal(h.get("handoff-confirm").disabled, true);
  assert.equal(confirmCount(h), 0);
});

test("a retired original source requests explicit selection and never substitutes a preview", async () => {
  const h = harness();
  await eligible(h);
  await save(h);
  const reopened = h.newTab();
  const opening = reopened.update();
  h.requests.at(-1).resolve(ready(h.requests.at(-1), { project_revision: 5, review_id: "e".repeat(64) }));
  await opening;
  const savedLookup = h.requests.at(-1);
  const record = JSON.parse(h.storage.get("local01.handoff.h1.workspace-1.one.prepared"));
  const body = { name: "Harbor", project_id: "one", ...record.selection, base_revision: record.project_revision,
    review_id: record.review_id, source_id: record.source_id, source_revision: record.source_revision,
    baseline_confirmation_id: record.baseline_confirmation_id };
  savedLookup.resolve(prepared(body));
  await tick();
  const comparison = h.requests.at(-1);
  assert.equal(comparison.body.source_id, "gdd");
  comparison.reject(Object.assign(new Error("The original source is no longer current"), { code: "gds_source_mismatch" }));
  await tick();
  assert.match(text(h.get("handoff-confirmation-changes")), /重新选择/);
  assert.equal(h.requests.at(-1), comparison);
  assert.equal(h.get("handoff-confirm").disabled, true);
  assert.equal(confirmCount(h), 0);
});

test("an incomplete operation remains identified for CLI recovery without blocking other valid work", async () => {
  const h = harness();
  const key = "local01.handoff.h1.workspace-1.one.pending.incomplete-operation";
  const partial = JSON.stringify({ operation_id: "incomplete-operation", preparation_id: preparedId, review_id: "a".repeat(64) });
  h.storage.set(key, partial);
  await eligible(h);
  const incomplete = h.get("handoff-confirmation-incomplete");
  assert.match(incomplete.textContent, /CLI confirmation-receipt.*项目 ID one/s);
  assert.match(incomplete.textContent, /incomplete-operation/);
  assert.equal(h.get("handoff-prepare").disabled, false);
  assert.equal(h.get("handoff-confirmation-receipt").hidden, true);
  await save(h);
  const valid = sign(h);
  const operation = valid.request.body.operation_id;
  valid.request.reject(new Error("Unknown fixture delivery"));
  await valid.action;
  assert.equal(h.get("handoff-confirmation-receipt").hidden, false);
  const lookup = h.get("handoff-confirmation-receipt").trigger("click");
  const request = h.requests.at(-1);
  assert.equal(request.route, root + "confirmation-receipt");
  assert.equal(request.body.operation_id, operation);
  request.resolve({ workspace_id: "workspace-1", project_id: "one", operation_id: operation,
    status: "not_registered", receipt: null });
  await lookup;
  assert.equal(h.storage.get(key), partial);
  assert.match(incomplete.textContent, /incomplete-operation/);
  assert.doesNotMatch(note(h), /H1 已记录/);
  assert.equal(confirmCount(h), 1);
});

test("a late first prepare conflict preserves original differences after an authoritative same-project refresh", async () => {
  const h = harness();
  const original = await eligible(h);
  const action = h.get("handoff-prepare").trigger("click");
  const rejectedPrepare = h.requests.at(-1);
  h.revise(5);
  const refreshing = h.controller.update();
  const refresh = h.requests.at(-1);
  const newView = ready(refresh, { project_revision: 5, review_id: "e".repeat(64) });
  newView.documents[0].sha256 = "later-verified-digest";
  refresh.resolve(newView);
  await refreshing;

  rejectedPrepare.reject(Object.assign(new Error("The original observed review changed"), { code: "review_changed", status: 409 }));
  await tick();
  const compare = h.requests.at(-1);
  assert.equal(compare.route, root + "review");
  assert.equal(compare.body.source_id, rejectedPrepare.body.source_id);
  compare.resolve(newView);
  await action;
  const rejection = text(h.get("handoff-confirmation-rejected"));
  assert.match(rejection, new RegExp(original.review_id));
  assert.match(rejection, /later-verified-digest/);
  assert.match(rejection, /编辑 v4/);
  assert.equal(h.get("handoff-source").value, "gdd");
  assert.equal(h.get("handoff-prepare").disabled, false);
  assert.equal(h.requests.filter(request => request.route === root + "prepare").length, 1);
  assert.equal(confirmCount(h), 0);

  h.change("two", "Other", 5);
  const switched = h.controller.update();
  h.requests.at(-1).resolve(response(h.requests.at(-1), { project_revision: 5 }));
  await switched;
  assert.equal(text(h.get("handoff-confirmation-rejected")), "");
});
