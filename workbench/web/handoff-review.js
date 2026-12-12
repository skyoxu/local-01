"use strict";

// The paired service owns review identity and eligibility (AD-1, AD-5, ADR-0032).
const handoffRefreshInterval = 5000;
const handoffRefreshTimeout = 15000;
const blankHandoffSelection = () => ({
  mechanics_result_id: null, mechanic_ids: [], pillar_result_id: null, ux_result_id: null,
});

function matchHandoffReview(view, request, workspaceId, minimumRevision) {
  const actual = view.combination?.selection;
  return view.workspace_id === workspaceId && view.project_id === request.project_id &&
    view.project_name === request.name && Number.isSafeInteger(view.project_revision) &&
    view.project_revision >= minimumRevision && (view.source?.id ?? null) === request.source_id &&
    (view.source?.revision ?? null) === request.source_revision &&
    (request.source_id === null ? view.review_id === null : /^[a-f0-9]{64}$/.test(view.review_id)) &&
    actual && ["mechanics_result_id", "pillar_result_id", "ux_result_id"].every(key => actual[key] === request[key]) &&
    Array.isArray(actual.mechanic_ids) && actual.mechanic_ids.length === request.mechanic_ids.length &&
    actual.mechanic_ids.every((id, index) => id === request.mechanic_ids[index]);
}

function setHandoffOptions(document, picker, choices, value, placeholder) {
  const option = (id, label) => {
    const item = document.createElement("option");
    item.value = id;
    item.textContent = label;
    return item;
  };
  picker.replaceChildren(option("", placeholder), ...choices.map(([id, label]) => option(id, label)));
  picker.value = value ?? "";
  picker.disabled = !choices.length;
}

// Only handoff state uses the origin's durable storage. Pairing remains tab-scoped.
function readHandoffStorage(key) {
  try {
    const durable = localStorage.getItem(key);
    if (durable !== null) return durable;
    const legacy = sessionStorage.getItem(key);
    if (legacy !== null) writeHandoffStorage(key, legacy);
    return legacy;
  } catch {
    return sessionStorage.getItem(key);
  }
}

function writeHandoffStorage(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    sessionStorage.setItem(key, value);
    return;
  }
  sessionStorage.removeItem(key);
}

function clearHandoffStorage(key) {
  try {
    localStorage.removeItem(key);
  } catch {
    // The operation may have been recorded using the tab fallback.
  }
  sessionStorage.removeItem(key);
}

function bindHandoffReview(document, api, selectedProject, selectionToken, workspaceIdentity, observedRevision) {
  const byId = id => document.getElementById(id);
  const panel = byId("handoff-review");
  const sources = byId("handoff-source");
  const evidence = byId("handoff-evidence-selection");
  const mechanics = byId("handoff-mechanics-result");
  const mechanicGroup = byId("handoff-mechanics");
  const mechanicOptions = byId("handoff-mechanic-options");
  const pillars = byId("handoff-pillars-result");
  const ux = byId("handoff-ux-result");
  const note = byId("handoff-review-note");
  const output = byId("handoff-review-output");
  const lastH1 = byId("summary-last-h1");
  let scope;
  const decisions = ["return", "defer"].map(kind => bindHandoffDecision(document, api, () => scope, load, kind));
  const isSelected = active => scope === active && active.workspaceId === workspaceIdentity() &&
    active.selection === selectionToken() && selectedProject()?.id === active.projectId;
  const isCurrent = (active, view) => isSelected(active) && active.view === view &&
    view.project_revision >= observedRevision(selectedProject());
  const confirmation = bindHandoffConfirmation(document, api, () => scope, isCurrent, () => load());
  const archive = bindHandoffExport(document, api, () => scope, isSelected);
  const updateActions = () => {
    decisions.forEach(decision => decision.update());
    confirmation.update();
    archive.update();
  };

  function message(text = "") {
    note.textContent = text;
    note.hidden = !text;
  }

  function picks(view) {
    const choices = view.combination.choices;
    const selected = view.combination.selection;
    const title = item => item.task_id + " · " + item.result_id;
    setHandoffOptions(document, sources, view.source_choices.map(item => [
      item.id, item.filename + " · v" + item.revision,
    ]), view.source?.id, view.source_choices.length ? "选择当前 GDD" : "暂无当前 GDD");
    setHandoffOptions(document, mechanics, choices.mechanics.map(item => [item.result_id, title(item)]),
      selected.mechanics_result_id, "选择机制提取");
    setHandoffOptions(document, pillars, choices.pillars.map(item => [item.result_id, title(item)]),
      selected.pillar_result_id, "选择支柱评审");
    setHandoffOptions(document, ux, choices.ux.map(item => [item.result_id, title(item)]),
      selected.ux_result_id, "仅使用 GDD");
    const extraction = choices.mechanics.find(item => item.result_id === selected.mechanics_result_id);
    mechanicOptions.replaceChildren(...(extraction?.mechanics ?? []).map(item => {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = item.id;
      input.checked = selected.mechanic_ids.includes(item.id);
      label.append(input, document.createTextNode(" " + item.title + " · " + item.id));
      return label;
    }));
    mechanicGroup.hidden = !extraction;
    evidence.hidden = !view.source;
  }

  function storageKey(active) {
    return "local01.handoff.selection." + active.workspaceId + "." + active.projectId;
  }

  function clearReview(active, text) {
    active.view = null;
    document.getElementById("project-flow")?.observe?.({ review: null });
    updateActions();
    output.replaceChildren();
    sources.disabled = true;
    evidence.disabled = true;
    message(text);
  }

  function viewKey(view) {
    // The ID binds the selected materials and evidence. The available choices and H1 baseline can change separately.
    return JSON.stringify([view.review_id, view.project_revision, view.source_choices, view.combination.choices,
      view.comparison.baseline, view.comparison.status, view.review_items, view.defer_targets, view.defer_portfolio_target_id]);
  }

  async function load(selection = scope?.wanted, feedback = "") {
    const active = scope;
    if (!active) return;
    const revision = active.revision;
    const turn = ++active.turn;
    const chosen = selection ?? { source_id: null, source_revision: null, ...blankHandoffSelection() };
    const current = () => scope === active && active.turn === turn &&
      active.workspaceId === workspaceIdentity() && active.selection === selectionToken() &&
      selectedProject()?.id === active.projectId && observedRevision(selectedProject()) === revision;
    const keepView = chosen === active.wanted && active.view?.project_revision >= revision;
    active.wanted = chosen;
    active.pending = turn;
    if (!keepView) clearReview(active, "正在读取审阅");
    const request = { ...chosen, name: active.name, project_id: active.projectId };
    let expired = false;
    const deadline = setTimeout(() => {
      expired = true;
      if (current()) {
        clearReview(active, "审阅刷新超时，请重试。");
        lastH1.textContent = "读取失败";
      }
    }, handoffRefreshTimeout);
    try {
      const view = await api("/api/projects/handoff/review", request);
      if (!current() || expired) return;
      if (!matchHandoffReview(view, request, active.workspaceId, Math.max(revision, active.latestRevision ?? 0))) {
        throw new Error("审阅响应与当前项目、原稿或审阅组合不匹配。");
      }
      active.latestRevision = view.project_revision;
      const key = viewKey(view);
      if (!active.view || active.viewKey !== key) {
        const baseline = view.comparison.baseline;
        lastH1.hidden = !baseline;
        let exported;
        try { exported = readHandoffStorage(handoffExportKey(active)); } catch { /* Optional display hint. */ }
        document.getElementById("project-flow")?.observe?.({ review: view, exported });
        lastH1.textContent = baseline ? "v" + baseline.project_revision + " · " + baseline.creator +
          " · " + baseline.confirmed_utc : "尚无 H1";
        renderHandoffReview(document, output, view);
        picks(view);
        evidence.disabled = false;
        active.view = view;
        // Draft refresh can clear the visible review while the last verified H1 remains the download target.
        active.confirmationBaseline = baseline;
        active.viewKey = key;
        updateActions();
        message(feedback);
        try {
          writeHandoffStorage(storageKey(active), JSON.stringify(chosen));
        } catch {
          // A storage error cannot invalidate a freshly observed review.
        }
      }
    } catch (error) {
      if (!current() || expired) return;
      if (chosen.source_id !== null && error.code === "gds_source_mismatch") {
        return load(null, "该 GDD 已不在当前项目的可选组合中。请重新选择原稿。");
      } else if (chosen.source_id !== null && error.code === "review_evidence_mismatch" &&
          (chosen.mechanics_result_id || chosen.pillar_result_id || chosen.ux_result_id)) {
        return load({ source_id: chosen.source_id, source_revision: chosen.source_revision, ...blankHandoffSelection() },
          "原证据组合已变化。请重新选择审阅材料。");
      } else {
        clearReview(active, error.message);
        lastH1.textContent = "读取失败";
      }
    } finally {
      clearTimeout(deadline);
      if (active.pending === turn) {
        active.pending = null;
        active.nextRefresh = performance.now() + handoffRefreshInterval;
      }
    }
  }

  function update() {
    const project = selectedProject();
    const selection = selectionToken();
    const workspaceId = workspaceIdentity();
    panel.hidden = !project || !workspaceId;
    if (panel.hidden || scope?.projectId !== project.id || scope?.selection !== selection ||
        scope?.workspaceId !== workspaceId) {
      scope = project && workspaceId ? { projectId: project.id, name: project.name, selection, workspaceId,
        revision: observedRevision(project), turn: 0 } : null;
      panel.open = false;
      output.replaceChildren();
      setHandoffOptions(document, sources, [], null, "读取当前 GDD");
      evidence.hidden = true;
      message();
      lastH1.hidden = true;
      lastH1.textContent = scope ? "读取中" : "";
      updateActions();
      if (!scope) return;
      try {
        const saved = JSON.parse(readHandoffStorage(storageKey(scope)));
        if (saved && Array.isArray(saved.mechanic_ids)) {
          const fields = ["source_id", "source_revision", ...Object.keys(blankHandoffSelection())];
          scope.wanted = Object.fromEntries(fields.map(key => [key, saved[key]]));
        }
      } catch {
        // A fresh selection is available when previous state cannot be read.
      }
      return load();
    }
    const revision = observedRevision(project);
    if (scope.revision !== revision) {
      scope.revision = revision;
      return load();
    }
    if (panel.open && !scope.pending && performance.now() >= scope.nextRefresh) return load();
  }

  function chooseEvidence(event) {
    const current = scope?.view?.source;
    if (!current) return;
    const ids = event.target === mechanics ? [] :
      [...mechanicOptions.querySelectorAll("input:checked")].map(input => input.value);
    if (ids.length > 64) {
      event.target.checked = false;
      message("每次最多选择 64 个机制。");
      return;
    }
    return load({ source_id: current.id, source_revision: current.revision, mechanic_ids: ids,
      mechanics_result_id: mechanics.value || null, pillar_result_id: pillars.value || null, ux_result_id: ux.value || null });
  }

  sources.addEventListener("change", () => {
    const source = scope?.view?.source_choices.find(item => item.id === sources.value);
    return load({ source_id: source?.id ?? null, source_revision: source?.revision ?? null, ...blankHandoffSelection() });
  });
  for (const control of [mechanics, mechanicOptions, pillars, ux]) control.addEventListener("change", chooseEvidence);
  byId("handoff-refresh").addEventListener("click", () => load());
  panel.addEventListener("toggle", () => {
    if (panel.open && scope && !scope.pending) return load();
  });
  return { update };
}
