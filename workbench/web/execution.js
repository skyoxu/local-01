"use strict";

function bindExecution(document, api, selectedProject, selectionToken, observeOptions, observeReviewInputs, focusCheckpoint) {
  const panel = document.getElementById("executor-controls");
  const choice = document.getElementById("executor-choice");
  const note = document.getElementById("executor-note");
  const pendingByProject = new Map();
  const receiptsDuringSelection = new Map();
  let displayedSelection;

  function showNote(message = "") {
    note.textContent = message;
    note.hidden = !message;
  }

  function update() {
    const project = selectedProject();
    const selection = selectionToken();
    if (displayedSelection !== selection) {
      displayedSelection = selection;
      receiptsDuringSelection.clear();
      showNote();
    }
    panel.hidden = !project;
    const pending = project && pendingByProject.get(project.id);
    choice.disabled = !project || Boolean(pending);
    if (!project) return;
    if (receiptsDuringSelection.has(project.id)) {
      project.options.executor = receiptsDuringSelection.get(project.id);
      receiptsDuringSelection.delete(project.id);
    }
    choice.value = pending ?? project.options.executor;
  }

  choice.addEventListener("change", async () => {
    const project = selectedProject();
    if (!project || pendingByProject.has(project.id)) return;
    const executor = choice.value;
    pendingByProject.set(project.id, executor);
    update();
    showNote();
    try {
      const result = await api("/api/projects/executor", {
        name: project.name, project_id: project.id, executor,
      });
      if (result.project_id !== project.id || result.executor !== executor) {
        throw new Error("执行器保存回执不匹配。请重新打开项目核对。");
      }
      const current = selectedProject();
      if (!current) {
        // An in-flight project open can return a snapshot taken before this save.
        receiptsDuringSelection.set(project.id, executor);
      } else if (current.id === project.id) {
        current.options.executor = executor;
        showNote("已保存执行器。");
      }
    } catch (error) {
      if (selectedProject()?.id === project.id) showNote(error.message);
    } finally {
      pendingByProject.delete(project.id);
      update();
    }
  });

  const gds = bindGDSControls(document, api);
  const tasks = bindTasks(document, api, selectedProject, selectionToken, gds, observeOptions, observeReviewInputs,
    focusCheckpoint);
  return { update: () => { update(); tasks.update(); }, observedRevision: tasks.observedRevision,
    openWorkflow: tasks.openWorkflow, openTask: tasks.openTask };
}

function bindTasks(document, api, selectedProject, selectionToken, gds, observeOptions, observeReviewInputs, focusCheckpoint) {
  const form = document.getElementById("execution-form");
  const input = document.getElementById("execution-prompt");
  const note = document.getElementById("execution-note");
  const statuses = {
    queued: "已登记", starting: "正在启动执行器", session_ready: "已确认原生会话", running: "正在执行",
    stopping: "正在停止", paused: "已暂停", unavailable: "当前无法执行", missing_session: "原生会话不可用",
    completed: "执行完成", invalid_result: "回包需重试",
    awaiting_answer: "等待创作者回答", retryable: "可在当前步骤重试",
  };
  const diagnostics = {
    no_model_available: "OpenCode 当前没有可用模型。", provider_free_limit: "OpenCode 免费模型当前达到用量限制。",
    provider_content_filtered: "请求被模型提供方拦截。",
    model_call_failed: "原生模型调用失败。", executor_not_installed: "找不到 OpenCode 运行程序。",
    executor_start_failed: "OpenCode 服务启动失败。", executor_connection_failed: "无法连接验证后的 OpenCode 服务。",
    executor_auth_unverified: "无法确认 OpenCode 服务鉴权。", executor_version_unverified: "无法确认 OpenCode 版本。",
    executor_contract_unverified: "无法确认 OpenCode 的接口响应。", executor_unavailable: "此执行器暂不可用。",
    restricted_request: "此操作超出工作台权限，未提交给模型。",
    executor_scope_unverified: "无法确认执行器的任务权限范围。", session_mismatch: "原生会话与任务归属不匹配。",
    stop_requested: "已登记停止请求，正在等待原执行器停止。",
    stopped_outcome_unknown: "原请求可能已发送，结果待核对。",
    write_outcome_review: "结果待核对。",
    dispatch_not_sent: "已确认原请求未发送。",
    outcome_unknown: "请求结果待核对。", session_unavailable: "找不到已登记的原生会话。",
    codex_not_installed: "找不到支持的 Codex CLI。", codex_turn_failed: "Codex 任务执行失败。",
    codex_scope_unverified: "无法确认 Codex 的工具和输入范围。",
    invalid_design_result: "执行器返回的设计记录无法验证，可用同一任务重试。",
    invalid_gds_result: "GDS 返回的步骤或候选材料无法验证。",
    invalid_mechanics_result: "提取回包无法按原文核对。",
    invalid_pillar_result: "支柱评审回包无法按原文核对。",
    gds_research_search_unavailable: "当前未取得可核对的公开搜索结果。",
    opencode_research_login_required: "请登录 Local 01 的 ChatGPT 账号，再重试此步骤。",
    opencode_shared_auth_unavailable: "本机无法验证支持统一登录的 Local 01 OpenCode。",
    opencode_shared_auth_scope: "本机无法验证 Local 01 的 ChatGPT 登录目录。",
    opencode_research_model_unavailable: "已登录 ChatGPT，当前任务使用的模型暂不可用。",
    opencode_chat_login_required: "原任务未发送。请先登录 Local 01 的 ChatGPT。",
    opencode_chat_model_unavailable: "GPT‑6.2 Sol 暂不可用。可稍后重试原任务。",
    gds_workflow_blocked: "当前工作流需要补充信息。",
    gds_package_missing: "找不到锁定的本地 GDS 安装包。",
    gds_package_invalid: "本地 GDS 安装包未通过校验。",
    codex_native_skill_unverified: "无法核对 Codex 当前任务的原生技能调用。",
    opencode_native_skill_unverified: "无法核对 OpenCode 当前任务的原生技能调用。",
    main_proposal_denied: "助理提出的任务超出当前项目、修订或允许的工作流范围。",
    option_superseded: "该任务属于较早的项目选择或修订。请从当前项目选择开始。",
  };
  let scope = null;
  let timer;
  const history = bindExecutionHistory(document, api, statuses, diagnostics, isCurrent, showStatus, focusCheckpoint,
    (request, result, taskId) => mechanics.review(request, result, taskId), canResumeWorkflow,
    () => gds.supportsOpenCodeResearch?.() === true);
  function acceptTask(request, task) {
    if (!request.tasks.has(task.task_id)) request.tasks.set(task.task_id, task);
    history.render(request);
  }
  const mechanics = bindMechanicsControls(document, api, selectedProject, () => scope, isCurrent, acceptTask);
  const pillars = bindPillarControls(document, api, selectedProject, () => scope, isCurrent, acceptTask);
  const portfolio = bindDesignPortfolio(document, api, selectedProject, () => scope, isCurrent);
  const ruleChecks = bindRuleChecks(document, api, selectedProject, () => scope, isCurrent);

  function showStatus(message = "") {
    note.textContent = message;
    note.hidden = !message;
  }

  function isCurrent(request) {
    return scope === request && selectionToken() === request.selection && selectedProject()?.id === request.projectId;
  }

  function canResumeWorkflow(task) {
    const state = selectedProject()?.option_state;
    const window = task.choice_window;
    if (!window) return task.option_current !== false;
    const choice = state?.choices[window.scope];
    return choice?.generation === window.generation && state.revision === window.revision
      && choice.choice !== "declined" && choice.choice !== "skipped";
  }

  function observedRevision(project) {
    return scope && isCurrent(scope) && scope.projectId === project.id
      ? Math.max(project.revision, scope.projectRevision ?? 0) : project.revision;
  }

  async function events(request) {
    if (!isCurrent(request)) return;
    let nextDelay = 1250;
    try {
      const updates = request.workspaceId
        ? await replayExecutionEvents(api, request, isCurrent)
        : await loadExecutionSnapshot(api, request, isCurrent);
      if (!updates || !isCurrent(request)) return;
      const previousRevision = observedRevision(selectedProject());
      let sourcesChanged = false;
      observeOptions(updates.option_state);
      if (Number.isSafeInteger(updates.project_revision) && updates.project_revision >= 0) {
        request.projectRevision = Math.max(request.projectRevision ?? 0, updates.project_revision);
        document.getElementById("summary-revision").textContent = "v" + observedRevision(selectedProject());
      }
      if (Array.isArray(updates.design_inputs)) {
        const project = selectedProject();
        project.design_inputs = mergeDesignInputs(project, { id: updates.project_id, design_inputs: updates.design_inputs });
        gds.update(project);
        if (updates.project_revision === request.projectRevision && updates.project_revision >= project.revision) {
          request.mechanicsInputs = updates.design_inputs;
        }
        sourcesChanged = mechanics.update();
        pillars.update();
      }
      if (sourcesChanged || observedRevision(selectedProject()) > previousRevision) {
        history.refreshSources(request, !sourcesChanged);
      }
      document.getElementById("project-flow")?.observe?.({
        revision: observedRevision(selectedProject()), tasks: [...request.tasks.values()],
      });
      history.retryPillars(request);
      portfolio.update();
      ruleChecks.update();
      ruleChecks.refresh();
      observeReviewInputs();
      history.render(request);
      await readAnswerPreviews(request);
      if (updates.has_more) nextDelay = 0;
      else if ([...request.tasks.values()].some(task => task.role === "design-child" && !task.gds &&
        ["queued", "starting", "session_ready", "running"].includes(task.status))) nextDelay = 350;
    } catch (error) {
      if (isCurrent(request)) showStatus(error.message);
    } finally {
      if (isCurrent(request)) timer = setTimeout(() => events(request), nextDelay);
    }
  }

  async function readAnswerPreviews(request) {
    try {
      const payload = await api("/api/projects/execution/answer-previews", executionScope(request));
      if (!isCurrent(request)) return;
      checkedExecutionScope(request, payload);
      const answers = new Map();
      for (const reply of payload.answers) {
        if (typeof reply.text === "string") answers.set(executionAnswerKey(reply.task_id, reply.operation_id, reply.generation), reply);
      }
      request.answers = answers;
      history.render(request);
    } catch {
      // The native reply preview is independent of durable status and receipts.
    }
  }

  function update() {
    const project = selectedProject();
    const selection = selectionToken();
    form.hidden = !project;
    gds.update(project);
    if (scope?.projectId === project?.id && scope?.selection === selection) {
      const revisionAdvanced = scope && project.revision > scope.projectRevision;
      if (revisionAdvanced) {
        scope.projectRevision = project.revision;
        scope.mechanicsInputs = project.design_inputs;
      }
      const sourcesChanged = mechanics.update();
      if (sourcesChanged || revisionAdvanced) history.refreshSources(scope, !sourcesChanged);
      pillars.update();
      portfolio.update();
      ruleChecks.update();
      return;
    }
    clearTimeout(timer);
    form.reset();
    gds.reset();
    showStatus();
    form.querySelector("button").disabled = false;
    scope = project ? { name: project.name, projectId: project.id, selection, cursor: 0, before: null,
      tasks: new Map(), taskCursors: new Map(), projectRevision: project.revision } : null;
    mechanics.update();
    pillars.update();
    portfolio.update();
    ruleChecks.update();
    history.reset(scope);
    if (scope) events(scope);
  }

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const request = scope;
    if (!request || !isCurrent(request) || request.submitting) return;
    request.submitting = true;
    const submit = form.querySelector("button");
    submit.disabled = true;
    const prompt = input.value;
    let retryKey;
    try {
      const project = selectedProject();
      const { main, adapted, ...scope } = gds.request(observedRevision(project));
      if (scope.workflow_id === "gds-domain-research" && project.options.executor === "opencode"
          && !gds.supportsOpenCodeResearch?.()) {
        showStatus(OPENCODE_RESEARCH_NOTICE);
        return;
      }
      const identity = { prompt, main, workflow_id: scope.workflow_id, mode: scope.mode, source_id: scope.source_id };
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(identity)));
      const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
      if (!isCurrent(request)) return;
      retryKey = "local01.executionRetry." + request.projectId + "." + hash;
      const receipt = JSON.parse(sessionStorage.getItem(retryKey)) || {
        operation_id: crypto.randomUUID(), ...scope,
      };
      sessionStorage.setItem(retryKey, JSON.stringify(receipt));
      const endpoint = main ? "design-flow" : adapted ? "gds-adapter" : "run";
      const task = await api("/api/projects/execution/" + endpoint, {
        name: request.name, project_id: request.projectId, ...receipt, prompt,
      });
      if (task.project_id !== request.projectId) throw new Error("任务回执与项目不匹配。");
      sessionStorage.removeItem(retryKey);
      if (!isCurrent(request)) return;
      if (!request.tasks.has(task.task_id)) request.tasks.set(task.task_id, task);
      showStatus();
      history.render(request);
      form.reset();
      gds.reset();
    } catch (error) {
      const rejected = error.status >= 400 && error.status < 500;
      if (retryKey && rejected) sessionStorage.removeItem(retryKey);
      if (isCurrent(request)) showStatus(retryKey && !rejected ? "请求结果待核对。再次提交相同任务可核对回执。" : error.message);
    } finally {
      request.submitting = false;
      if (isCurrent(request)) submit.disabled = false;
    }
  });

  async function openWorkflow(workflow, topic, sourceId) {
    const request = scope;
    if (!request || !isCurrent(request)) return false;
    if (!await gds.select(workflow, () => isCurrent(request), sourceId)) return false;
    if (topic) input.value = topic;
    input.focus();
    return true;
  }

  return { update, observedRevision, openWorkflow, openTask: history.openTask };
}
