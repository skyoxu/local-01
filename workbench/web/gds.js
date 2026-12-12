"use strict";

// The approved public research route uses Codex cached search (AD-4, ADR-0031).
const OPENCODE_RESEARCH_NOTICE = "当前 OpenCode 无法运行公开领域研究。请在“项目执行器”选择 Codex，再提交研究主题。";

function mergeDesignInputs(current, incoming) {
  const received = incoming.design_inputs || [];
  if (!current?.id || current.id !== incoming.id) return received;
  // Polls and project snapshots can arrive out of order, but source IDs are immutable.
  const known = new Map((current.design_inputs || []).map(item => [item.id, item]));
  for (const item of received) {
    if (!known.has(item.id)) known.set(item.id, item);
  }
  return [...known.values()];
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
    const needsSource = workflows.value === "gds-prd" || isGDD && mode.value === "validate";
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
  workflows.addEventListener("change", updateSelection);
  mode.addEventListener("change", updateSelection);

  return {
    update(current) {
      const previous = project?.id === current?.id ? source.value : "";
      project = current;
      if (project && !loaded) loadCatalog();
      const saved = project?.design_inputs || [];
      const signature = JSON.stringify([project?.id, saved]);
      if (signature !== sourceSignature) {
        sourceSignature = signature;
        source.replaceChildren(option("", "未选择"), ...saved.map(item => {
          const origin = item.kind === "generated" ? ` · 候选 ${item.task_id.slice(0, 8)}` :
            item.kind === "recovered" ? " · 原件捕获" : "";
          return option(item.id, `v${item.revision} · ${item.filename}${origin}`);
        }));
        source.value = saved.some(item => item.id === previous) ? previous : "";
      }
      updateSelection();
    },
    async select(workflow, current, sourceId) {
      if (!loaded) await loadCatalog();
      if (!current()) return false;
      updateSelection();
      if (!Array.from(workflows.options).some(choice => choice.value === workflow && !choice.disabled)) return false;
      workflows.value = workflow;
      if (sourceId && project.design_inputs.some(item => item.id === sourceId)) source.value = sourceId;
      updateSelection();
      return true;
    },
    request(revision) {
      if (!workflows.value) return { base_revision: revision };
      if (workflows.value === "local01-design-flow") return { base_revision: revision, main: true };
      const saved = workflows.value !== "gds-domain-research" && project.design_inputs.find(item => item.id === source.value);
      const body = { workflow_id: workflows.value, base_revision: saved?.revision ?? revision };
      if (workflows.selectedOptions[0].dataset.route === "adapted") body.adapted = true;
      if (workflows.value === "gds-gdd") body.mode = mode.value;
      if (saved) body.source_id = saved.id;
      return body;
    },
    supportsOpenCodeResearch: () => opencodePublicResearch,
    reset: updateSelection,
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
    button.hidden = !needsLogin || !/^[a-f0-9]{32}$/.test(next.task_id);
  } };
}

function canResumeResearchWithoutSession(task) {
  if (task.gds?.workflow_id !== "gds-domain-research" || task.session_id || task.run?.dispatch_state !== "not_sent") return false;
  return (task.diagnostic === "gds_research_search_unavailable" && task.status === "retryable")
    || (task.executor === "opencode" && task.diagnostic === "executor_not_installed" && task.status === "unavailable");
}

function canAnswerGDSCheckpoint(task) {
  return Boolean(task?.gds?.checkpoint && task.option_current !== false &&
    (canResumeResearchWithoutSession(task) ||
      task.session_id && ["awaiting_answer", "retryable", "invalid_result"].includes(task.status)));
}

function gdsCheckpointLabel(checkpoint) {
  const modes = { express: "快速起草", facilitative: "引导式" };
  const sections = { discovery: "需求探索", pillars: "设计支柱", "core-loop": "核心循环",
    mechanics: "游戏机制", genre: "类型设计", finalize: "定稿" };
  const step = sections[checkpoint.step] || checkpoint.step;
  return checkpoint.working_mode ? modes[checkpoint.working_mode] + " · " + step : step;
}

function gdsCheckpointInfo(document, task) {
  const nodes = [];
  const gds = task.gds;
  const add = (tag, text, label) => {
    if (!text) return;
    const node = document.createElement(tag);
    node.textContent = text;
    if (label) node.setAttribute("aria-label", label);
    nodes.push(node);
    return node;
  };
  const draft = gds.stage_review ?? gds.stage_draft;
  const preview = add("pre", draft, gds.stage_review ? "已保存的评审预览" : "本步骤草稿");
  if (preview) preview.className = "source-text";
  if (canAnswerGDSCheckpoint(task)) {
    add("p", gds.blocker_message);
    add("p", gds.checkpoint.question);
    if (gds.pending_reply === undefined) {
      const choices = gds.checkpoint.choices;
      add("p", choices.length ? "可回复 " + choices.join("、") :
        gds.checkpoint.question ? "" : "输入「重试」后发送即可继续。");
      if (draft) add("p", "有修改意见时，可以直接在聊天里说明。");
    } else {
      add("p", "原回复已保存。用右下角的「发送」重试。");
    }
  }
  return nodes;
}
