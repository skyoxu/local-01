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

// AD-6, ADR-0035. Imports can update the project before polling observes the new revision.
function artifactInvalidation(document) {
  let previous;
  return (selection, revision, choices, published = false, inputs = []) => {
    const version = JSON.stringify([revision, choices?.research?.generation, choices?.narrative?.generation, inputs]);
    const changed = previous?.selection === selection && previous.version !== version;
    previous = { selection, version };
    if (published || changed) document.dispatchEvent?.(new CustomEvent("local01-artifacts"));
  };
}

function bindTasks(document, api, selectedProject, selectionToken, gds, observeOptions, observeReviewInputs, focusCheckpoint) {
  const invalidate = artifactInvalidation(document);
  const form = document.getElementById("execution-form");
  const input = document.getElementById("execution-prompt");
  const note = document.getElementById("execution-note");
  const statuses = {
    queued: "已登记", starting: "正在启动执行器", session_ready: "已确认原生会话", running: "正在执行",
    stopping: "正在停止", paused: "已暂停", cancelled: "已取消", unavailable: "当前无法执行", missing_session: "原生会话不可用",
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
    executor_scope_unverified: "无法确认执行器的任务权限范围。",
    ...executionRecoveryDiagnostics,
    outcome_unknown: "请求结果待核对。", session_unavailable: "找不到已登记的原生会话。",
    codex_not_installed: "找不到支持的 Codex CLI。", codex_turn_failed: "Codex 任务执行失败。",
    codex_scope_unverified: "无法确认 Codex 的工具和输入范围。",
    invalid_design_result: "执行器返回的设计记录无法验证，可用同一任务重试。",
    invalid_gds_result: "GDS 返回的步骤或候选材料无法验证。",
    mechanics_input_too_large: "自动分段后仍有内容超过单次 256 KiB 或所选模型的上下文预算。原稿已保留，请拆分过长的单行、精简修正内容或选择上下文更大的模型。",
    invalid_mechanics_result: "提取回包无法按原文核对。",
    invalid_pillar_result: "支柱评审回包无法按原文核对。",
    gds_research_search_unavailable: "当前未取得可核对的公开搜索结果。",
    opencode_research_login_required: "请登录 Local 01 的 ChatGPT 账号，再重试此步骤。",
    opencode_shared_auth_unavailable: "本机无法验证支持统一登录的 Local 01 OpenCode。",
    opencode_shared_auth_scope: "本机无法验证 Local 01 的 ChatGPT 登录目录。",
    opencode_research_model_unavailable: "已登录 ChatGPT，当前任务使用的模型暂不可用。",
    opencode_chat_login_required: "原任务未发送。请先登录 Local 01 的 ChatGPT。",
    opencode_chat_model_unavailable: "当前订阅不支持所选模型或思考深度，请核对后重试。",
    gds_workflow_blocked: "当前工作流需要补充信息。",
    gds_package_missing: "找不到锁定的本地 GDS 安装包。",
    gds_package_invalid: "本地 GDS 安装包未通过校验。",
    gds_original_changed: "原件或配套文件已变化。请刷新成果目录，重新核对原文。",
    codex_native_skill_unverified: "无法核对 Codex 当前任务的原生技能调用。",
    opencode_native_skill_unverified: "无法核对 OpenCode 当前任务的原生技能调用。",
    main_proposal_denied: "助理提出的任务超出当前项目、修订或允许的工作流范围。",
    option_superseded: "该任务属于较早的项目选择或修订。请从当前项目选择开始。",
  };
  let scope = null;
  let timer;
  api.onClose?.(() => clearTimeout(timer));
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
    return !api.closed && scope === request && selectionToken() === request.selection && selectedProject()?.id === request.projectId;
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
      const read = beginDesignRead();
      const updates = request.workspaceId
        ? await replayExecutionEvents(api, request, isCurrent)
        : await loadExecutionSnapshot(api, request, isCurrent);
      if (!updates || !isCurrent(request)) return;
      // ADR-0035. Forward only verified state transitions, never raw task payloads.
      for (const {task,cursor} of updates.events ?? updates.tasks ?? []) {
        if (!api.activity) break;
        const label = task.gds ? "子智能体 · " + publicDesignLabel(task.gds.workflow_id) :
          task.mechanics ? "机制提取" : task.pillars ? "支柱评审" : task.role === "delivery-preflight" ? "交付预审" :
          task.role === "local01-design-flow" ? "GDD 创作" : task.role === "design-child" ? "子智能体" : "执行器";
        api.activity?.({project:request.projectId, key:"task:"+task.task_id, cursor,
          status:task.status, label, baseline:!updates.events});
      }
      const previousRevision = observedRevision(selectedProject());
      let sourcesChanged = false;
      observeOptions(updates.option_state);
      if (Number.isSafeInteger(updates.project_revision) && updates.project_revision >= 0) {
        request.projectRevision = Math.max(request.projectRevision ?? 0, updates.project_revision);
        document.getElementById("summary-revision").textContent = "v" + observedRevision(selectedProject());
      }
      if (updates.design_inputs_complete === true && Array.isArray(updates.design_inputs)) {
        const project = selectedProject();
        project.design_inputs = mergeDesignInputs(project, { id: updates.project_id,
          revision: updates.project_revision, cursor: updates.cursor,
          design_inputs: updates.design_inputs, design_inputs_complete: true }, read, observedRevision(project));
        request.mechanicsInputs = project.design_inputs;
        gds.update(project);
        sourcesChanged = mechanics.update();
        pillars.update();
      }
      if (sourcesChanged || observedRevision(selectedProject()) > previousRevision) {
        history.refreshSources(request, !sourcesChanged);
      }
      document.getElementById("project-flow")?.observe?.({
        revision: observedRevision(selectedProject()), tasks: [...request.tasks.values()],
      });
      invalidate(request.selection, observedRevision(selectedProject()), selectedProject().option_state?.choices,
        (updates.events ?? updates.tasks)?.some(({ task }) => task.gds && task.status === "completed"), selectedProject().design_inputs);
      history.retryPillars(request);
      portfolio.update();
      ruleChecks.update();
      ruleChecks.refresh();
      observeReviewInputs();
      history.render(request);
      await readAnswerPreviews(request);
      if (api.invitedIdleMs && ![...request.tasks.values()].some(task =>
        ["queued","starting","session_ready","running","stopping"].includes(task.status))) nextDelay = api.invitedIdleMs;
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
    if (project) invalidate(selection, observedRevision(project), project.option_state?.choices, false, project.design_inputs);
    gds.update(project);
    if (scope?.projectId === project?.id && scope?.selection === selection) {
      const revisionAdvanced = scope && project.revision > scope.projectRevision;
      if (revisionAdvanced) scope.projectRevision = project.revision;
      if (scope) scope.mechanicsInputs = project.design_inputs;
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
      const identity = { prompt, main, workflow_id: scope.workflow_id, mode: scope.mode, source_id: scope.source_id,
        validation_sha256: scope.validation_sha256, brief_version: scope.brief_version };
      const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(identity)));
      const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
      if (!isCurrent(request)) return;
      const key = "local01.executionRetry." + request.projectId + "." + hash + (api.cacheScope || "");
      const receipt = JSON.parse(sessionStorage.getItem(key)) || { operation_id: crypto.randomUUID(), ...scope };
      // Recheck the exact source after the asynchronous digest, including saved retry metadata (AD-6).
      const current = (scope.source_id || scope.brief_version) && gds.request(observedRevision(selectedProject()));
      if (receipt.brief_version !== scope.brief_version || current && current.brief_version !== scope.brief_version) {
        throw new Error("简报版本已变化，请重新核对后提交。");
      }
      if (receipt.validation_sha256 !== scope.validation_sha256 ||
          (current && current.validation_sha256 !== scope.validation_sha256)) {
        throw new Error(diagnostics.gds_original_changed);
      }
      if (receipt.source_id !== scope.source_id || (scope.source_id && (current.source_id !== scope.source_id ||
          current.base_revision !== scope.base_revision || receipt.base_revision !== scope.base_revision))) {
        throw new Error("GDD 来源已变化，请重新核对后提交。");
      }
      if (!sessionStorage.getItem(key) && receipt.workflow_id === "gds-gdd" && receipt.mode !== "validate" &&
          project.design_inputs?.some(item => item.kind === "generated") &&
          !document.defaultView?.confirm?.("此项目已有 GDD。此操作将单独生成新版本，不会修改已有文档。确认创建吗？")) {
        showStatus("已取消生成，未发送任务。");
        return;
      }
      retryKey = key;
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

  async function openWorkflow(workflow, topic, sourceId, validationDigest) {
    const request = scope;
    if (!request || !isCurrent(request)) return false;
    if (!await gds.select(workflow, () => isCurrent(request), sourceId, validationDigest)) return false;
    if (topic) input.value = topic;
    input.focus();
    return true;
  }

  return { update, observedRevision, openWorkflow, openTask: history.openTask };
}
