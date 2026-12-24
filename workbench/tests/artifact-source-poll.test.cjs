// Exercise the actual task poller and form controls with controlled response order (AD-6, ADR-0031).
"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element } = require("./handoff-browser-fixture.cjs");

const tick = () => new Promise(resolve => setImmediate(resolve));
const original = { id: "old", kind: "recovered", filename: "gdd.txt", revision: 1 };
const generated = { id: "new", kind: "generated", filename: "gdd.md", revision: 2, task_id: "saved-task" };
const complete = (inputs, revision = 2, id = "harbor") => ({
  id, revision, design_inputs: inputs, design_inputs_complete: true,
});
function load(context, file) {
  vm.runInContext(readFileSync(join(__dirname, "../web", file + ".js"), "utf8"), context);
}

function page(withUpload = false, transport) {
  const elements = new Map(), sent = [], replies = [], timers = new Set(), storage = new Map();
  const get = id => {
    if (!elements.has(id)) {
      const field = new Element(id);
      field.reset = field.focus = () => {};
      if (id.endsWith("-form")) field.append(new Element("button"));
      Object.defineProperties(field, {
        options: { get: () => field.children },
        selectedOptions: { get: () => field.children.filter(item => item.value === field.value) },
      });
      field.replaceChildren = (...children) => {
        field.children = children;
        field.value = children[0]?.value || "";
      };
      elements.set(id, field);
    }
    return elements.get(id);
  };
  get("gdd-edit-source").append(new Element("option"));
  const document = { getElementById: get, querySelector: get, createElement: tag => new Element(tag) };
  const api = async (route, body) => {
    if (withUpload && route === "/api/opencode/login") return {workspace_id: "home", status: "connected"};
    if (withUpload && route === "/api/projects") return {root_id: "root", projects: [{name: "harbor"}]};
    if (withUpload && route === "/api/projects/open") return {project: {
      ...complete([original, generated]), name: "harbor", options: {}, status: "ready",
    }};
    if (route === "/api/execution/gds-catalog") return {
      entries: ["gds-gdd", "gds-prd", "gds-create-narrative"].map(id => ({ id, available: true, route: "adapted" })),
    };
    if (route.endsWith("/events")) return new Promise(resolve => replies.push({ body, resolve }));
    if (route.endsWith("/answer-previews")) return { project_id: body.project_id, workspace_id: "home", answers: [] };
    sent.push({ route, body });
    if (transport) return transport(route, body);
    return { project_id: body.project_id, task_id: "accepted" };
  };
  const controls = () => ({ update() {}, refresh() {}, render() {}, reset() {}, retryPillars() {}, refreshSources() {} });
  const context = vm.createContext({
    document, api, TextEncoder, bindExecutionHistory: controls, bindRuleChecks: controls,
    crypto: { randomUUID: () => "operation", subtle: { digest: async () => new ArrayBuffer(2) } },
    setTimeout(fn) { timers.add(fn); return fn; }, clearTimeout(fn) { timers.delete(fn); },
    sessionStorage: {
      getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
  });
  for (const file of ["gds", "execution-cursors", "execution-controls", "mechanics", "pillars", "execution"]) load(context, file);
  let current, ready, controller, selection = 0;
  if (withUpload) {
    document.querySelectorAll = () => [];
    get("intake-message").classList = { toggle() {} };
    Object.assign(context, {
      // ADR-0039. This fixture exercises upload and source selection with no model catalog.
      bindModelPicker: () => () => {}, bindLocalLogin() {},
      btoa, bindWorkbenchRequest: () => api, bindProjectProgress: () => () => {}, bindProjectList: controls,
      bindProjectChatPanels: controls, bindProjectOptions: () => ({ ...controls(), observe() {} }),
      bindInterview: controls, bindHandoffReview: controls, bindProjectChat: controls, bindProjectCreation() {},
      newerOptionState: () => null, projectStatusLabels: {}, renderProjectMaterials() {},
    });
    // ADR-0035. The upload controller is scoped to the authenticated operator.
    get("toggle-sidebar").setAttribute = () => {};
    storage.set("local01.activeProject", JSON.stringify({name: "harbor", root: "root", id: "harbor"}));
    const bind = context.bindExecution;
    context.bindExecution = (...args) => (controller = bind(...args));
    load(context, "workspace");
    ready = context.startOperator({workspace_id: "home"});
  } else {
    controller = context.bindExecution(document, api, () => current, () => selection, () => {}, () => {});
  }
  const render = (data, read) => {
    if (data.id !== current?.id) selection++;
    current = { ...data, options: {}, name: data.id, design_inputs: context.mergeDesignInputs(current, data, read) };
    controller.update();
  };
  if (!withUpload) render(complete([original, generated]));
  return {
    ready, context, get, controller, sent, storage, render,
    ids: () => Array.from(current.design_inputs, item => item.id),
    read: () => context.beginDesignRead(),
    async reply(inputs, extra = {}) {
      if (!replies.length) {
        const [timer] = timers;
        assert.ok(timers.delete(timer), get("execution-note").textContent);
        timer();
      }
      const { body, resolve } = replies.shift();
      const page = "cursor" in body ? { events: [] } : { tasks: [], before: null };
      resolve({ ...page, project_id: body.project_id, workspace_id: "home", project_revision: 2,
        cursor: 5, design_inputs: inputs, design_inputs_complete: true, ...extra });
      await tick();
    },
    select: (source, workflow = "gds-gdd") => controller.openWorkflow(workflow, "", source),
    submit: () => get("execution-form").trigger("submit"),
  };
}

test("only a fresh complete inspection may withdraw choices, even with unchanged revision and cursor", async () => {
  const p = page();
  await p.reply([original, generated]);
  assert.equal(await p.select(generated.id), true);
  for (const id of ["mechanics-source", "pillar-source", "gdd-edit-source"]) p.get(id).value = generated.id;
  for (const extra of [{ design_inputs_complete: false }, { design_inputs_complete: undefined },
    { design_inputs: undefined }, { project_revision: undefined }, { project_revision: 1 },
    { design_inputs: [{ id: "incomplete" }] }]) {
    await p.reply([], extra);
    assert.deepEqual(p.ids(), ["old", "new"]);
    assert.equal(p.get("gds-source").value, generated.id);
  }
  await p.reply([original]);
  assert.deepEqual(p.ids(), ["old"]);
  for (const id of ["gds-source", "mechanics-source", "pillar-source", "gdd-edit-source"]) {
    assert.equal(p.get(id).value, "", id);
    assert.ok(p.get(id).options.every(item => item.value !== generated.id));
  }
  assert.equal(await p.select(original.id), true);
  assert.equal(await p.select(generated.id), false);
  assert.equal(p.get("gds-source").value, "");
  await p.reply([]);
  assert.deepEqual(p.ids(), []);
  await p.reply([generated], { design_inputs_complete: false });
  assert.deepEqual(p.ids(), []);
  assert.deepEqual(p.sent, []);
});

test("an older poll or open response cannot revive withdrawn choices and project switches isolate callbacks", async () => {
  const p = page();
  const staleOpen = p.read();
  p.render(complete([original]));
  await p.reply([original, generated]);
  assert.deepEqual(p.ids(), ["old"]);
  await p.reply([]);
  p.render(complete([generated]), staleOpen);
  assert.deepEqual(p.ids(), []);
  p.render(complete([generated], 1));
  assert.deepEqual(p.ids(), []);
  p.render(complete([original], 1, "clock"));
  await p.reply([original], { project_revision: 1 });
  assert.deepEqual(p.ids(), ["old"]);
  assert.equal(await p.select(original.id), true);
  p.render(complete([generated]));
  p.render(complete([original], 1, "clock"));
  await p.reply([generated]);
  assert.deepEqual(p.ids(), ["old"]);
  assert.equal(p.get("gds-source").value, "");
  await p.reply([], { project_revision: 1 });
  assert.deepEqual(p.ids(), []);
});

test("history remains available for direct validation, with no silent promotion to an edit source", async () => {
  const p = page();
  await p.reply([{ ...original, edit_blocked: true }, generated]);
  assert.equal(p.get("gdd-edit-source").options.some(o => o.value === original.id), false);
  assert.equal(await p.select(original.id), true);
  const mode = p.get("gds-mode");
  mode.value = "validate";
  mode.trigger("change");
  await p.submit();
  assert.equal(p.sent.length, 1);
  assert.equal(p.sent[0].body.source_id, original.id);
  assert.equal(p.sent[0].body.base_revision, original.revision);
  assert.equal(p.sent[0].body.mode, "validate");
  assert.equal(await p.select(generated.id, "gds-prd"), true);
  await p.submit();
  assert.equal(p.sent.length, 2);
  assert.equal(p.sent[1].body.source_id, generated.id);
  assert.equal(p.sent[1].body.base_revision, generated.revision);
  await p.reply([]);
  await p.submit();
  assert.equal(p.sent.length, 2);
  assert.match(p.get("execution-note").textContent, /GDD/);
});

test("edit, mechanics and pillars use the service decision while late recovery remains readable", async () => {
  const p = page();
  const txt = { id: "accepted", kind: "intake", revision: 2, filename: "accepted.txt" };
  for (const revision of [2, 3]) {
    const recovered = { ...original, revision, edit_blocked: true };
    await p.reply([txt, recovered, { ...generated, revision }], { project_revision: revision });
    for (const id of ["gdd-edit-source", "mechanics-source", "pillar-source"]) {
      const choices = p.get(id).options.map(o => o.value).filter(Boolean);
      assert.deepEqual(choices, [txt.id, generated.id], id);
    }
    assert.equal(await p.select(original.id), true);
    assert.equal(p.get("gds-source").value, original.id);
  }
  assert.deepEqual(p.sent, []);
});

test("removal of a selected optional source cannot become a sourceless request", async () => {
  const p = page();
  await p.reply([original, generated]);
  assert.equal(await p.select(generated.id, "gds-create-narrative"), true);
  await p.reply([original]);
  await p.reply([original]);
  await p.submit();
  assert.deepEqual(p.sent, []);
  assert.match(p.get("execution-note").textContent, /GDD/);
  assert.equal(await p.select(original.id, "gds-create-narrative"), true);
  await p.submit();
  assert.equal(p.sent[0].body.source_id, original.id);
});

test("same-ID source changes refresh labels and retire selections before dispatch", async () => {
  const p = page();
  const txt = { id: "accepted", kind: "intake", revision: 1, filename: "accepted.txt" };
  await p.reply([txt, generated]);
  const ids = ["gds-source", "gdd-edit-source", "mechanics-source", "pillar-source", "portfolio-source"];
  for (const changed of [{ ...txt, filename: "renamed.txt" }, { ...txt, filename: "renamed.txt", revision: 2 }]) {
    assert.equal(await p.select(txt.id, "gds-prd"), true);
    for (const id of ids) p.get(id).value = txt.id;
    await p.reply([changed, generated]);
    for (const id of ids) {
      const field = p.get(id);
      assert.equal(field.value, "", id);
      const option = field.options.find(item => item.value === txt.id);
      assert.ok(option.textContent.endsWith("v" + changed.revision + " · " + changed.filename), id);
    }
    await p.submit();
    await p.get("mechanics-form").trigger("submit");
    await p.get("pillar-form").trigger("submit");
    assert.deepEqual(p.sent, []);
  }
  for (const id of ids) p.get(id).value = generated.id;
  await p.reply([txt, generated]);
  for (const id of ids) assert.equal(p.get(id).value, generated.id, id);
});

test("an upload still reading cannot use a renamed TXT even if its ID is selected again", async () => {
  const p = page(true);
  await p.ready;
  const txt = { id: "accepted", kind: "intake", revision: 2, filename: "accepted.txt" };
  await p.reply([txt]);
  const field = p.get("gdd-edit-source");
  field.value = txt.id;
  let finish;
  p.get("txt-file").files = [{ name: "edited.txt", size: 1,
    arrayBuffer: () => new Promise(resolve => { finish = resolve; }) }];
  p.get("txt-form").trigger("submit");
  await p.reply([{ ...txt, filename: "renamed.txt" }]);
  field.value = txt.id;
  finish(Uint8Array.of(65).buffer);
  await tick();
  assert.deepEqual(p.sent, []);
  assert.match(p.get("intake-message").textContent, /重新核对/);
});

test("a source revoked during the operation digest or in stale retry metadata is never dispatched", async () => {
  const p = page();
  await p.reply([original, generated]);
  assert.equal(await p.select(generated.id, "gds-create-narrative"), true);
  let finish;
  p.context.crypto.subtle.digest = () => new Promise(resolve => { finish = resolve; });
  const sending = p.submit();
  await p.reply([original]);
  finish(new ArrayBuffer(2));
  await sending;
  assert.deepEqual(p.sent, []);
  assert.equal(p.storage.size, 0);
  assert.match(p.get("execution-note").textContent, /GDD/);
  assert.equal(await p.select(original.id, "gds-prd"), true);
  p.storage.set("local01.executionRetry.harbor.0000", JSON.stringify({
    operation_id: "stale", workflow_id: "gds-prd", source_id: generated.id, base_revision: 2,
  }));
  p.context.crypto.subtle.digest = async () => new ArrayBuffer(2);
  await p.submit();
  assert.deepEqual(p.sent, []);
  assert.match(p.get("execution-note").textContent, /GDD/);
});

test("direct validation retains the preview through polling, rejects a mismatched retry and clears on change", async () => {
  const p = page();
  await p.reply([original, generated]);
  const digest = "a".repeat(64);
  assert.equal(await p.controller.openWorkflow("gds-gdd", "", original.id, digest), true);
  const mode = p.get("gds-mode");
  mode.value = "validate";
  mode.trigger("change");
  await p.reply([original, generated]);
  p.storage.set("local01.executionRetry.harbor.0000", JSON.stringify({
    operation_id: "old", workflow_id: "gds-gdd", mode: "validate", source_id: original.id,
    base_revision: original.revision, validation_sha256: "b".repeat(64),
  }));
  await p.submit();
  assert.deepEqual(p.sent, []);
  assert.match(p.get("execution-note").textContent, /刷新/);
  p.storage.clear();
  await p.submit();
  assert.equal(p.sent[0].body.validation_sha256, digest);
  assert.equal(p.sent[0].body.source_id, original.id);
  assert.equal(await p.select(generated.id), true);
  await p.submit();
  assert.equal(p.sent[1].body.validation_sha256, undefined);
});

test("a lagging event page does not erase the latest verified list", () => {
  const context = vm.createContext({});
  load(context, "gds");
  const project = complete([original, generated]);
  project.design_inputs = context.mergeDesignInputs(null, { ...project, cursor: 9 });
  const saved = project.design_inputs;
  for (const incoming of [{ ...complete([]), cursor: 8 }, { ...complete([]), revision: null },
    { ...complete([]), design_inputs_complete: false }, { ...complete([]), design_inputs: null }]) {
    assert.equal(context.mergeDesignInputs(project, incoming), saved);
  }
  assert.deepEqual(Array.from(context.mergeDesignInputs(project, { ...complete([]), cursor: 9 })), []);
});

// ADR-0035. Use the delivered transport and real retry slots, including the upload controller.
test("a late response after retirement retains the exact execution and intake operation IDs", async () => {
  for (const upload of [false, true]) {
    let release;
    const context = vm.createContext({fetch: route => route === "/api/projects" ?
      new Response(null, {status: 401}) : new Promise(resolve => {release = resolve;})});
    load(context, "workspace-request");
    const transport = context.bindWorkbenchRequest("original");
    const p = page(upload, transport);
    await p.ready;
    await p.reply([original, generated]);
    let pending;
    if (upload) {
      p.get("text-source").value = "Test source";
      p.get("text-source-form").trigger("submit");
    } else {
      assert.equal(await p.select(generated.id), true);
      let confirmations = 0;
      p.context.document.defaultView = { confirm(message) {
        assert.match(message, /已有 GDD/);
        return ++confirmations === 2;
      }};
      await p.submit();
      await tick();
      assert.equal(confirmations, 1);
      assert.equal(p.sent.length, 0);
      pending = p.submit();
    }
    await tick();
    const key = "local01." + (upload ? "intakeRetry" : "executionRetry") + ".harbor.0000";
    const id = p.sent[0].body.operation_id;
    assert.equal(JSON.parse(p.storage.get(key)).operation_id, id);
    await assert.rejects(transport("/api/projects"), error => error.status === 401);
    release(Response.json({project_id: "harbor", task_id: "late", source: {operation_id: id, base_revision: 2}}));
    await pending;
    await tick();
    assert.equal(JSON.parse(p.storage.get(key)).operation_id, id);
    assert.equal(p.sent.length, 1);
  }
});
