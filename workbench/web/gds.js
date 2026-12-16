"use strict";

// The approved public research route uses Codex cached search (AD-4, ADR-0031).
const OPENCODE_RESEARCH_NOTICE = "当前 OpenCode 无法运行公开领域研究。请在“项目执行器”选择 Codex，再提交研究主题。";

// AD-6, ADR-0031. A fresh inspection can withdraw a file without a project edit or a task event.
// Order the reads when they start. Keep the observation with the list across project object copies.
let designReadOrder = 0;
const designObservations = new WeakMap();
function beginDesignRead() { return ++designReadOrder; }

function mergeDesignInputs(current, incoming, order = beginDesignRead(), minimumRevision = 0) {
  const same = current?.id && current.id === incoming.id;
  const saved = same ? current.design_inputs ?? [] : [];
  const previous = designObservations.get(saved);
  const received = incoming.design_inputs;
  if (!Array.isArray(received)) return saved;
  if (incoming.design_inputs_complete !== true) {
    // A legacy partial update can refine legacy choices, never overwrite a verified snapshot.
    if (previous || incoming.design_inputs_complete === false) return saved;
    const known = new Map(saved.map(item => [item.id, item]));
    for (const item of received) if (item?.id) known.set(item.id, item);
    return [...known.values()];
  }
  const { revision, cursor } = incoming;
  if (!incoming.id || !Number.isSafeInteger(revision) ||
      revision < Math.max(minimumRevision, same ? current.revision ?? 0 : 0, previous?.revision ?? 0) ||
      order <= (previous?.order ?? 0) ||
      (cursor !== undefined && (!Number.isSafeInteger(cursor) || cursor < (previous?.cursor ?? 0)))) return saved;
  if (received.some(item => !item?.id || !item.filename || !Number.isSafeInteger(item.revision) ||
      item.revision < 0 || item.revision > revision || !["generated", "intake", "recovered"].includes(item.kind) ||
      (item.kind === "generated" && typeof item.task_id !== "string")) ||
      new Set(received.map(item => item.id)).size !== received.length) return saved;
  const next = [...received];
  designObservations.set(next, { revision, cursor: cursor ?? previous?.cursor, order });
  return next;
}

// Keep the audit and the conversation on the same read-only publication labels (AD-6, ADR-0031).
function executionResultRows(document, result, owner, chat = false) {
  const last = result.history?.at(-1);
  const artifacts = result.artifacts || [];
  const unverified = last?.publication === "unverified" || artifacts.some(a => a.publication === "unverified");
  const rows = [];
  function label(value) {
    const node = document.createElement(chat ? "p" : "li");
    node.textContent = value;
    rows.push(node);
  }
  if (unverified) label("待核对。请在项目摘要中核对原件、来源和配套文件，确认前仅供查阅。");
  if (!chat && typeof result.research_topic === "string") label("公开研究主题：" + result.research_topic);
  if (!chat && last?.delegation) label("已派工 " + last.delegation.workflow_id + " · " + last.delegation.child_task_id);
  for (const artifact of artifacts) {
    if (artifact.workspace_id !== owner.workspace_id || artifact.project_id !== owner.project_id ||
        artifact.task_id !== owner.task_id) throw new Error("报告归属与对话任务不匹配。");
    const heading = document.createElement(chat ? "h4" : "strong");
    const state = artifact.publication === "late" ? " · 迟到候选" :
      artifact.publication === "unverified" ? " · 待核对" : "";
    heading.textContent = artifact.name + " · v" + artifact.base_revision + state;
    const body = document.createElement("pre");
    body.className = "source-text";
    body.textContent = artifact.markdown;
    if (chat) rows.push(heading, body);
    else {
      const row = document.createElement("li");
      row.append(heading, body);
      rows.push(row);
    }
  }
  for (const record of Array.isArray(last?.records) ? last.records : []) {
    if (!record?.conclusion) continue;
    const locations = !chat && Array.isArray(record.sources) ? record.sources.filter(Boolean).map(source =>
      (source.name ? source.name + " · " : "") + "第 " + source.line + " 行") : [];
    label([record.conclusion, record.creator_action, locations.join("、")].filter(Boolean).join(" "));
  }
  if (chat && !unverified && Array.isArray(last?.citations)) {
    for (const url of last.citations) if (typeof url === "string") label(url);
  }
  return rows;
}

// AD-6, ADR-0031. Retain only a previously chosen exact input. Never silently replace a withdrawn version.
// Keep the object of a creation request aligned with guide_inputs.creates_gdd.
function guideCreatesGDD(text) {
  if (/头脑风暴|创意发散|brainstorm|核验|验证|validate|prd/i.test(text)) return false;
  const target = text.search(/设计稿|设计文档|gdd/i);
  if (target < 0) return false;
  const branch = text.search(/叙事|视觉|交互|\bnarrative\b|\bux\b/i);
  if (branch < 0) return true;
  const prefix = text.slice(0, target).trim();
  return /(?:新建|创建|生成|编写|制作|修改|完善|create|draft|write|generate)\s*(?:一份|一个|a|the)?$/i.test(prefix) ||
    (branch < target && !/(?:基于|根据|参考|针对|使用|围绕|for|from|based on|using)\s*(?:这份|该|the|a)?$/i.test(prefix) &&
      /包含|包括|带有|加入|含有|涵盖|with|including|containing|的\s*$/i.test(prefix));
}

function guidePicker(document, id, project, items, active, disabled, title, state, changed) {
  const row = document.getElementById(id + "-row");
  const picker = document.getElementById(id);
  if (!row || !picker) return;
  const onDemand = id === "guide-brief" || id === "guide-draft";
  row.hidden = !active || onDemand;
  picker.disabled = !active || disabled;
  const slot = id.slice("guide-".length);
  const pin = state?.designInputs?.[slot];
  const scoped = pin !== undefined;
  const owner = state ? JSON.stringify([state.workspace, project, state.threadId === undefined ? "" : state.threadId]) : project;
  const key = JSON.stringify([owner, items, pin, scoped]);
  picker.saveGuide = state && (item => {
    state.designInputs = {...state.designInputs, [slot]:item ? {version_id:item.version_id, sha256:item.sha256} : null};
    state.saveDraft(state);
    changed();
  });
  if (picker.dataset.choices === key) return;
  const same = picker.dataset.owner === owner;
  const old = scoped ? pin?.version_id : same && picker.value;
  const retained = old && items.find(i => i.version_id === old &&
    (scoped ? i.sha256 === pin.sha256 : !i.sha256 || picker.dataset.digest === i.sha256));
  const retainExact = retained && (scoped || items.length === 1 || picker.dataset.explicit === old);
  const option = (value, label) => {
    const node = document.createElement("option");
    node.value = value;
    node.textContent = label;
    return node;
  };
  const withdrawn = scoped ? pin && !retained : same && (old && !retained || !old && picker.dataset.withdrawn === "true");
  const text = withdrawn ? "原版本失效，请重选" : items.length ? "请选择" + title + "版本" : "请先整理" + title;
  picker.replaceChildren(...(onDemand && !withdrawn ? [] : [option("", text)]), ...items.map(item =>
    option(item.version_id, item.filename + " · " + item.version_id.slice(0, 12))));
  picker.value = retainExact ? old : !scoped && !withdrawn && items.length === 1 ? items[0].version_id : "";
  if (!same || !picker.value) picker.dataset.explicit = "";
  const digest = () => { picker.dataset.digest = items.find(i => i.version_id === picker.value)?.sha256 || ""; };
  digest();
  if (!picker.dataset.listening) {
    picker.addEventListener("change", () => {
      picker.dataset.explicit = picker.value;
      const item = JSON.parse(picker.dataset.choices)[1].find(i => i.version_id === picker.value);
      picker.dataset.digest = item?.sha256 || "";
      picker.saveGuide?.(item);
    });
    picker.dataset.listening = "1";
  }
  Object.assign(picker.dataset, {choices:key, owner, withdrawn:String(Boolean(withdrawn))});
}

function bindGDSControls(document, api) {
  const details = document.getElementById("gds-catalog");
  const entries = document.getElementById("gds-catalog-entries");
  const note = document.getElementById("gds-catalog-note");
  const workflows = document.getElementById("gds-workflow");
  const mode = document.getElementById("gds-mode");
  const source = document.getElementById("gds-source");
  let project;
  let sourceSignature;
  let preview, withdrawn = false;
  source.addEventListener("change", () => { preview = undefined; withdrawn = false; });
  let loading;
  let loaded = false;
  let opencodePublicResearch = false;

  function option(value, label) {
    const element = document.createElement("option");
    element.value = value;
    element.textContent = label;
    return element;
  }

  function updateSelection() {
    const closed = {
      "gds-domain-research": project?.options.research === "skipped",
      "gds-create-narrative": project?.options.narrative === "declined",
    };
    for (const choice of workflows.options) {
      if (!(choice.value in closed)) continue;
      choice.disabled = choice.dataset.unavailable === "true" || closed[choice.value];
      if (choice.disabled && workflows.value === choice.value) workflows.value = "";
    }
    const isGDD = workflows.value === "gds-gdd";
    const research = workflows.value === "gds-domain-research";
    guidePicker(document, "gds-brief", project?.id, project?.option_state?.guide_inputs?.briefs || [],
      isGDD && mode.value !== "validate", false, "简报");
    const needsSource = ["gds-prd", "gds-ux", "gds-create-narrative"].includes(workflows.value) ||
      isGDD && mode.value === "validate";
    document.getElementById("gds-mode-row").hidden = !isGDD;
    document.getElementById("gds-source-row").hidden = !workflows.value || workflows.value === "local01-design-flow" || research;
    document.querySelector('label[for="execution-prompt"]').textContent = research ? "公开领域研究主题" : "设计任务";
    source.required = needsSource;
  }

  async function fetchCatalog() {
    note.hidden = false;
    note.textContent = "正在核对 GDS 工作流。";
    try {
      const result = await api("/api/execution/gds-catalog");
      opencodePublicResearch = result.opencode_public_research === true;
      const previous = workflows.value;
      const options = [option("", "一般设计任务"), option("local01-design-flow", "设计助理派工")];
      entries.replaceChildren(...result.entries.map(entry => {
        const row = document.createElement("li");
        row.dataset.workflowId = entry.id;
        row.dataset.available = String(entry.available);
        const route = entry.route === "direct" ? "直接调用" : "适配调用";
        const state = entry.available ? "" : " · 不可用";
        const label = entry.id + " · " + route + state;
        row.textContent = label;
        const choice = option(entry.id, label);
        choice.dataset.route = entry.route;
        choice.disabled = !entry.available;
        choice.dataset.unavailable = String(!entry.available);
        options.push(choice);
        return row;
      }));
      workflows.replaceChildren(...options);
      workflows.value = options.some(choice => choice.value === previous && !choice.disabled) ? previous : "";
      updateSelection();
      note.textContent = result.entries.every(entry => entry.available)
        ? result.release
        : result.release + " 有缺失或校验失败的工作流。请核对本地锁定的 GDS 安装包。";
      loaded = true;
    } catch (error) {
      entries.replaceChildren();
      note.textContent = error.message;
    }
  }

  function loadCatalog() {
    return loading ??= fetchCatalog().finally(() => { loading = null; });
  }

  details.addEventListener("toggle", () => { if (details.open) loadCatalog(); });
  workflows.addEventListener("change", () => { withdrawn = false; updateSelection(); });
  mode.addEventListener("change", updateSelection);

  return {
    update(current) {
      const sameProject = project?.id === current?.id;
      project = current;
      if (project && !loaded) loadCatalog();
      const saved = project?.design_inputs || [];
      const signature = JSON.stringify([project?.id, saved]);
      if (signature !== sourceSignature) {
        // AD-6. A renamed original may keep its row ID. Reuse only the exact displayed choice.
        const previous = sameProject ? retainedGddChoice(source, saved) : "";
        withdrawn = sameProject && (withdrawn || Boolean(source.value && !previous));
        sourceSignature = signature;
        source.replaceChildren(option("", "未选择"), ...saved.map(item => {
          const origin = item.kind === "generated" ? ` · 候选 ${item.task_id.slice(0, 8)}` :
            item.kind === "recovered" ? " · 原件捕获" : "";
          const choice = option(item.id, `v${item.revision} · ${item.filename}${origin}`);
          choice.dataset.choice = gddChoiceKey(item);
          return choice;
        }));
        source.value = previous;
        if (!source.value) preview = undefined;
      }
      updateSelection();
    },
    async select(workflow, current, sourceId, validationDigest) {
      if (!loaded) await loadCatalog();
      if (!current()) return false;
      updateSelection();
      if (!Array.from(workflows.options).some(choice => choice.value === workflow && !choice.disabled)) return false;
      workflows.value = workflow;
      source.value = sourceId && project.design_inputs.some(item => item.id === sourceId) ? sourceId : "";
      withdrawn = Boolean(sourceId && !source.value);
      preview = source.value && validationDigest ? { sourceId, digest: validationDigest } : undefined;
      updateSelection();
      return !sourceId || source.value === sourceId;
    },
    request(revision) {
      if (!workflows.value) return { base_revision: revision };
      if (workflows.value === "local01-design-flow") return { base_revision: revision, main: true };
      const needsInput = workflows.value !== "gds-domain-research";
      const saved = needsInput && project.design_inputs.find(item => item.id === source.value);
      if (needsInput && (withdrawn || source.required || source.value) && !saved) {
        source.value = "";
        throw new Error("请重新核对并选择可用的 GDD 来源。");
      }
      const body = { workflow_id: workflows.value, base_revision: saved?.revision ?? revision };
      if (workflows.selectedOptions[0].dataset.route === "adapted") body.adapted = true;
      if (workflows.value === "gds-gdd") body.mode = mode.value;
      if (workflows.value === "gds-ux") body.mode = "guided-ux";
      if (body.workflow_id === "gds-gdd" && body.mode !== "validate" && project.option_state?.guide_inputs) {
        const selected = document.getElementById("gds-brief").value;
        if (!selected) throw new Error("请先整理简报或选定简报版本。");
        body.brief_version = selected;
      }
      if (saved) body.source_id = saved.id;
      if (preview && body.mode === "validate") {
        if (body.source_id !== preview.sourceId) throw new Error("请刷新目录，重新核对 GDD 原件。");
        body.validation_sha256 = preview.digest;
      }
      return body;
    },
    supportsOpenCodeResearch: () => opencodePublicResearch,
    reset() { preview = undefined; updateSelection(); },
  };
}

function bindOpenCodeResearchLogin(document, api, active, scope, report) {
  return bindOpenCodeChatGPTLogin(document, api, active, scope, report, false);
}

function bindOpenCodeChatGPTLogin(document, api, active, scope, report, chat) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "登录 ChatGPT";
  let task;
  button.addEventListener("click", async () => {
    if (!active() || button.hidden || button.disabled) return;
    const expected = task;
    const owner = scope();
    button.disabled = true;
    try {
      const route = chat ? "/api/projects/chat/opencode-login" : "/api/projects/execution/opencode-research-login";
      const receipt = await api(route, {
        ...owner, task_id: expected.task_id, operation_id: expected.operation_id,
      });
      if (receipt.status !== "login_window_started" || receipt.workspace_id !== expected.workspace_id ||
          receipt.project_id !== owner.project_id || receipt.task_id !== expected.task_id ||
          receipt.operation_id !== expected.operation_id) throw new Error("登录回执与原任务不匹配。");
      if (active() && task.operation_id === expected.operation_id) {
        const next = !chat ? "再回到聊天继续原步骤。" : expected.diagnostic === "provider_free_limit" ?
          "再在此对话发送消息。" : "再点「重试这条消息」。";
        report("已打开 Local 01 的授权窗口。请在浏览器完成登录，" + next + " 普通聊天和公开研究会复用这次授权。");
      }
    } catch (error) {
      if (active() && task.operation_id === expected.operation_id) report(error.message);
    } finally {
      button.disabled = false;
    }
  });
  return { button, update(next) {
    task = next;
    const needsLogin = chat ? next.diagnostic === "opencode_chat_login_required" ||
      (next.status === "unavailable" && next.diagnostic === "provider_free_limit") :
      next.diagnostic === "opencode_research_login_required";
    button.hidden = (api.connectionMode && api.connectionMode !== "subscription") || !needsLogin || !/^[a-f0-9]{32}$/.test(next.task_id);
  } };
}

function canResumeResearchWithoutSession(task) {
  if (task.gds?.workflow_id !== "gds-domain-research" || task.session_id || task.run?.dispatch_state !== "not_sent") return false;
  return (task.diagnostic === "gds_research_search_unavailable" && task.status === "retryable")
    || (task.executor === "opencode" && task.diagnostic === "executor_not_installed" && task.status === "unavailable");
}

// AD-4, ADR-0031. Exhaustion closes only this research task, never its executor.
function closedResearchReason(task) {
  if (task?.gds?.workflow_id !== "gds-domain-research" || task.status !== "unavailable" ||
      task.diagnostic !== "gds_research_search_unavailable") return "";
  const reason = task.gds.blocker_message || "未能取得足以支持本步骤的可引用证据。";
  return reason + " 请在主会话点「＋」→「公开领域研究」，用游戏名和研究问题新建研究。原任务不能继续。";
}

function canAnswerGDSCheckpoint(task) {
  return Boolean(task?.gds?.checkpoint && task.option_current !== false && !canRetryOpenCodeAuth(task) &&
    (canResumeResearchWithoutSession(task) ||
      task.session_id && ["awaiting_answer", "retryable", "invalid_result"].includes(task.status)));
}

function gdsCheckpointLabel(checkpoint) {
  const modes = { express: "快速起草", facilitative: "引导式" };
  const sections = { actions:"核心操作", hierarchy:"信息层级", states:"状态", feedback:"反馈", players:"目标玩家", loop:"核心循环", scope:"范围", "brief-review":"简报确认", discovery: "需求探索", pillars: "设计支柱", "core-loop": "核心循环",
    mechanics: "游戏机制", genre: "类型设计", finalize: "定稿" };
  const step = sections[checkpoint.step] || checkpoint.step;
  return checkpoint.working_mode ? modes[checkpoint.working_mode] + " · " + step : step;
}

function gdsCheckpointInfo(document, task) {
  const nodes = [], {gds} = task, point = gds.checkpoint, {gdd_brief:brief} = point;
  const add = (tag, text, label) => {
    if (!text) return;
    const node = Object.assign(document.createElement(tag), {textContent:text});
    if (label) node.setAttribute("aria-label", label);
    nodes.push(node);
    return node;
  };
  if (canRetryOpenCodeAuth(task)) add("p", "原请求未发送。请使用「重试原任务」继续同一操作。");
  if (gds.mode === "guided" && !gds.stage_review) {
    const names = {players:"目标玩家", loop:"核心循环", scope:"范围", pillars:"设计支柱"};
    for (const [key, value] of Object.entries(gds.checkpoint.brief || {})) if (value) add("p", names[key] + " · " + value);
  }
  if (brief) add("p", "来源简报 · " + brief.filename + " · " + brief.version_id.slice(0, 12));
  if (gds.unaccepted_draft) {
    add("p", "待整理 · 格式未通过，本次内容未采纳，原步骤已保留。");
    add("pre", gds.unaccepted_draft, "待整理的回复").className = "source-text";
  }
  const draft = gds.stage_review ?? gds.stage_draft, preview = add("pre", draft, gds.stage_review ? "已保存的评审预览" : "本步骤草稿");
  if (preview) preview.className = "source-text";
  if (canAnswerGDSCheckpoint(task)) {
    add("p", gds.blocker_message);
    add("p", point.question);
    if (gds.pending_reply !== undefined) add("p", "原回复已保存。用右下角的「发送」重试。");
    else if (point.topic_proposal) {
      add("p", "待确认的公开检索主题 · " + point.topic_proposal);
      add("p", "输入 C 确认并开始搜索，或直接补充、修改主题。");
    } else if (point.step === "domain-steps/step-01-init.md" && draft) add("p", "请重新说明研究目标，核对公开检索主题后再确认。");
    else {
      add("p", point.choices.length ? "可回复 " + point.choices.join("、") : point.question ? "" : "输入「重试」后发送即可继续。");
      if (draft) add("p", "有修改意见时，可以直接在聊天里说明。");
    }
  }
  return nodes;
}
