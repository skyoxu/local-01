"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { createHash } = require("node:crypto");
const { harness, response, currentPassage } = require("./handoff-browser-fixture.cjs");

const zip = Buffer.from(
  "UEsDBBQAAAAAAAAAIQAFWmamFQAAABUAAAAKAAAAZGVzaWduLnR4dENvbmZpcm1lZCB2MyBmaXh0dXJlClBLAQIUABQAAAAAAAAAIQAFWmamFQAAABUAAAAKAAAAAAAAAAAAAACAAQAAAABkZXNpZ24udHh0UEsFBgAAAAABAAEAOAAAAD0AAAAAAA==",
  "base64");
const olderId = "a".repeat(32);
const latestId = "b".repeat(32);
const zipHash = createHash("sha256").update(zip).digest("hex");

function comparison(id) {
  return { baseline: { confirmation_id: id, review_id: "c".repeat(64), creator: "Fixture Creator",
    project_revision: 3, source_revision: 3, confirmed_utc: "2026-12-10T00:00:00+00:00" },
  documents: [], locator_rebinds: [], sections: {}, status: "changed" };
}

function raw(request, overrides = {}, bytes = zip) {
  const headers = new Map(Object.entries({
    "Content-Type": "application/zip",
    "X-Local01-Workspace": "workspace-1",
    "X-Local01-Project": request.body.project_id,
    "X-Local01-Confirmation": request.body.confirmation_id,
    "X-Local01-SHA256": zipHash,
    ...overrides,
  }));
  return { headers, arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength) };
}

const input = h => h.get("handoff-export-id");
const button = h => h.get("handoff-export");
const status = h => h.get("handoff-export-status").textContent;
const begin = h => {
  const action = button(h).trigger("click");
  const request = h.requests.at(-1);
  assert.equal(request.route, "/api/projects/handoff/export");
  assert.equal(request.options.raw, true);
  return { action, request };
};

test("the default downloads the confirmed v3 archive while the project is editing v4", async () => {
  const h = harness();
  await currentPassage(h, { comparison: comparison(latestId) });
  assert.match(h.get("handoff-export-latest").textContent, /v3/);
  assert.equal(input(h).placeholder, latestId);
  for (let repeat = 0; repeat < 2; repeat++) {
    const { action, request } = begin(h);
    assert.deepEqual({ ...request.body }, { name: "Harbor", project_id: "one", confirmation_id: latestId });
    const flags = { "Content-Disposition": 'attachment; filename="untrusted-name.zip"' };
    request.resolve(raw(request, flags));
    await action;
  }
  assert.equal(h.downloads.length, 2);
  for (const item of h.downloads) {
    assert.equal(item.name, "handoff-" + latestId + ".zip");
    assert.equal(item.blob.type, "application/zip");
    assert.deepEqual(Buffer.from(await item.blob.arrayBuffer()), zip);
  }
  assert.equal(h.document.body.children.length, 0);
  assert.match(status(h), /已核验交付包/);
  h.advance(1000);
  assert.equal(h.urls.size, 0);
});

test("an explicit historical ID is selected even after a newer H1 and invalid IDs send nothing", async () => {
  const h = harness();
  await currentPassage(h);
  assert.equal(button(h).disabled, true);
  input(h).value = "latest";
  input(h).trigger("input");
  const count = h.requests.length;
  button(h).trigger("click");
  assert.equal(h.requests.length, count);
  assert.match(status(h), /32/);

  const refresh = h.get("handoff-refresh").trigger("click");
  h.requests.at(-1).resolve(response(h.requests.at(-1), { comparison: comparison(latestId) }));
  await refresh;
  input(h).value = olderId;
  input(h).trigger("input");
  const target = h.get("handoff-export-latest").textContent;
  assert.match(target, new RegExp(olderId));
  assert.match(target, /包内确认决定/);
  assert.doesNotMatch(target, new RegExp(latestId));
  const { action, request } = begin(h);
  assert.equal(request.body.confirmation_id, olderId);
  request.resolve(raw(request));
  await action;
  assert.equal(h.downloads[0].name, "handoff-" + olderId + ".zip");
});

test("a failed draft review leaves a known historical ID independently downloadable", async () => {
  const h = harness();
  const initial = h.controller.update();
  const review = h.requests.at(-1);
  assert.equal(review.route, "/api/projects/handoff/review");
  review.reject(new Error("The current draft review is temporarily unavailable"));
  await initial;

  assert.equal(input(h).disabled, false);
  assert.equal(button(h).disabled, true);
  input(h).value = olderId;
  input(h).trigger("input");
  const historical = begin(h);
  assert.deepEqual({ ...historical.request.body }, { name: "Harbor", project_id: "one", confirmation_id: olderId });
  historical.request.resolve(raw(historical.request));
  await historical.action;
  assert.equal(h.downloads[0]?.name, "handoff-" + olderId + ".zip");

  await currentPassage(h, { comparison: comparison(latestId) });
  input(h).value = "";
  input(h).trigger("input");
  const refresh = h.get("handoff-refresh").trigger("click");
  h.requests.at(-1).reject(new Error("The current draft can no longer be reviewed"));
  await refresh;
  assert.equal(input(h).placeholder, latestId);
  const latest = begin(h);
  assert.equal(latest.request.body.confirmation_id, latestId);
  latest.request.resolve(raw(latest.request));
  await latest.action;
  assert.equal(h.downloads[1]?.name, "handoff-" + latestId + ".zip");
});

test("wrong format, scope, digest, bad ZIP bytes and HTTP failure never publish a file", async () => {
  const h = harness();
  await currentPassage(h, { comparison: comparison(latestId) });
  for (const header of [
    { "Content-Type": "text/html" }, { "X-Local01-Workspace": "different" }, { "X-Local01-Project": "different" },
    { "X-Local01-Confirmation": olderId }, { "X-Local01-SHA256": null }, { "X-Local01-SHA256": "f".repeat(64) },
  ]) {
    const { action, request } = begin(h);
    request.resolve(raw(request, header));
    await action;
    assert.match(status(h), /无法下载/);
  }
  const invalidZip = Buffer.alloc(30, 20);
  const corrupt = begin(h);
  corrupt.request.resolve(raw(corrupt.request, { "X-Local01-SHA256": createHash("sha256").update(invalidZip).digest("hex") },
    invalidZip));
  await corrupt.action;
  assert.match(status(h), /ZIP 文件头/);
  const denied = begin(h);
  denied.request.reject(Object.assign(new Error("Use a recorded H1 confirmation"), { status: 404 }));
  await denied.action;
  assert.match(status(h), /Use a recorded/);
  assert.equal(h.downloads.length, 0);
});

test("a matching hash cannot turn missing or invalid ZIP central-directory records into a download", async () => {
  const h = harness();
  await currentPassage(h, { comparison: comparison(latestId) });
  const invalidDirectory = Buffer.from(zip);
  invalidDirectory.writeUInt32LE(0xffffffff, zip.length - 6);
  const invalidLocal = Buffer.from(zip);
  const offset = zip.readUInt32LE(zip.length - 6);
  invalidLocal.writeUInt32LE(0xffffffff, offset + 42);
  for (const bytes of [zip.subarray(0, zip.length - 22), invalidDirectory, invalidLocal]) {
    const { action, request } = begin(h);
    const sha256 = createHash("sha256").update(bytes).digest("hex");
    request.resolve(raw(request, { "X-Local01-SHA256": sha256 }, bytes));
    await action;
    assert.match(status(h), /中央目录或结束记录/);
  }
  assert.equal(h.downloads.length, 0);
});

test("changing the requested ID, the default confirmation or the project invalidates delayed downloads", async () => {
  const h = harness();
  await currentPassage(h, { comparison: comparison(latestId) });
  const changedId = begin(h);
  input(h).value = olderId;
  input(h).trigger("input");
  changedId.request.resolve(raw(changedId.request));
  await changedId.action;

  input(h).value = "";
  input(h).trigger("input");
  const changedDefault = begin(h);
  const refresh = h.get("handoff-refresh").trigger("click");
  h.requests.at(-1).resolve(response(h.requests.at(-1), {
    comparison: comparison(olderId), review_id: "d".repeat(64),
  }));
  await refresh;
  changedDefault.request.resolve(raw(changedDefault.request));
  await changedDefault.action;

  const changedProject = begin(h);
  let finishBytes;
  const waiting = new Promise(resolve => { finishBytes = resolve; });
  changedProject.request.resolve({ ...raw(changedProject.request), arrayBuffer: () => waiting });
  await new Promise(resolve => setImmediate(resolve));
  h.change("two", "Other", 5);
  const switched = h.controller.update();
  h.requests.at(-1).resolve(response(h.requests.at(-1), { project_revision: 5 }));
  await switched;
  finishBytes(await raw(changedProject.request).arrayBuffer());
  await changedProject.action;
  assert.equal(h.downloads.length, 0);
  assert.equal(input(h).value, "");
  assert.equal(status(h), "");
});

test("editing or selecting other draft material leaves a captured H1 download valid", async () => {
  const h = harness();
  await currentPassage(h, { comparison: comparison(latestId) });
  const first = begin(h);
  h.revise(5);
  const draftRefresh = h.controller.update();
  const draft = h.requests.at(-1);
  assert.equal(draft.route, "/api/projects/handoff/review");
  first.request.resolve(raw(first.request));
  await first.action;
  assert.equal(h.downloads[0]?.name, "handoff-" + latestId + ".zip");
  draft.resolve(response(draft, { comparison: comparison(latestId), project_revision: 5, review_id: "d".repeat(64) }));
  await draftRefresh;

  input(h).value = latestId;
  input(h).trigger("input");
  const explicit = begin(h);
  h.get("handoff-source").value = "other-gdd";
  const selection = h.get("handoff-source").trigger("change");
  const later = h.requests.at(-1);
  later.resolve(response(later, { comparison: comparison(olderId), project_revision: 5, review_id: "e".repeat(64) }));
  await selection;
  explicit.request.resolve(raw(explicit.request));
  await explicit.action;
  assert.equal(h.downloads[1]?.name, "handoff-" + latestId + ".zip");
});
