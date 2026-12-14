"use strict";

// AD-6, ADR-0031, ADR-0035. Exercise the browser request and receipt with no native dispatch.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const context = vm.createContext({});
vm.runInContext(readFileSync(path.join(__dirname, "../web/project-materials.js"), "utf8"), context);

test("keep original text while sending a separate initial display label and verifying its receipt", () => {
  for (const kind of ["design", "research"]) {
    const request = { kind, operation_id: "op", text: "Tide clock\n文件名：港口.md" };
    const sent = context.projectArtifactRequest(request);
    assert.equal(sent.text, "Tide clock");
    assert.equal(sent.artifact_filename, "港口.md");
    assert.equal(request.text, "Tide clock\n文件名：港口.md");
    assert.ok(context.matchesProjectArtifactRequest(request, sent));
    assert.equal(context.matchesProjectArtifactRequest(request, { ...sent, artifact_filename: "Other.md" }), false);
    assert.equal(context.projectArtifactRequest({ kind, text: "Filename: Anchor.md\nA\nB" }).text, "A\nB");
    for (const text of ["Filename: X.md", "Tide\n文件名：", "Tide\n文件名：X.md\nFilename: Y.md"]) {
      assert.throws(() => context.projectArtifactRequest({ kind, text }), { code: "invalid_artifact_request" });
    }
  }
  const chat = { text: "Tide clock\n文件名：港口.md" };
  assert.equal(context.projectArtifactRequest(chat), chat);
  assert.match(context.projectArtifactMessage({ code: "artifact_name_conflict" }), /尚未派工/);
});
