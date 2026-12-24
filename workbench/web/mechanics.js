"use strict";

function currentGddSources(history) {
  // AD-6, ADR-0031. A late recovery may be newer than an accepted TXT but is still history.
  return history.filter(item => !item.edit_blocked);
}

function gddChoiceKey(item) {
  return JSON.stringify([item.id, item.revision, item.filename, item.kind, item.task_id]);
}

function gddChoiceOption(document, item, candidate = "生成候选 ") {
  const option = document.createElement("option");
  option.value = item.id;
  option.dataset.choice = gddChoiceKey(item);
  option.textContent = "v" + item.revision + " · " + item.filename +
    (item.kind === "generated" && item.task_id ? " · " + candidate + item.task_id.slice(0, 8) : "");
  return option;
}

function retainedGddChoice(field, choices) {
  const key = field.selectedOptions[0]?.dataset.choice;
  return choices.find(item => gddChoiceKey(item) === key)?.id || "";
}

function renderGddEditSources(document, request, choices) {
  const row = document.getElementById("gdd-edit-source-row");
  const field = document.getElementById("gdd-edit-source");
  const owner = request ? JSON.stringify([request.projectId, request.selection]) : "";
  const signature = JSON.stringify(choices.map(gddChoiceKey));
  if (field.dataset.owner === owner && field.dataset.sources === signature) return;
  const selected = field.dataset.owner === owner ? retainedGddChoice(field, choices) : "";
  field.dataset.owner = owner;
  field.dataset.sources = signature;
  field.replaceChildren(field.options[0], ...choices.map(item => gddChoiceOption(document, item)));
  field.value = selected;
  row.hidden = !choices.length;
}

async function encodeTxtFile(file, maxInputBytes, intakeErrors) {
  if (!file) throw new Error("请选择 TXT 文件。");
  if (!file.name.toLowerCase().endsWith(".txt")) throw new Error(intakeErrors.unsupported_format);
  if (file.size > maxInputBytes) throw new Error(intakeErrors.input_too_large);
  let bytes;
  try {
    bytes = new Uint8Array(await file.arrayBuffer());
  } catch {
    throw new Error("无法读取所选文件。请重新选择 TXT 文件。");
  }
  const chunks = [];
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    chunks.push(String.fromCharCode(...bytes.subarray(offset, offset + 8192)));
  }
  return { filename: file.name, content_base64: btoa(chunks.join("")) };
}

async function readDesignTxt(document, maxInputBytes, intakeErrors) {
  const file = document.getElementById("txt-file").files[0];
  const source = document.getElementById("gdd-edit-source").value;
  const payload = await encodeTxtFile(file, maxInputBytes, intakeErrors);
  return { kind: "txt", ...payload, ...(source ? { edit_source_id: source } : {}) };
}

function mechanicsHistoryPicker(document, onChange) {
  const field = document.createElement("select");
  field.dataset.mechanicsHistoryPicker = "";
  field.setAttribute("aria-label", "机制出处修订");
  field.hidden = true;
  let signature = "";
  field.addEventListener("change", onChange);

  return {
    field,
    selection() {
      return field.value ? { source_id: field.value, source_revision: Number(field.selectedOptions[0].dataset.revision) } : {};
    },
    update(result) {
      const snapshots = new Map(result.revision_history.map(item => [item.source_id, { ...item, label: "v" + item.revision }]));
      const origin = result.origin_source;
      snapshots.set(origin.source_id, { ...origin, label: "原始 v" + origin.revision });
      const currentId = result.source.source_id;
      if (field.value === currentId && !snapshots.has(currentId)) {
        snapshots.set(currentId, { ...result.source, label: "v" + result.source.revision });
      }
      field.hidden = snapshots.size < 2;
      const next = [...snapshots.keys()].join("/");
      if (next === signature) return;
      signature = next;
      const selected = field.value;
      const latest = document.createElement("option");
      latest.value = "";
      latest.textContent = "最新保存";
      field.replaceChildren(latest, ...[...snapshots.values()].sort((left, right) => left.revision - right.revision).map(item => {
        const option = document.createElement("option");
        option.value = item.source_id;
        option.textContent = item.label;
        option.dataset.revision = item.revision;
        return option;
      }));
      if (snapshots.has(selected)) field.value = selected;
    },
  };
}

function bindMechanicsControls(document, api, selectedProject, currentRequest, isCurrent, acceptTask) {
  const form = document.getElementById("mechanics-form");
  const source = document.getElementById("mechanics-source");
  const focus = document.getElementById("mechanics-focus");
  const note = document.getElementById("mechanics-note");
  const submit = form.querySelector("button");
  let displayed;
  let sourceSignature = "";

  function show(message = "") {
    note.textContent = message;
    note.hidden = !message;
  }

  function update() {
    const project = selectedProject();
    const request = currentRequest();
    if (request !== displayed) {
      displayed = request;
      sourceSignature = "";
      source.replaceChildren();
      form.reset();
      show();
    }
    const inputs = request?.mechanicsInputs || project?.design_inputs || [];
    const current = currentGddSources(inputs).filter(item=>!api.gddThread||api.gddThread()&&item.thread_id===api.gddThread()&&item.id===api.gddGuide?.()?.drafts?.[0]?.source_id);
    renderGddEditSources(document, request, current);
    const signature = JSON.stringify(current.map(gddChoiceKey));
    const changed = signature !== sourceSignature;
    if (changed) {
      const existing = source.options.length;
      const selected = retainedGddChoice(source, current);
      sourceSignature = signature;
      source.replaceChildren(...current.map(item => gddChoiceOption(document, item, "")));
      if (existing&&!api.gddThread) source.value = selected;
    }
    form.hidden = !request || !current.length;
    submit.disabled = !source.value || Boolean(request?.submittingMechanics);
    return changed;
  }

  async function dispatch(request, selection, required=false) {
    const project = selectedProject();
    if (!request || !isCurrent(request) || !selection.source_id || request.submittingMechanics) return;
    if (!currentGddSources(project.design_inputs).some(item => item.id === selection.source_id)) {
      if (required) throw new Error("GDD 来源已变化，请重新核对后提取。");
      show("GDD 来源已变化，请重新核对后提取。");
      return;
    }
    request.submittingMechanics = true;
    update();
    const key = "local01.mechanics." + JSON.stringify([request.projectId, selection]);
    try {
      const receipt = JSON.parse(sessionStorage.getItem(key)) || {
        operation_id: crypto.randomUUID(),
        base_revision: Math.max(project.revision, request.projectRevision ?? 0),
      };
      sessionStorage.setItem(key, JSON.stringify(receipt));
      const task = await api("/api/projects/execution/extract-mechanics", {
        name: request.name, project_id: request.projectId, ...selection, ...receipt, ...(api.gddThread&&{thread_id:api.gddThread()}),
      });
      if (task.project_id !== request.projectId || task.mechanics?.source_id !== selection.source_id
          || task.operation_id !== receipt.operation_id || task.base_revision !== receipt.base_revision) {
        throw new Error("提取回执与所选 GDD 不匹配。");
      }
      sessionStorage.removeItem(key);
      if (!isCurrent(request)) return;
      show();
      acceptTask(request, task);
      return task;
    } catch (error) {
      const rejected = error.code && error.status >= 400 && error.status < 500;
      if (rejected) sessionStorage.removeItem(key);
      const message = error.code === "mechanics_input_too_large"
        ? "自动分段后仍有内容超过单次 256 KiB 或所选模型的上下文预算。原稿已保留，请拆分过长的单行、精简修正内容或选择上下文更大的模型。"
        : rejected ? error.message : "提取结果待核对。可再次提交相同任务核对回执。";
      if (isCurrent(request)) show(message);
      if (required) throw new Error(message);
    } finally {
      request.submittingMechanics = false;
      if (isCurrent(request)) update();
    }
  }
  form.extractFull = async (projectId,source_id) => {
    const request = currentRequest(), panel = document.getElementById("rule-checks");
    if (!request || request.projectId!==projectId || request.submittingMechanics || api.operation?.role==="observer")
      throw new Error("请核对当前项目和操作权限。");
    return panel.runMechanics(request,source_id,async()=>{
      const task = await dispatch(request,{source_id,focus:""},true);
      if (!task?.task_id) throw new Error("未确认机制任务，请核对本版进度。");
      return task;
    },true);
  };
  source.addEventListener("change", update);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const request = currentRequest();
    const selection = {source_id:source.value, focus:focus.value.trim()};
    const assessment = document.getElementById("rule-checks");
    if (assessment?.confirmMechanics && !await assessment.confirmMechanics("提取机制",
        "使用模型额度从所选 GDD 提取机制并核对出处，原稿不变。","确认提取")) return;
    if (source.value!==selection.source_id || assessment?.assessmentBusy?.()) return;
    await dispatch(request,selection);
  });
  return { update, review: (request, result, taskId) => dispatch(request, {
    source_id: result.source.source_id, review_task_id: taskId,
  }) };
}

function renderMechanicsResult(document, result, discard, review) {
  const labels = {
    trigger: "触发", condition: "条件", result: "结果", constraint: "约束", feedback: "反馈",
    scope: "范围", exception: "例外", pillar: "支柱", core_loop: "核心循环",
    explicit: "原文", inferred: "推断", open: "待决定", discarded: "创作者已舍弃",
    needs_review: "待复查",
    anchor_changed: "原始出处所在行有改动",
    anchor_withdrawn: "原始出处所在行已撤回",
    anchor_ambiguous: "无法唯一定位原始出处",
    anchor_unverified: "无法核对原始出处",
    dependency_changed: "所依赖的规则待复查",
    quantity_definition_changed: "所依赖的参数定义待复查",
    possible_answer: "新版内容可能已回答此问题",
    connected_scope_changed: "相关规则或参数的适用范围已改动",
    withdrawn: "原文已撤回",
    source_rules_removed: "已接受版本中已无原有规则正文",
    source_anchor_removed: "原出处的完整规则段已删除",
    anchor_restored: "曾撤回的引文重新出现，待核对",
  };
  const status = document.createElement("li");
  status.dataset.mechanicsStatus = result.evidence_status;
  const source = result.source;
  const state = result.current_revision ? "当前已核对原文 " + result.verified_fact_count + " 条" : "历史提取";
  const origin = result.input_scope_source;
  const rowScope = result.input_scope?.kind === "table_row"
    ? " · " + (origin ? "原提取 v" + origin.revision + " " : "") + "规则行 " + result.input_scope.row_id : "";
  const successor = result.successor_task_id ? " · 后续复查 " + result.successor_task_id.slice(0, 8) : "";
  const pendingCount = result.pending_spans?.length ?? 0;
  const pending = pendingCount ? " · " + pendingCount + (result.current_revision ? " 行待核对" : " 行曾待核对") : "";
  status.textContent = "v" + source.revision + " · " + source.name + " · " + state + rowScope + successor + pending;
  if (result.current_revision && result.review_lines?.length) {
    const action = document.createElement("button");
    action.type = "button";
    action.className = "quiet";
    action.textContent = "复查修订内容";
    action.addEventListener("click", async () => {
      action.disabled = true;
      try { await review(result); } finally { action.disabled = false; }
    });
    status.append(" ", action);
  }
  if (pendingCount) status.append(renderMechanicsPending(document, result));
  const quantities = new Map(result.quantities.map(item => [item.id, item.label]));
  const dispositions = new Map(result.dispositions.map(item => [item.fact_id, item]));
  const rows = [status, ...result.mechanisms.map(mechanism => {
    const row = document.createElement("li");
    row.dataset.mechanismId = mechanism.id;
    const title = document.createElement("strong");
    title.textContent = mechanism.id + " · " + mechanism.title;
    const list = document.createElement("ul");
    row.append(title, list);
    for (const fact of mechanism.facts) {
      const entry = document.createElement("li");
      entry.dataset.factId = fact.id;
      const disposition = dispositions.get(fact.id);
      const factStatus = ["needs_review", "withdrawn"].includes(fact.evidence_status) || disposition
        ? fact.evidence_status : fact.status;
      entry.dataset.factStatus = factStatus;
      entry.dataset.evidenceStatus = fact.evidence_status;
      const detail = document.createElement("p");
      const value = labels[fact.review_reason] ?? fact.detail ?? fact.sources.map(reference => reference.excerpt).join(" / ");
      detail.textContent = labels[fact.kind] + " · " + labels[factStatus] + " · " + value;
      entry.append(detail);
      if (fact.quantity_id || fact.depends_on.length) {
        const relation = document.createElement("small");
        relation.textContent = [
          fact.quantity_id && "参数 " + quantities.get(fact.quantity_id) + " (" + fact.quantity_id + ")",
          fact.depends_on.length && "依赖 " + fact.depends_on.join("、"),
        ].filter(Boolean).join(" · ");
        entry.append(relation);
      }
      entry.append(...fact.sources.map(reference => mechanicsCitation(document, reference, result.line_context)));
      if (fact.evidence_status === "needs_review" && fact.review_sources?.length) {
        const remaining = document.createElement("small");
        remaining.textContent = "待复核出处";
        entry.append(remaining, ...fact.review_sources.map(reference => mechanicsCitation(document, reference, result.line_context)));
      }
      if (disposition) {
        const reason = document.createElement("p");
        reason.textContent = disposition.reason + " · " + disposition.created_utc;
        entry.append(reason);
      } else if (result.current_revision && fact.evidence_status !== "withdrawn") {
        entry.append(mechanicsDiscardForm(document, fact, discard));
      }
      list.append(entry);
    }
    return row;
  })];
  if (result.original) rows.push(renderMechanicsHistory(document, result));
  return rows;
}

function renderMechanicsPending(document, result) {
  const details = document.createElement("details");
  details.dataset.mechanicsPending = "";
  const summary = document.createElement("summary");
  summary.textContent = result.current_revision ? "待核对原文" : "历史待核对原文";
  const rows = document.createElement("ul");
  for (const [line, spans] of result.pending_spans) {
    const entry = document.createElement("li");
    entry.dataset.pendingLine = line;
    const text = result.line_context?.[line];
    const points = text === undefined ? [] : Array.from(text);
    const excerpts = spans.map(([start, end]) => points.slice(start, end).join("")).filter(Boolean);
    entry.textContent = "第 " + line + " 行" + (excerpts.length ? " · " + excerpts.join(" / ") : "");
    rows.append(entry);
  }
  details.append(summary, rows);
  return details;
}

function renderMechanicsHistory(document, result) {
  const row = document.createElement("li");
  const details = document.createElement("details");
  details.dataset.mechanicsHistory = "";
  const summary = document.createElement("summary");
  const source = result.original.source;
  summary.textContent = "原始提取 · v" + source.revision + " · " + source.name;
  const revisions = document.createElement("ul");
  for (const snapshot of result.revision_history) {
    const entry = document.createElement("li");
    entry.textContent = "重定位到 v" + snapshot.revision;
    const changes = snapshot.changes;
    if (changes) {
      entry.textContent += " · 新增 " + changes.added_lines + " 行 · 修改 " + changes.edited_lines + " 行 · 撤回 " +
        changes.withdrawn_lines + " 行";
    }
    revisions.append(entry);
  }
  revisions.hidden = !result.revision_history.length;
  const list = document.createElement("ul");
  for (const mechanism of result.original.mechanisms) {
    const entry = document.createElement("li");
    entry.textContent = mechanism.id + " · " + mechanism.title;
    for (const fact of mechanism.facts) {
      entry.append(...fact.sources.map(reference => mechanicsCitation(document, reference, result.original.line_context)));
    }
    list.append(entry);
  }
  details.append(summary, revisions, list);
  row.append(details);
  return row;
}

function mechanicsCitation(document, source, context) {
  const citation = document.createElement("details");
  citation.className = "mechanics-citation";
  const summary = document.createElement("summary");
  summary.textContent = source.name + " · v" + source.revision + " · 第 " + source.line + " 行" +
    " · " + source.excerpt;
  const location = document.createElement("small");
  location.textContent = "第 " + source.paragraph + " 段 · Unicode 码点 [" + source.start + ", " + source.end + ")";
  const line = document.createElement("pre");
  line.className = "source-text";
  line.textContent = source.line_text ?? context?.[source.line] ?? source.excerpt;
  citation.append(summary, location, line);
  return citation;
}

function mechanicsDiscardForm(document, fact, discard) {
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "舍弃此条";
  const form = document.createElement("form");
  const reason = document.createElement("input");
  reason.required = true;
  reason.maxLength = 360;
  reason.placeholder = "舍弃原因";
  reason.setAttribute("aria-label", "舍弃原因");
  const submit = document.createElement("button");
  submit.className = "quiet";
  submit.textContent = "保存舍弃决定";
  form.append(reason, submit);
  details.append(summary, form);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    submit.disabled = true;
    try {
      await discard(fact.id, reason.value);
    } finally {
      submit.disabled = false;
    }
  });
  return details;
}
