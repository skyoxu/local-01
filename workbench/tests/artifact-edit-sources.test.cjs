// Edit choices respect the registered TXT boundary even if only historical files opened (AD-6, ADR-0031).
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { runInNewContext } = require("node:vm");
const test = require("node:test");
const assert = require("node:assert/strict");

const script = name => readFileSync(join(__dirname, "../web", name), "utf8");
const { currentGddSources, mergeDesignInputs } = runInNewContext(
  script("gds.js") + "\n" + script("mechanics.js") + "\n({currentGddSources, mergeDesignInputs})"
);

test("historical drafts do not return to the edit selector when a later TXT is damaged", () => {
  const original = {id: "original", kind: "recovered", revision: 1};
  const before = {id: "project", design_inputs: [original]};
  const stale = [original, {id: "earlier", kind: "generated", revision: 1}].map(
    source => ({...source, edit_blocked: true})
  );
  const inputs = mergeDesignInputs(before, {id: "project", design_inputs: stale});
  assert.equal(inputs.length, 2);
  assert.equal(currentGddSources(inputs).length, 0);
  const candidate = {id: "current", kind: "generated", revision: 2};
  assert.deepEqual(currentGddSources([...stale, candidate]), [candidate]);
  assert.deepEqual(currentGddSources([original, candidate]), [original, candidate]);
});

test("TXT import is independent unless the creator explicitly selects a parent", async () => {
  const html = readFileSync(join(__dirname, "../web/index.html"), "utf8");
  const initial = html.match(/<select id="gdd-edit-source">\s*<option value="">([^<]+)<\/option>/);
  assert.match(initial[1], /独立导入/);
  const {readDesignTxt} = runInNewContext(script("mechanics.js") + "\n({readDesignTxt})", {btoa});
  const field = {value: ""};
  const file = {name: "gdd.txt", size: 1, arrayBuffer: async () => Uint8Array.of(65).buffer};
  const page = {getElementById: id => id === "txt-file" ? {files: [file]} : field};
  const plain = await readDesignTxt(page, 10, {});
  assert.equal(Object.hasOwn(plain, "edit_source_id"), false);
  field.value = "a".repeat(64);
  const edit = await readDesignTxt(page, 10, {});
  assert.equal(edit.edit_source_id, field.value);
  assert.equal(edit.content_base64, plain.content_base64);
});
