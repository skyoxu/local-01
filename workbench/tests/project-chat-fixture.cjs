"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { subtle } = require("node:crypto").webcrypto;
const { Element } = require("./handoff-browser-fixture.cjs");

const tick = () => new Promise(resolve => setImmediate(resolve));

function browser(storage = new Map(), workspace = "workspace", studioNavigation, operator = false) {
  const elements = new Map();
  const calls = [];
  const timers = new Map();
  let sequence = 0;
  const opened = [];
  let approve = false;
  const focused = [];
  const scrolled = [];
  const location = { hash: "" };
  const windowEvents = new Map();
  const documentEvents = new Map();
  let project = { id: "a", name: "Harbor", revision: 4 };

  function makeElement(tag) {
    const node = new Element(tag);
    node.showModal = () => { node.open = true; };
    node.close = () => { node.open = false; };
    node.focus = () => focused.push(node);
    node.contains = target => target === node || node.children.includes(target);
    node.scrollIntoView = () => scrolled.push(node);
    node.setAttribute = (key, value) => { node[key] = value; };
    node.removeChild = child => { node.children.splice(node.children.indexOf(child), 1); };
    node.insertBefore = (child, anchor) => {
      if (node.children.includes(child)) node.removeChild(child);
      node.children.splice(anchor ? node.children.indexOf(anchor) : node.children.length, 0, child);
    };
    return node;
  }

  function get(id) {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
  }

  const context = vm.createContext({
    document: { getElementById: get, createElement: makeElement, createElementNS: (_, tag) => makeElement(tag),
      addEventListener: (type, listener) => documentEvents.set(type, listener),
      defaultView: { location, confirm: () => approve, addEventListener: (type, listener) => windowEvents.set(type, listener) } },
    api: (route, body) => new Promise((resolve, reject) => calls.push({ route, body, resolve, reject })),
    current: () => project, revision: item => item.revision, workspace: () => workspace,
    studioNavigation, openTask: (...args) => opened.push(args),
    Option: class { constructor(text, value) { Object.assign(this, { text, value }); } },
    TextEncoder, btoa: value => Buffer.from(value, "binary").toString("base64"),
    crypto: { randomUUID: () => "stable-operation", subtle },
    sessionStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    setTimeout: callback => { timers.set(++sequence, callback); return sequence; },
    clearTimeout: timer => timers.delete(timer),
  });
  for (const script of ["../../workbench-ui/src/live/agent-tabs.js", "mechanics.js", "gds.js", "research-resume.js", "execution-cursors.js", "execution-controls.js", "execution-session-history.js",
    "project-materials.js", "project-chat-guide.js", "project-chat-activities.js", "project-chat-composer.js", "project-chat-grill.js", "project-chat-children.js",
    "project-chat-resume.js", "conversation-dispatch.js", "conversation-state.js", "project-chat-view.js", "project-chat.js"]) {
    vm.runInContext(readFileSync(path.join(__dirname, "../web", script), "utf8"), context);
  }
  const panels = vm.runInContext("bindProjectChatPanels(document, current, revision)", context);
  if (typeof operator === "string") context.api.cacheScope = "." + operator;
  if (operator) context.api.operation = {role:"operator"};
  const chat = vm.runInContext("bindProjectChat(document, api, current, revision, workspace, openTask, " +
    (operator ? "undefined, undefined, () => 'root'" : "undefined") + ")", context);
  panels.update();
  const response = async (fields = {}) => {
    const call = calls.shift();
    assert.ok(call);
    call.resolve({ workspace_id: "workspace", project_id: call.body.project_id, thread_id: null, turns: [],
      main_thread_id: fields.thread_id || null, research: { choice: "undecided", generation: 0 },
      threads: [], ...fields });
    await tick();
    return call;
  };
  const poll = async () => {
    for (const [id, callback] of timers) {
      timers.delete(id);
      callback();
      break;
    }
    await tick();
  };
  return {
    chat, calls, opened, response, poll, focused, scrolled,
    recover(thread_id) {
      return context.api.recovery = context.conversationRecovery(context.api, () => "root",
        [{navigation:{project_id:"a",resume:{thread_id,selected:"4"}}}]);
    },
    get: suffix => get("project-chat" + suffix),
    element: get, approve() { approve = true; },
    clickOutside() { documentEvents.get("pointerdown")({ target: get("outside") }); },
    change(details) { project = { ...project, ...details }; },
    select(id, name) { project = { id, name, revision: 4 }; panels.update(); chat.update(); },
    hash(value) { location.hash = value; windowEvents.get("hashchange")(); },
  };
}

function turn(status, extra = {}) {
  return { thread_id: "thread-a", operation_id: "stable-operation", source_id: 3, sequence: 1,
    text: "<i>original</i>", task: { workspace_id: "workspace", project_id: "a", executor: "codex",
      status, session_id: "native-a" }, ...extra };
}

// ADR-0031: WebCrypto can finish after many event-loop turns on a busy host.
async function waitForChildRequest(page) {
  const deadline = performance.now() + 2000;
  while (!page.calls.length && performance.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 5));
  }
  assert.ok(page.calls.length, "Expected a child request after hashing the answer");
}

module.exports = {browser, turn, tick, waitForChildRequest};
