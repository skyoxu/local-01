"use strict";

function renderPillarResult(document, result, onSave, { pending = false, retry, readOnly = false } = {}) {
  function element(tag, value) {
    const node = document.createElement(tag);
    node.textContent = value;
    return node;
  }

  const { source, pillar_review } = result;
  const state = pending ? "待核对评审" : result.current_revision ? "当前评审" : "历史评审";
  const rows = [element("li", state + " · " + source.filename + " · v" + source.revision)];
  if (pending) {
    const message = element("li", "当前修订已变化，评审状态待核对。");
    const button = element("button", "重试核对");
    button.type = "button";
    button.className = "quiet";
    button.addEventListener("click", retry);
    message.append(button);
    rows.push(message);
  } else if (!readOnly && result.current_revision && !result.can_dispose) {
    rows.push(element("li", "这次评审的出处待复核。重新评审后可记录新决定。"));
  }
  for (const [key, label] of Object.entries(pillarAspects)) {
    const aspect = pillar_review.aspects[key];
    const row = document.createElement("li");
    row.dataset.pillarAspect = key;
    row.append(element("strong", label + " · " + pillarOutcomes[aspect.outcome]), element("p", aspect.reason));
    for (const item of aspect.findings) {
      const finding = document.createElement("section");
      finding.dataset.pillarFinding = item.id;
      if (key === "mechanic_fit") {
        const direction = { supports: "支持支柱", tension: "存在张力" }[item.direction] || "适配方向待核";
        finding.append(element("strong", direction));
      }
      finding.append(element("p", item.reason));
      if (item.candidate_wording) finding.append(element("p", "建议措辞 · " + item.candidate_wording));
      const list = document.createElement("ul");
      for (const ref of item.sources) {
        const evidence = document.createElement("li");
        const role = ref.entry_id ? pillarEvidenceKinds[ref.evidence_kind] : "出处分类待核";
        evidence.append(element("small", role + " · 原文 · " + ref.name +
          " · v" + ref.revision + " · 第 " + ref.line + " 行"));
        const excerpt = element("blockquote", ref.excerpt);
        excerpt.className = "source-text";
        evidence.append(excerpt);
        list.append(evidence);
      }
      finding.append(list);
      const decisions = (result.dispositions || []).filter(decision => decision.finding_id === item.id);
      if (decisions.length) {
        const timeline = document.createElement("ol");
        timeline.setAttribute("aria-label", "创作者决定历史");
        for (const decision of decisions) {
          const entry = element("li", pillarChoices[decision.choice] + " · " + decision.created_utc);
          entry.dataset.pillarDisposition = decision.receipt_id;
          entry.append(element("p", decision.reason));
          if (decision.after.wording) entry.append(element("p", "决定后的措辞 · " + decision.after.wording));
          if (decision.after.tension_scope) entry.append(element("p", "适用范围 · " + decision.after.tension_scope));
          timeline.append(entry);
        }
        finding.append(timeline);
      }
      const allowTension = key === "mechanic_fit" ? item.direction === "tension" :
        key === "cross_pillar_conflicts" && aspect.outcome === "tension" &&
          new Set(item.sources.filter(ref => ref.evidence_kind === "pillar" && ref.entry_id).map(ref => ref.entry_id)).size >= 2;
      const test = pillar_review.design_test;
      let options = item.candidate_wording ? { proposed_wording: item.candidate_wording } : {};
      if (test?.finding_id === item.id) {
        const block = document.createElement("div");
        block.dataset.pillarDesignTest = "";
        block.append(element("strong", "设计测试"), element("p", "选择一 · " + test.first_option),
          element("p", "选择二 · " + test.second_option), element("p", "建议 · " + test.recommendation),
          element("p", "可观察问题 · " + test.observable_question));
        if (test.mechanic_anchor) {
          const anchor = test.mechanic_anchor;
          block.append(element("p", "测试机制原文 · " + anchor.name + " · 第 " + anchor.line + " 行"),
            element("blockquote", anchor.excerpt));
        }
        finding.append(block);
        options = { first_option: test.first_option, second_option: test.second_option };
      }
      if (!readOnly && !pending && result.can_dispose) {
        finding.append(pillarChoiceForm(document, item, allowTension, options, onSave));
      }
      row.append(finding);
    }
    rows.push(row);
  }
  return rows;
}

const pillarChoices = { adopt: "采纳", modify: "改写", reject: "拒绝", retain_tension: "有意保留张力" };

function pillarChoiceForm(document, finding, allowTension, candidates, onSave) {
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "记录创作者决定";
  const form = document.createElement("form");
  const choose = document.createElement("select");
  choose.name = "choice";
  const options = Object.entries(candidates);
  for (const [value, label] of Object.entries(pillarChoices)) {
    if ((value === "retain_tension" && !allowTension) || (value === "adopt" && !options.length)) continue;
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    choose.append(option);
  }

  function field(label, name) {
    const node = document.createElement("textarea");
    node.name = name;
    node.rows = 2;
    node.maxLength = 1600;
    return attach(label, node);
  }

  function attach(label, node) {
    const wrapper = document.createElement("label");
    wrapper.append(label, node);
    form.append(wrapper);
    return { wrapper, node };
  }

  function enable(entry, enabled) {
    entry.wrapper.hidden = !enabled;
    entry.node.disabled = !enabled;
    entry.node.required = enabled;
  }

  attach("决定", choose);
  const candidate = document.createElement("select");
  candidate.name = "option_id";
  const prompt = document.createElement("option");
  prompt.value = "";
  prompt.textContent = "请选择方案";
  candidate.append(prompt);
  for (const [value, label] of options) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    candidate.append(option);
  }
  const adoption = attach("采纳方案", candidate);
  const reason = field("理由", "reason");
  const wording = field("修改后的措辞", "wording");
  const scope = field("保留张力的适用范围", "tension_scope");
  reason.node.required = true;
  const button = document.createElement("button");
  button.type = "submit";
  button.textContent = "保存决定";
  const note = document.createElement("p");
  note.setAttribute("role", "status");
  form.append(button, note);
  details.append(summary, form);

  function update() {
    enable(adoption, choose.value === "adopt");
    enable(wording, choose.value === "modify");
    enable(scope, choose.value === "retain_tension");
  }

  choose.addEventListener("change", update);
  update();
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    note.textContent = "";
    try {
      const fields = Object.fromEntries(new FormData(form));
      await onSave(finding, fields);
    } catch (error) {
      note.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return details;
}

async function submitPillarDisposition(api, request, task, result, finding, details, { canSave, isCurrent, refresh }) {
  if (!canSave()) return;
  const { source_id, revision: source_revision, sha256: source_sha256 } = result.source;
  const fields = {
    name: request.name, project_id: request.projectId, task_id: task.task_id, result_id: result.result_id,
    source_id, source_revision, source_sha256, finding_id: finding.id, ...details,
  };
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(fields)));
  if (!canSave()) return;
  const key = "local01.pillarDecision." + Array.from(new Uint8Array(digest)).join(".");
  const pending = sessionStorage.getItem(key);
  const operation_id = pending || crypto.randomUUID();
  sessionStorage.setItem(key, operation_id);
  let receipt;
  try {
    receipt = await api("/api/projects/execution/dispose-pillar-finding", { ...fields, operation_id });
  } catch (error) {
    if (!pending && error.status >= 400 && error.status < 500) sessionStorage.removeItem(key);
    throw error;
  }
  if (typeof receipt.receipt_id !== "string" || receipt.workspace_id !== task.workspace_id ||
      receipt.project_id !== fields.project_id || receipt.operation_id !== operation_id || receipt.task_id !== fields.task_id ||
      receipt.finding_id !== fields.finding_id || receipt.source_id !== source_id ||
      receipt.source_sha256 !== source_sha256 || receipt.source_revision !== source_revision ||
      receipt.result_id !== fields.result_id || receipt.choice !== fields.choice || receipt.reason !== fields.reason ||
      (fields.choice === "adopt" && receipt.after?.option_id !== fields.option_id)) {
    throw new Error("决定回执与所选评审或原文不匹配。");
  }
  if (!isCurrent(request) || !await refresh(receipt)) {
    throw new Error("决定已保存，历史待刷新。以相同内容重试可核对回执。");
  }
  sessionStorage.removeItem(key);
}

// AD-10. Reuse the same finding form and exact disposition receipt in Studio and task history.
function renderEvidenceReview(document, panel, job, list, api, openRequest, isCurrent, load) {
  const request = openRequest(), result = job.review;
  const task = { task_id: job.task_id, workspace_id: panel.evidence?.workspace_id };
  function current() {
    const view = panel.evidence;
    if (!request || !isCurrent(request) || view?.project_id !== request.projectId ||
        view.workspace_id !== task.workspace_id || job.source_id !== view.source?.id ||
        job.version_id !== view.save_evidence?.version_id) return;
    return view.save_evidence.jobs.find(candidate => candidate.event_id === job.event_id &&
      candidate.task_id === job.task_id && candidate.review?.result_id === result.result_id)?.review;
  }
  const canSave = () => Boolean(current()?.can_dispose && list.isConnected);
  async function refresh(receipt) {
    await load({ force: true });
    return current()?.dispositions.some(saved => saved.receipt_id === receipt.receipt_id &&
      saved.operation_id === receipt.operation_id && saved.finding_id === receipt.finding_id);
  }
  const rows = renderPillarResult(document, result, (finding, fields) =>
    submitPillarDisposition(api, request, task, result, finding, fields, { canSave, isCurrent, refresh }));
  const key = JSON.stringify([task.workspace_id, request?.projectId, job.event_id, task.task_id,
    result.result_id, result.can_dispose, result.current_revision]);
  if (key !== list.dataset.reviewKey) {
    list.dataset.reviewKey = key;
    list.replaceChildren(...rows);
    return;
  }
  // Findings are immutable within this review. Leave other live form nodes and their focus intact.
  const prior = new Map([...list.querySelectorAll("[data-pillar-finding]")].map(node =>
    [node.dataset.pillarFinding, node]));
  const receipts = node => [...node.querySelectorAll("[data-pillar-disposition]")].map(entry =>
    entry.dataset.pillarDisposition).join(",");
  for (const row of rows) {
    for (const finding of row.querySelectorAll("[data-pillar-finding]")) {
      const previous = prior.get(finding.dataset.pillarFinding);
      if (previous && receipts(previous) !== receipts(finding)) previous.replaceWith(finding);
    }
  }
}
