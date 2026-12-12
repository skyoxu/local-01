"use strict";

const projectChatStatuses = {
  queued: "已排队", starting: "正在连接执行器", session_ready: "已连接原生会话",
  running: "正在执行", stopping: "正在停止", paused: "已暂停",
  unavailable: "执行器不可用", invalid_result: "结果未通过校验", missing_session: "原生会话不可用",
  awaiting_answer: "等待你确认", retryable: "这一步可以重试", completed: "已完成",
};

const projectChatDiagnostics = {
  executor_not_installed: "本机 OpenCode 安装未通过工作台校验。",
  no_model_available: "OpenCode 当前没有可用模型。",
  executor_scope_unverified: "OpenCode 的权限范围尚未通过校验，原消息已保留。",
  provider_free_limit: "OpenCode 当前触及提供方免费额度。",
  provider_content_filtered: "请求被模型提供方拦截。已生成的研究预览仍可查看。",
  main_proposal_denied: "设计请求未通过工作流校验。",
  outcome_unknown: "工作台尚无法确认原操作的结果。",
  stop_requested: "已登记停止请求，正在等待执行器停止。",
  stopped_outcome_unknown: "原请求可能已发送，结果待核对。",
  dispatch_not_sent: "已确认原请求未发送。",
  opencode_shared_auth_unavailable: "本机无法验证支持统一登录的 Local 01 OpenCode。",
  opencode_shared_auth_scope: "本机无法验证 Local 01 的 ChatGPT 登录目录。",
  opencode_chat_login_required: "消息已保存。请登录 Local 01 的 ChatGPT 账号后重试。",
  opencode_chat_model_unavailable: "指定的 ChatGPT 模型暂不可用，可以稍后重试这条消息。",
  opencode_research_login_required: "请登录 Local 01 的 ChatGPT 账号后，在聊天中继续原研究步骤。",
  opencode_research_model_unavailable: "已登录，但指定的 ChatGPT 模型暂不可用。可稍后在原步骤重试。",
  gds_research_search_unavailable: "当前没有核验到可用的公开搜索结果。可在原步骤重试或检查项目执行器。",
  gds_package_missing: "本机缺少对应的 GDS 工作流文件。",
  gds_package_invalid: "本机的 GDS 工作流文件未通过校验。",
};

function projectChatMessage(document, label, text, role) {
  const row = document.createElement("article");
  row.className = "project-chat-message";
  row.dataset.role = role;
  const name = document.createElement("p");
  name.className = "project-chat-author";
  name.textContent = label;
  const content = document.createElement("p");
  content.className = "project-chat-content";
  content.textContent = text;
  row.append(name, content);
  return row;
}

function canRetryChatGPTMessage(task) {
  return canRetryOpenCodeAuth(task) || (task?.executor === "opencode" && task.role === "project-chat" &&
    task.run?.dispatch_state === "not_sent" && task.status === "unavailable" && task.diagnostic === "executor_scope_unverified");
}

function addProjectChatGPTActions(document, api, row, task, owner, active, refresh) {
  if (task.executor !== "opencode") return;
  const chat = task.role === "project-chat";
  const canRetry = canRetryChatGPTMessage(task);
  if (!canRetry && !(chat && task.status === "unavailable" && task.diagnostic === "provider_free_limit")) return;
  const actions = document.createElement("div");
  actions.className = "button-row";
  const feedback = document.createElement("p");
  feedback.setAttribute("role", "status");
  const report = text => { feedback.textContent = text; };
  if (chat) {
    const login = bindOpenCodeChatGPTLogin(document, api, active, () => owner, report, true);
    login.update(task);
    if (!login.button.hidden) actions.append(login.button);
  }
  if (canRetry) {
    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = chat ? "重试这条消息" : "重试设计任务";
    retry.addEventListener("click", async () => {
      if (!active() || retry.disabled) return;
      retry.disabled = true;
      report("正在重新连接 ChatGPT…");
      try {
        const result = await api("/api/projects/execution/control", {
          ...owner, task_id: task.task_id, operation_id: task.operation_id, generation: task.run.generation,
          action: "recover",
        });
        if (result.workspace_id !== task.workspace_id || result.project_id !== owner.project_id ||
            result.task_id !== task.task_id || result.operation_id !== task.operation_id) {
          throw new Error("重试回执与原消息不匹配。");
        }
        if (active()) refresh();
      } catch (error) {
        if (active()) report(error.code === "operation_conflict" ? "消息状态已更新，请核对后继续。" : error.message);
      } finally {
        retry.disabled = false;
      }
    });
    actions.append(retry);
  }
  row.append(actions, feedback);
}

function reconcileProjectChatRows(timeline, rows) {
  const visible = new Set(rows);
  for (const node of Array.from(timeline.children)) {
    if (!visible.has(node)) timeline.removeChild(node);
  }
  rows.forEach((node, index) => {
    const anchor = timeline.children[index] || null;
    if (anchor !== node) timeline.insertBefore(node, anchor);
  });
}

async function saveProjectChatResearchChoice(api, scope, choice, action, operation_id) {
  const receipt = await api("/api/projects/options", {
    ...scope, scope: "research", action, operation_id, generation: choice.generation,
  });
  const expected = action === "skip" ? "skipped" : "enabled";
  if (receipt.project_id !== scope.project_id || receipt.scope !== "research" || receipt.action !== action ||
      receipt.operation_id !== operation_id || receipt.previous_generation !== choice.generation ||
      receipt.generation !== choice.generation + 1 || receipt.choice !== expected) {
    throw new Error("研究选择回执与本次操作不匹配。");
  }
  return { choice: receipt.choice, generation: receipt.generation };
}


const projectChatPanels = new WeakMap();

function bindProjectChatPanels(document, selectedProject, observedRevision) {
  const outer = document.getElementById("project-view");
  const panes = new Map(["material", "interview", "workflow", "checks", "handoff", "tasks", "options"]
    .map(key => [key, document.getElementById("project-chat-action-" + key)]));
  const browser = document.defaultView;
  let shownProject;
  let taskLink;
  let lastRevealedHash;

  function reveal(key, targetId, focus = false) {
    const pane = panes.get(key);
    if (!selectedProject() || !pane) return false;
    outer.open = pane.open = true;
    const target = targetId ? document.getElementById(targetId) : pane;
    if (target?.tagName.toLowerCase() === "details") target.open = true;
    if (focus) (target?.firstElementChild || target)?.focus();
    return true;
  }

  function restoreTaskLink() {
    const project = selectedProject();
    const hash = browser?.location.hash;
    if (!project || !/^#execution-task(?:s|-[a-f0-9]{32})$/.test(hash)) return;
    if (taskLink?.hash !== hash) taskLink = { hash, projectId: project.id };
    if (taskLink.projectId !== project.id) return;
    const link = project.id + hash;
    if (link === lastRevealedHash) return;
    reveal("tasks");
    const target = document.getElementById(hash.slice(1));
    if (target && (hash !== "#execution-tasks" || !target.hidden)) {
      lastRevealedHash = link;
      target.scrollIntoView({ block: "nearest" });
    }
  }

  function update() {
    const project = selectedProject();
    if (project?.id !== shownProject) {
      shownProject = project?.id;
      outer.open = false;
      for (const pane of panes.values()) pane.open = false;
      lastRevealedHash = undefined;
    }
    restoreTaskLink();
  }

  const handoff = panes.get("handoff");
  handoff.addEventListener("toggle", () => {
    if (handoff.open && selectedProject()) document.getElementById("handoff-review").open = true;
  });
  document.getElementById("project-chat-recovery").addEventListener("click", () => reveal("tasks"));
  for (const id of ["execution-form", "mechanics-form", "pillar-form"]) {
    document.getElementById(id).addEventListener("submit", () => reveal("tasks"));
  }
  browser?.addEventListener("hashchange", () => {
    taskLink = undefined;
    lastRevealedHash = undefined;
    restoreTaskLink();
  });
  if (browser?.MutationObserver) {
    const observer = new browser.MutationObserver(restoreTaskLink);
    observer.observe(document.getElementById("execution-tasks"), { childList: true, attributes: true,
      attributeFilter: ["hidden"] });
  }
  const binding = { update, reveal, project: selectedProject, revision: observedRevision };
  projectChatPanels.set(document, binding);
  return binding;
}

function projectChatNextAction(state, project, revision) {
  const inProgress = state.turns.findLast(({ activity }) => activity && activity.option_current !== false && (
    ["queued", "starting", "session_ready", "running", "stopping", "awaiting_answer", "paused", "retryable", "invalid_result"]
      .includes(activity.status) || canResumeResearchWithoutSession(activity)));
  if (inProgress) {
    const task = inProgress.activity;
    const kind = inProgress.kind === "research" ? "公开研究" : "设计任务";
    const verb = ["awaiting_answer", "retryable", "paused", "invalid_result"].includes(task.status) ||
      canResumeResearchWithoutSession(task) ? "继续" : "查看";
    return { key: "activity", task, label: verb + kind,
      reason: canAnswerGDSCheckpoint(task) ? "在右侧子会话回复当前步骤。" : "在右侧子会话查看任务状态。" };
  }
  const savedResearch = project.option_state?.research_task;
  if (savedResearch?.current && savedResearch.status !== "completed" && savedResearch.task_id) return {
    key: "saved-research", taskId: savedResearch.task_id, label: "查看已保存的公开研究",
    reason: "这个项目已有公开研究。可以从主对话打开原任务，继续之前的主题和步骤。",
  };
  const hasDraft = project.design_inputs?.some(input => input.revision === revision) ||
    (project.design_preview?.status === "ready" && project.revision === revision);
  if (hasDraft) return { key: "checks", label: "查看 GDD 核验",
    reason: "当前修订已有 GDD。先查看原稿核验结果，再处理需要修改的地方。" };
  const researchDone = state.turns.some(turn => turn.kind === "research" && turn.activity?.status === "completed" &&
    turn.activity?.option_current !== false) || (project.option_state?.research_task?.current &&
      project.option_state.research_task.status === "completed");
  if (state.research?.choice === "enabled" && !researchDone) return {
    key: "research", mode: "research", label: "填写公开研究主题", reason: "项目已开启研究。填写可公开检索的主题后发送。",
  };
  if (state.turns.length || project.sources?.length) return { key: "compose", mode: "design", label: "准备设计任务",
    reason: "写下下一步设计目标并发送。" };
  return { key: "compose", label: "写下设计想法",
    reason: "从一个创意、玩家要做的事或需要决定的问题开始。已有文稿可以在项目操作中导入。" };
}

function bindProjectChatGuide(document, api, active, getScope, refresh, openTask, focusMode, focusCheckpoint) {
  const guide = document.getElementById("project-chat-guide");
  const hint = document.getElementById("project-chat-guide-text");
  const next = document.getElementById("project-chat-next-action");
  const skip = document.getElementById("project-chat-research-skip");
  const notice = document.getElementById("project-chat-guide-note");
  let shown;
  let recommendation;
  let pending = false;

  async function enable(state, request) {
    const choice = request.research_choice;
    if (choice && choice.choice !== "enabled") {
      const action = choice.choice === "skipped" ? "restart" : "start";
      const receipt = await saveProjectChatResearchChoice(
        api, getScope(state), choice, action, request.operation_id + ".research-choice",
      );
      if (active(state)) state.research = receipt;
    }
  }

  function render(state, blocked) {
    if (state !== shown) notice.textContent = "";
    shown = state;
    guide.hidden = !state.isMain || !state.loaded || state.mode !== "chat";
    const navigation = projectChatPanels.get(document);
    const project = navigation?.project() || state.project;
    recommendation = projectChatNextAction(state, project, navigation?.revision(project) ?? project.revision);
    next.textContent = recommendation.label;
    next.disabled = !state.loaded || (["compose", "research"].includes(recommendation.key) && blocked);
    hint.textContent = recommendation.reason;
    skip.hidden = state.research?.choice !== "undecided" || recommendation.key !== "compose";
    skip.disabled = blocked || pending;
    return pending;
  }

  next.addEventListener("click", async () => {
    if (!shown || !active(shown) || next.disabled) return;
    if (recommendation.key === "activity") {
      const task = recommendation.task;
      if (focusCheckpoint(task)) return;
      const card = document.getElementById("project-chat-activity-" + task.task_id);
      card?.focus();
      card?.scrollIntoView({ block: "nearest" });
    } else if (recommendation.key === "saved-research") {
      const state = shown;
      try { await openTask(state.workspace, recommendation.taskId, "gds-domain-research", true); }
      catch (error) { if (active(state)) notice.textContent = error.message; }
    } else if (recommendation.key === "checks") {
      projectChatPanels.get(document)?.reveal("checks", "rule-checks", true);
    } else {
      focusMode(recommendation.mode || "chat");
    }
  });

  skip.addEventListener("click", async () => {
    const state = shown;
    if (!state || !active(state) || skip.disabled || pending) return;
    const choice = state.research;
    if (choice?.choice !== "undecided") return;
    const namespace = ["local01.chat.research-skip", state.workspace, state.project.id, choice.generation].join(".");
    const operation = sessionStorage.getItem(namespace) || crypto.randomUUID();
    sessionStorage.setItem(namespace, operation);
    pending = skip.disabled = true;
    notice.textContent = "";
    try {
      const receipt = await saveProjectChatResearchChoice(api, getScope(state), choice, "skip", operation);
      sessionStorage.removeItem(namespace);
      if (active(state)) {
        state.research = receipt;
        notice.textContent = "已跳过公开研究，可以继续设计。";
      }
    } catch (error) {
      if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(namespace);
      if (active(state)) notice.textContent = error.status ? error.message : "跳过回执待核对，可以重试相同选择。";
    } finally {
      pending = false;
      if (active(state)) refresh(state);
    }
  });

  return { render, enable, busy: () => pending };
}

function bindProjectChatActivities(document, api, active, getScope, refresh) {
  function card(state, kind, task) {
    const label = kind === "research" ? "公开领域研究" : "设计流程";
    const row = projectChatMessage(document, label, "", "status");
    row.className += " project-chat-activity";
    row.dataset.taskId = task.task_id;
    row.id = "project-chat-activity-" + task.task_id;
    row.tabIndex = -1;
    const status = row.children[1];
    const step = document.createElement("div");
    const resultPanel = document.createElement("details");
    const resultLabel = document.createElement("summary");
    resultLabel.textContent = kind === "research" ? "查看研究报告与来源" : "查看设计结果";
    const result = document.createElement("div");
    resultPanel.append(resultLabel, result);
    const feedback = document.createElement("p");
    feedback.setAttribute("role", "status");
    const request = { workspaceId: state.workspace, projectId: state.project.id, name: state.project.name,
      tasks: new Map() };
    const current = () => active(state);
    const redraw = () => refresh(state);
    const stop = bindExecutionStop(document, api, request, current, projectChatStatuses, redraw);
    const recovery = bindExecutionResultRecovery(document, api, request, current, redraw);
    const login = bindOpenCodeResearchLogin(document, api, current, () => getScope(state),
      message => { feedback.textContent = message; });
    row.append(step, resultPanel, stop.panel, recovery.panel, feedback, login.button);

    let shown, checkpointKey, renderedReport, reading = false;
    function refreshCard(next, autoReveal) {
      if (autoReveal && next.status === "completed" && shown?.status !== "completed") resultPanel.open = true;
      shown = next;
      request.tasks.set(next.task_id, next);
      row.dataset.status = next.status;
      const diagnostic = projectChatDiagnostics[next.diagnostic] || next.diagnostic;
      const searchScope = kind === "research" && next.executor === "opencode" && next.status === "awaiting_answer" ?
        "TinyFish 搜索只使用公开主题和步骤关键词，项目文件与对话历史不会发给搜索服务。" : "";
      status.textContent = [projectChatStatuses[next.status] || next.status, next.gds.workflow_id, diagnostic, searchScope,
        next.option_current === false ? "这项结果属于较早的项目决定或修订。" : ""].filter(Boolean).join(" · ");
      login.update(next);
      const checkpoint = next.gds.checkpoint;
      const same = JSON.stringify([next.operation_id, next.run?.generation, checkpoint, next.status, next.gds.stage_draft,
        next.gds.stage_review, next.gds.pending_reply, next.gds.blocker_message, next.option_current, next.diagnostic]);
      if (same !== checkpointKey) {
        checkpointKey = same;
        step.replaceChildren(...gdsCheckpointInfo(document, next));
        feedback.textContent = "";
      }
      resultPanel.hidden = next.status !== "completed";
      if (resultPanel.open) readResult();
      stop.update(next);
      recovery.update(next);
    }

    async function readResult() {
      const target = shown;
      if (!current() || target.status !== "completed" || reading || renderedReport === target.operation_id) return;
      reading = true;
      try {
        const response = await api("/api/projects/execution/parent-result", { ...getScope(state), task_id: target.task_id });
        if (!current() || shown.operation_id !== target.operation_id) return;
        if (response.project_id !== request.projectId || response.task_id !== target.task_id || response.status !== "completed") {
          throw new Error("结果与对话任务不匹配。");
        }
        const rows = [];
        for (const artifact of response.artifacts || []) {
          if (artifact.workspace_id !== request.workspaceId || artifact.project_id !== request.projectId ||
              artifact.task_id !== target.task_id) throw new Error("报告归属与对话任务不匹配。");
          const heading = document.createElement("h4");
          heading.textContent = artifact.name + " · v" + artifact.base_revision;
          const body = document.createElement("pre");
          body.className = "source-text";
          body.textContent = artifact.markdown;
          rows.push(heading, body);
        }
        const verified = response.history?.at(-1);
        for (const record of verified?.records || []) {
          const item = document.createElement("p");
          item.textContent = [record.conclusion, record.creator_action].filter(Boolean).join(" ");
          rows.push(item);
        }
        for (const url of verified?.citations || []) {
          if (typeof url !== "string" || !/^https:\/\//.test(url)) continue;
          const link = document.createElement("a");
          link.href = link.textContent = url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          rows.push(link);
        }
        result.replaceChildren(...rows);
        renderedReport = target.operation_id;
      } catch (error) {
        if (current()) feedback.textContent = error.message;
      } finally {
        reading = false;
      }
    }
    resultPanel.addEventListener("toggle", () => { if (resultPanel.open) readResult(); });
    return { row, update: refreshCard };
  }

  return (state, kind, task, autoReveal) => {
    if (task.workspace_id !== state.workspace || task.project_id !== state.project.id ||
        !task.gds || !task.task_id) return null;
    let activity = state.activities.get(task.task_id);
    if (!activity) {
      activity = card(state, kind, task);
      state.activities.set(task.task_id, activity);
    }
    activity.update(task, autoReveal);
    return activity.row;
  };
}
