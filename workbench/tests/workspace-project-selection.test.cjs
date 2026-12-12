"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element } = require("./handoff-browser-fixture.cjs");

const tick = () => new Promise(resolve => setImmediate(resolve));

test("opening projects renders the main status and materials and updates the sidebar selection", async () => {
  const elements = new Map();
  const makeElement = tag => {
    const element = new Element(tag);
    element.reset = () => {};
    element.setAttribute = (name, value) => { element[name] = value; };
    element.classList = { toggle() {} };
    return element;
  };
  const get = id => {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
  };
  const storage = new Map([["local01.session", "fixture-session"]]);
  const projects = [
    { name: "Harbor", id: "harbor", status: "ready", revision: 2, design_source: "gdd.txt",
      design_preview: { status: "ready", text: "Harbor design." } },
    { name: "Clock", status: "needs_initialization" },
  ];
  const controller = () => ({ update() {} });
  const context = vm.createContext({
    document: { getElementById: get, querySelectorAll: () => [], createElement: makeElement },
    sessionStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    bindWorkbenchRequest: () => async (route, input) => {
      if (route === "/api/opencode/login") return { workspace_id: "home", status: "connected" };
      if (route === "/api/browser/identity") return { workspace_id: "home" };
      if (route === "/api/projects") return { root_id: "root", projects };
      assert.equal(route, "/api/projects/open");
      assert.equal(input.root_id, "root");
      return { project: projects.find(project => project.name === input.name) };
    },
    bindExecution: () => ({ ...controller(), observedRevision: project => project.revision }),
    bindProjectChatPanels: controller, bindProjectOptions: controller, bindInterview: controller,
    bindHandoffReview: controller, bindProjectChat: controller,
    newerOptionState: () => null, mergeDesignInputs: () => [],
  });
  for (const name of ["project-list.js", "workspace.js"]) {
    vm.runInContext(readFileSync(path.join(__dirname, "../web", name), "utf8"), context, { filename: name });
  }

  await tick();
  assert.equal(get("local01-chatgpt-login").hidden, true);
  const open = async index => {
    get("projects").children[index].children[0].trigger("click");
    await tick();
    assert.equal(get("app-error").hidden, true, get("app-error").textContent);
  };
  await open(0);
  assert.equal(get("active-title").textContent, "Harbor");
  assert.equal(get("active-note").textContent, "已就绪");
  assert.equal(get("summary-project").textContent, "Harbor");
  assert.equal(get("summary-revision").textContent, "v2");
  assert.equal(get("source-name").textContent, "gdd.txt");
  assert.equal(get("design-preview-text").textContent, "Harbor design.");
  assert.equal(get("projects").children[0].children[0]["aria-current"], "true");

  await open(1);
  assert.equal(get("active-note").textContent, "待初始化");
  assert.equal(get("summary-project").textContent, "Clock");
  assert.equal(get("initialize").hidden, false);
  assert.equal(get("projects").children[0].children[0]["aria-current"], "false");
  assert.equal(get("projects").children[1].children[0]["aria-current"], "true");
});

test("workflow slots distinguish optional, skipped, completed and in-progress work", () => {
  const context = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/project-list.js"), "utf8"), context);
  const list = new Element("ol");
  const select = context.bindProjectProgress({
    getElementById: id => { assert.equal(id, "project-flow"); return list; },
    createElement(tag) {
      const el = new Element(tag);
      el.setAttribute = (key, value) => { el[key] = value; };
      return el;
    },
  });
  const row = key => list.children.find(node => node.dataset.step === key);
  const research = { current: true, status: "completed" };
  const project = { id: "clock", status: "ready", option_state: { research_task: research } };
  select(project, 2, 1);
  assert.equal(list.children.length, 14);
  for (const [i, item] of list.children.entries()) {
    assert.equal(item.children[0].className, "flow-icon");
    assert.equal(item.children[2].textContent, String(i + 1) + ".");
  }
  assert.equal(row("research").children[1].textContent, "");
  assert.equal(row("research").dataset.status, "done");
  assert.equal(row("draft").children[1].textContent, "*");
  assert.equal(row("draft").dataset.status, "active");
  list.observe({ tasks: [{ base_revision: 2, gds: { workflow_id: "gds-create-narrative" }, status: "running" }] });
  assert.equal(row("narrative").dataset.status, "active");
  assert.equal(row("draft").dataset.status, "waiting");
  select({ id: "harbor", status: "ready", option_state: { choices: { research: { choice: "skipped" } } } }, 0, 2);
  assert.equal(row("research").dataset.status, "skipped");
  assert.equal(row("narrative").dataset.status, "waiting");
  assert.match(row("sign").children[3].textContent, /创作者签认（H1）/);
});

test("current review evidence gates workflow completion and historic H1 cannot complete a changed version", () => {
  const context = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/project-list.js"), "utf8"), context);
  const project = { id: "clock", status: "ready" };
  const baseline = { review_id: "saved", confirmation_id: "one" };
  const review = { project_id: project.id, project_revision: 4, source: {}, review_id: "current",
    combination: { mechanics: {}, pillars: {}, blockers: [{ code: "rule_evidence_required" }],
      ready_for_review: false }, comparison: { baseline } };
  const progress = (revision = 4, exported = "one") =>
    context.projectProgress(project, { revision, review, exported });
  assert.equal(progress().rules, "active");
  assert.equal(progress().sign, undefined);
  review.combination.blockers = [];
  review.combination.ready_for_review = true;
  assert.equal(progress().sign, "active");
  assert.equal(progress().export, undefined);
  baseline.review_id = review.review_id;
  assert.equal(progress(4, "another").export, "active");
  assert.equal(progress().sign, "done");
  assert.equal(progress().export, "done");
  assert.equal(progress(5).sign, undefined);
  assert.equal(progress(5).export, undefined);
});

test("new project dialog keeps failures editable and opens research only after a successful close", async () => {
  const context = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/project-list.js"), "utf8"), context);
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const dialog = get("new-project-dialog");
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
  const name = get("project-name");
  name.focus = () => { name.focused = true; };
  const selection = { value: "" };
  const form = get("project-form");
  form.elements = { namedItem: key => key === "project-research" && selection };
  form.reset = () => { name.value = selection.value = ""; };
  let requests = 0, research = 0;
  context.bindProjectCreation({ getElementById: get }, async (title, choice, report) => {
    requests++;
    assert.equal(choice, selection.value);
    if (title === "bad?") return report(new Error("invalid name"));
    return title === "Old" ? "exists" : "created";
  }, () => {
    assert.equal(dialog.open, false);
    research++;
  });
  const open = () => get("new-project").trigger("click");
  open();
  assert.ok(dialog.open && name.focused);
  name.value = "Canceled";
  get("cancel-project").trigger("click");
  assert.equal(dialog.open, false);
  assert.equal(requests, 0);
  open();
  assert.equal(name.value, "");
  name.value = "bad?";
  selection.value = "start";
  await form.trigger("submit");
  assert.ok(dialog.open && !name.disabled);
  assert.equal(get("project-form-error").textContent, "invalid name");
  assert.equal(name.value, "bad?");
  assert.equal(selection.value, "start");
  name.value = "New";
  const pending = form.trigger("submit");
  assert.equal(get("create-project").disabled, true);
  form.trigger("submit");
  await pending;
  assert.equal(requests, 2);
  assert.equal(research, 1);
  for (const [title, choice] of [["Old", "start"], ["Skip", "skip"], ["Later", ""]]) {
    open();
    name.value = title;
    selection.value = choice;
    await form.trigger("submit");
    assert.equal(dialog.open, false);
    assert.equal(research, 1);
  }
});
