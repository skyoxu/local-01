"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const crypto = require("node:crypto");

class Element {
  constructor(tagName = "") {
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.listeners = new Map();
    this.value = "";
    this.hidden = false;
    this.open = false;
  }

  querySelector(selector) {
    assert.equal(selector, "button");
    return this.children[0];
  }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  addEventListener(type, listener) { this.listeners.set(type, listener); }
  querySelectorAll(selector) {
    if (selector.startsWith(":scope > details")) return [];
    assert.equal(selector, "input:checked");
    return this.children.map(label => label.children[0]).filter(item => item.checked);
  }
  trigger(type, target = this) { return this.listeners.get(type)?.({ target, preventDefault() {} }); }
}

const text = node => [node.textContent, ...node.children.map(text)].filter(Boolean).join(" ");

function harness() {
  const elements = new Map();
  const storage = new Map();
  let tabStorage = new Map();
  const browserStorage = getMap => ({
    setItem: (key, value) => getMap().set(key, value), getItem: key => getMap().get(key) ?? null,
    removeItem: key => getMap().delete(key),
    get length() { return getMap().size; },
    key: index => [...getMap().keys()][index] ?? null,
  });
  const durable = browserStorage(() => storage);
  const downloads = [];
  const urls = new Map();
  const document = {
    body: new Element("body"),
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, new Element());
      return elements.get(id);
    },
    createElement(tag) {
      const node = new Element(tag);
      if (tag === "a") {
        node.click = () => downloads.push({ name: node.download, blob: urls.get(node.href) });
        node.remove = () => { document.body.children = document.body.children.filter(child => child !== node); };
      }
      return node;
    },
    createTextNode(value) {
      const node = new Element("#text");
      node.textContent = value;
      return node;
    },
  };
  const requests = [];
  let project = { id: "one", name: "Harbor", status: "ready", revision: 4 };
  let generation = 0;
  let now = 0;
  const deadlines = new Map();
  const api = (route, body, options) => new Promise((resolve, reject) => requests.push({ route, body, options, resolve, reject }));
  api.operation = {role: "operator", can_confirm: true}; // Controlled owner proof only (ADR-0035).
  const context = vm.createContext({
    document, api, project: () => project, selection: () => generation, workspace: () => "workspace-1",
    revision: item => item.revision,
    crypto, TextEncoder, AbortSignal, Blob,
    URL: {
      createObjectURL(blob) {
        const url = "blob:fixture/" + crypto.randomUUID();
        urls.set(url, blob);
        return url;
      },
      revokeObjectURL: url => urls.delete(url),
    },
    performance: { now: () => now },
    setTimeout(callback, delay) { deadlines.set(callback, now + delay); return callback; },
    clearTimeout: callback => deadlines.delete(callback),
    sessionStorage: browserStorage(() => tabStorage),
    localStorage: durable,
    ruleCheckStatus: { stale: "待复查" },
    renderRuleChecks(_document, element, evidence) {
      element.textContent = Object.keys(evidence.layers).join(" ");
    },
    renderPillarResult(_document, _result, _save, options) {
      assert.equal(options.readOnly, true);
      const node = new Element("li");
      node.textContent = "Read-only pillar evidence";
      return [node];
    },
  });
  for (const script of ["handoff-review-view.js", "handoff-decisions.js", "handoff-confirmation-records.js", "handoff-confirmation.js", "handoff-export.js", "handoff-review.js"]) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, "../web", script), "utf8"), context, { filename: script });
  }
  const bind = () => vm.runInContext("bindHandoffReview(document, api, project, selection, workspace, revision)", context);
  return { controller: bind(), bind, requests, downloads, urls, get: id => document.getElementById(id), storage, document, api,
    durable,
    get session() { return tabStorage; },
    newTab() { tabStorage = new Map(); return bind(); },
    change(id, name, revision) { project = { id, name, revision, status: "ready" }; generation++; },
    revise(revision) { project = { ...project, revision }; },
    advance(ms) {
      now += ms;
      for (const [callback, deadline] of deadlines) {
        if (deadline > now) continue;
        deadlines.delete(callback);
        callback();
      }
    } };
}

function response(request, extra = {}) {
  const payload = request.body;
  const choice = { id: "gdd", revision: 2, filename: "design.md" };
  const alternate = { id: "other-gdd", revision: 3, filename: "alternate.md" };
  const source = [choice, alternate].find(item => item.id === payload.source_id) ?? null;
  const combined = { ready_for_review: false, blockers: [{ code: "rule_evidence_required", layer: "G3",
    status: "stale", reason: "Branch evidence is stale." }], mechanics: null, pillars: null,
  direction: { gdd: { visual: [], interaction: [] }, ux: null }, choices: { mechanics: [], pillars: [], ux: [] },
  selection: Object.fromEntries(["mechanics_result_id", "mechanic_ids", "pillar_result_id", "ux_result_id"]
    .map(key => [key, payload[key]])) };
  return { workspace_id: "workspace-1", project_id: payload.project_id, project_name: payload.name,
    project_revision: 4, review_id: source ? "a".repeat(64) : null, source, source_choices: [choice, alternate],
    rule_evidence: { layers: { G1: {}, G2: {}, G3: {}, G4: {} }, receipt: null },
    documents: source ? [{ name: "design.md", document_id: "doc", sha256: "hash", size_bytes: 22,
      encoding: "utf-8", text: "<script>do not run</script>" }] : [],
    review_items: [], decisions: [], combination: combined, defer_portfolio_target_id: source ? "f".repeat(64) : null,
    comparison: { baseline: null, documents: [], locator_rebinds: [], sections: {}, status: "no_confirmation" },
    ...extra };
}

const passage = { item_id: "b".repeat(64), kind: "passage", label: "design.md:2",
  passage: { name: "design.md", line: 2, column: 3, start: 11, end: 21, excerpt: "Use a torch" } };

async function currentPassage(h, extra = {}) {
  const open = h.controller.update();
  h.requests.at(-1).resolve(response(h.requests.at(-1)));
  await open;
  h.get("handoff-source").value = "gdd";
  const select = h.get("handoff-source").trigger("change");
  const request = h.requests.at(-1);
  const view = response(request, { review_items: [passage], ...extra });
  request.resolve(view);
  await select;
  return view;
}

module.exports = { harness, response, currentPassage, passage, text, Element };
