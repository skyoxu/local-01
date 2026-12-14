"use strict";

const pillarAspects = {
  individual_validation: "逐条结构校验", proposed_rewrite: "改写建议", whole_set_coverage: "整组覆盖",
  cross_pillar_conflicts: "支柱间冲突", additional_pillar: "补充支柱", mechanic_fit: "机制适配",
};
const pillarOutcomes = {
  sound: "结构清晰", issue: "发现问题", no_change: "无需改写", proposed: "有建议", covered: "已有覆盖",
  gap: "发现缺口", none_found: "未发现冲突", tension: "存在张力", no_gap: "无需补充", supports: "支持支柱",
  mixed: "既有支持也有张力", insufficient: "依据不足",
};
const pillarEvidenceKinds = { pillar: "支柱", premise: "设计前提", mechanic: "机制" };

function bindPillarControls(document, api, selectedProject, openRequest, isCurrent, acceptTask) {
  const form = document.getElementById("pillar-form");
  const source = document.getElementById("pillar-source");
  const note = document.getElementById("pillar-note");
  const submit = form.querySelector("button");
  let displayed;
  let choices = [];
  let signature = "";

  function show(message = "") {
    note.textContent = message;
    note.hidden = !message;
  }

  function update() {
    const request = openRequest();
    const project = selectedProject();
    if (request !== displayed) {
      displayed = request;
      signature = "";
      source.replaceChildren();
      show();
    }
    choices = currentGddSources(request?.mechanicsInputs || project?.design_inputs || []);
    const next = JSON.stringify(choices.map(gddChoiceKey));
    if (next !== signature) {
      signature = next;
      const existing = source.options.length;
      const selected = retainedGddChoice(source, choices);
      source.replaceChildren(...choices.map(item => gddChoiceOption(document, item)));
      if (existing) source.value = selected;
    }
    form.hidden = !request || !choices.length;
    const automatic = [...(request?.tasks?.values() ?? [])].some(task =>
      task.mechanics?.source_id === source.value || task.pillars?.source_id === source.value);
    submit.disabled = !source.value || automatic || Boolean(request?.submittingPillars);
    if (automatic) show("请在摘要查看本版机制的支柱评审。失败时可仅重试该项。");
    else if (submit.dataset?.automatic) show();
    if (submit.dataset) submit.dataset.automatic = automatic ? "yes" : "";
  }

  source.addEventListener("change", update);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const request = openRequest();
    const project = selectedProject();
    const selected = choices.find(item => item.id === source.value);
    if (!request || !isCurrent(request) || submit.disabled || request.submittingPillars || !selected) return;
    request.submittingPillars = true;
    update();
    show();
    const key = "local01.pillarReview." + request.projectId + "." + selected.id;
    try {
      const receipt = JSON.parse(sessionStorage.getItem(key)) || {
        operation_id: crypto.randomUUID(), base_revision: Math.max(project.revision, request.projectRevision ?? 0),
      };
      sessionStorage.setItem(key, JSON.stringify(receipt));
      const task = await api("/api/projects/execution/review-pillars", {
        name: request.name, project_id: request.projectId, source_id: selected.id, ...receipt,
      });
      if (task.project_id !== request.projectId || task.pillars?.source_id !== selected.id ||
          task.pillars.revision !== selected.revision || task.operation_id !== receipt.operation_id ||
          (request.workspaceId && task.workspace_id !== request.workspaceId)) {
        throw new Error("评审回执与所选项目和 GDD 不匹配。");
      }
      sessionStorage.removeItem(key);
      if (isCurrent(request)) acceptTask(request, task);
    } catch (error) {
      if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(key);
      if (isCurrent(request)) show(error.message);
    } finally {
      request.submittingPillars = false;
      if (isCurrent(request)) update();
    }
  });

  return { update };
}

// AD-6. Both companion originals must still belong to the same verified publication.
function matchesUxPair(pair, record, files) {
  const members = files?.filter(item => item.operation_id === pair.operation_id);
  return record?.publication === "current" && pair.artifacts?.length === 2 && members?.length === 2 &&
    ["DESIGN.md", "EXPERIENCE.md"].every(name => pair.artifacts.some(ref => ref.name === name &&
      members.some(item => item.publication === "current" && item.name === name && item.id === ref.id &&
        item.sha256 === ref.sha256 && item.base_revision === ref.revision)));
}

function bindDesignPortfolio(document, api, selectedProject, openRequest, isCurrent) {
  const panel = document.getElementById("design-portfolio");
  const source = document.getElementById("portfolio-source");
  const note = document.getElementById("portfolio-note");
  const output = document.getElementById("portfolio-evidence");
  let displayed, signature, fingerprint, choices;

  async function load() {
    const request = openRequest();
    const selected = choices?.find(item => item.id === source.value);
    if (!request || !isCurrent(request) || !panel.open || !selected) return;
    const pairs = [...request.tasks.values()].filter(task => task.gds?.workflow_id === "gds-ux" &&
      task.gds.source_id === selected.id && task.status === "completed").map(task => task.operation_id);
    const key = JSON.stringify([selected.id, signature, pairs]);
    if (key === fingerprint) return;
    fingerprint = key;
    output.replaceChildren();
    note.hidden = false;
    note.textContent = "正在读取原文资料";
    const valid = () => isCurrent(request) && panel.open && key === fingerprint && source.value === selected.id;
    try {
      const result = await api("/api/projects/execution/design-portfolio", {
        name: request.name, project_id: request.projectId, source_id: selected.id, source_revision: selected.revision,
      });
      if (!valid()) return;
      if (result.project_id !== request.projectId || result.source.source_id !== selected.id ||
          result.source.revision !== selected.revision || (request.workspaceId && result.workspace_id !== request.workspaceId)) {
        throw new Error("所选 GDD 与资料回执不匹配。");
      }
      note.hidden = true;
      renderDesignPortfolio(document, output, result, readOriginal);
    } catch (error) {
      if (valid()) note.textContent = error.message;
    }

    async function readOriginal(pair, file) {
      if (!valid()) return null;
      const result = await api("/api/projects/execution/parent-result", {
        name: request.name, project_id: request.projectId, task_id: pair.task_id,
      });
      if (!valid()) return null;
      const record = result.history.find(entry => entry.result_id === pair.result_id);
      const original = result.artifacts?.find(item => item.id === file.id && item.name === file.name &&
        item.operation_id === pair.operation_id && item.base_revision === file.revision && item.sha256 === file.sha256);
      if (result.project_id !== request.projectId || result.task_id !== pair.task_id ||
          record?.selected_source?.id !== selected.id || typeof original?.markdown !== "string" ||
          !matchesUxPair(pair, record, result.artifacts)) {
        fingerprint = undefined;
        output.replaceChildren();
        note.hidden = false;
        note.textContent = "原件或配套文件已变化，请重新核对 UX 两件套。";
        throw new Error(note.textContent);
      }
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(original.markdown));
      const verified = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
      if (verified !== file.sha256) throw new Error("原件校验失败。");
      return valid() ? original.markdown : null;
    }
  }

  function update() {
    const request = openRequest();
    if (request !== displayed) {
      displayed = request;
      signature = undefined;
      fingerprint = undefined;
      panel.open = false;
      output.replaceChildren();
      note.hidden = true;
    }
    const project = selectedProject();
    const all = request?.mechanicsInputs || project?.design_inputs || [];
    const active = new Set(currentGddSources(all).map(item => item.id));
    choices = [...all].reverse();
    const next = JSON.stringify(choices.map(item => [gddChoiceKey(item), active.has(item.id)]));
    if (signature !== next) {
      const existing = signature !== undefined && source.options.length;
      const selected = retainedGddChoice(source, choices);
      signature = next;
      source.replaceChildren(...choices.map(item => {
        const option = gddChoiceOption(document, item, "");
        option.textContent = (active.has(item.id) ? "当前" : "历史") + " · " + option.textContent;
        return option;
      }));
      if (existing) source.value = selected;
      else if (active.size) source.value = choices.find(item => active.has(item.id)).id;
      if (!source.value) {
        fingerprint = undefined;
        output.replaceChildren();
        note.hidden = true;
      }
    }
    panel.hidden = !request || !choices.length;
    load();
  }

  panel.addEventListener("toggle", () => { if (panel.open) load(); else fingerprint = undefined; });
  source.addEventListener("change", load);
  return { update };
}

function renderDesignPortfolio(document, output, view, readOriginal) {
  function node(tag, value) {
    const item = document.createElement(tag);
    item.textContent = value;
    return item;
  }

  function excerpts(refs) {
    const list = document.createElement("ul");
    for (const ref of refs) {
      const row = document.createElement("li");
      const quote = node("blockquote", ref.excerpt);
      quote.className = "source-text";
      row.append(node("small", ref.name + " · v" + ref.revision + " · 第 " + ref.line + " 行"), quote);
      list.append(row);
    }
    return list;
  }

  const current = view.evidence_status === "current";
  const gdd = node("p", (current ? "当前 GDD" : "历史 GDD") + " · " + view.source.filename + " · v" + view.source.revision);
  gdd.dataset.portfolioStatus = view.evidence_status;
  output.append(gdd, node("small", "SHA-256 " + view.source.sha256));
  for (const [key, label] of Object.entries({ visual: "视觉方向原文", interaction: "交互方向原文" })) {
    const section = document.createElement("section");
    section.dataset.portfolioSection = key;
    section.append(node("strong", label), view.gdd[key].length ? excerpts(view.gdd[key]) : node("p", "该修订暂无对应原文。"));
    output.append(section);
  }

  const options = view.ux_options;
  if (!options.length) {
    output.append(node("p", (current ? "当前" : "该修订") + "暂无经核对的 GDS UX 两件套。"));
    return;
  }
  const picker = document.createElement("select");
  picker.setAttribute("aria-label", "原生 GDS UX 两件套");
  for (const pair of options) {
    const option = node("option", "v" + pair.base_revision + " · " + pair.executor + " · " + pair.task_id.slice(0, 8));
    option.value = pair.task_id;
    picker.append(option);
  }
  const artifacts = document.createElement("div");
  function showPair() {
    const pair = options.find(item => item.task_id === picker.value);
    artifacts.replaceChildren();
    if (!pair) return;
    artifacts.append(node("p", "原生任务 " + pair.task_id + " · GDD v" + pair.base_revision));
    for (const file of pair.artifacts) {
      const section = document.createElement("section");
      section.dataset.uxArtifact = file.name;
      const original = document.createElement("details");
      original.append(node("summary", "查看原件"));
      const text = node("pre", "");
      text.className = "source-text";
      text.dataset.uxOriginal = "";
      original.append(text);
      let reading = false;
      original.addEventListener("toggle", async () => {
        if (!original.open || reading) return;
        reading = true;
        text.textContent = "正在读取原件";
        try {
          const content = await readOriginal(pair, file);
          if (content === null) return;
          text.textContent = content;
        } catch (error) {
          text.textContent = error.message;
        } finally {
          reading = false;
        }
      });
      const missing = file.name === "DESIGN.md" ? "暂无可定位的视觉摘录。" : "暂无可定位的交互摘录。";
      section.append(node("strong", file.name + " · v" + file.revision), node("p", "SHA-256 " + file.sha256),
        file.excerpts.length ? excerpts(file.excerpts) : node("p", missing), original);
      artifacts.append(section);
    }
  }
  picker.addEventListener("change", showPair);
  output.append(picker, artifacts);
  showPair();
}
