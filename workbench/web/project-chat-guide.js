"use strict";
const projectChatStatuses = {
  queued: "已排队", starting: "正在连接执行器", session_ready: "已连接原生会话",
  running: "正在执行", stopping: "正在停止", paused: "已暂停", cancelled: "已取消",
  unavailable: "执行器不可用", invalid_result: "结果未通过校验", missing_session: "原生会话不可用",
  awaiting_answer: "等待您确认...", retryable: "这一步可以重试", completed: "已完成",
};
const projectChatDiagnostics = {
  restricted_request: "安全限制已拦截此请求，未提交给模型。请只输入设计内容或公开研究主题。",
  executor_not_installed: "本机 OpenCode 安装未通过工作台校验。",
  no_model_available: "OpenCode 当前没有可用模型。",
  executor_scope_unverified: "OpenCode 的权限范围尚未通过校验，原消息已保留。",
  provider_free_limit: "OpenCode 当前触及提供方免费额度。",
  provider_content_filtered: "请求被模型提供方拦截。已生成的研究预览仍可查看。",
  main_proposal_denied: "设计请求未通过工作流校验。",
  ...executionRecoveryDiagnostics,
  outcome_unknown: "工作台尚无法确认原操作的结果。",
  opencode_shared_auth_unavailable: "本机无法验证支持统一登录的 Local 01 OpenCode。",
  opencode_shared_auth_scope: "本机无法验证 Local 01 的 ChatGPT 登录目录。",
  opencode_chat_login_required: "消息已保存。请登录 Local 01 的 ChatGPT 账号后重试。",
  opencode_chat_model_unavailable: "指定的 ChatGPT 模型暂不可用，可以稍后重试这条消息。",
  opencode_research_login_required: "请登录 Local 01 的 ChatGPT 账号后，在聊天中继续原研究步骤。",
  opencode_research_model_unavailable: "已登录，但指定的 ChatGPT 模型暂不可用。可稍后在原步骤重试。",
  gds_research_search_unavailable: "当前没有核验到可用的公开搜索结果。可在原步骤重试或检查项目执行器。",
  gds_package_missing: "本机尚未准备好这项设计能力。",
  gds_package_invalid: "这项设计能力未通过本机校验。",
};
function projectChatMessage(document, label, text, role, turn) {
  const row = document.createElement("article");
  row.className = "project-chat-message";
  row.dataset.role = role;
  const name = replyHeading(document, label, turn);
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
          action: "retry_unsent",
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
// AD-9, ADR-0035. Only an explicitly selected design composer can delegate.
function guideIntent(state, text, attachment, explain) {
  if (state.mode !== "design") return state.mode;
  const goal = text.trim();
  if (!state.referenceChoice && /^(?:下一步(?:是什么|怎么做)?|what(?:'s| is) next)[？?。!！]*$/i.test(goal)) {
    explain(state.guidance);
    return;
  }
  if (/^(?:讨论|聊聊|先聊|先讨论|discuss\b|let['’]s talk\b)/i.test(goal)) return "chat";
  if (/(?:只(?:想|要|是)?|仅(?:仅)?|就)(?:先)?(?:讨论|聊聊|聊一下|聊一聊|聊下|探讨)|\b(?:just|only)\s+(?:discuss|talk|chat)\b/i.test(goal)) return "chat";
  if (/(?:不要|不用|不需要|不想|暂不|先不|别|停止|取消|无需|禁止)\s*(?:再|直接|立即|继续|自动|帮我|给我|去)*\s*(?:生成|新建|制作|创建|编写|整理|起草|撰写|写|修改|更新|执行|启动|派工|做)|\b(?:do not|don['’]t|never)\s+(?:generate|create|draft|write|make|start|run)\b/i.test(goal)) return explain("已保留原文。要先讨论什么？尚未派工。");
  if (projectMaterialQuestion(text)) return "public";
  if (/^(?:c|continue|继续)[.!。！]*$/i.test(goal)) {
    explain("请先回到待确认的步骤，再直接输入回答或选择「继续」。");
    return;
  }
  // Free-form ideas belong to the main chat even when they mention a design artifact.
  // Do not turn questions, incomplete commands or a bare attachment into design jobs.
  if (!goal || (attachment && /^(?:帮我设计|设计|生成|创建|create|design)$/i.test(goal))) {
    explain("请说明如何使用附件。尚未派工。");
    return;
  }
  if (/禁止联网|不得联网|不要联网|不许联网/.test(goal)) return explain("已保留原文，未联网。");
  if (/[?？]$|哪个|哪一个|哪种|怎么|如何|为什么|是否|能不能|有何区别|有什么区别|[吗呢][。！!]*$|^(?:what|why|how|when|where)\b|(?:简报|头脑风暴)\s*还是\s*(?:简报|头脑风暴)|\b(?:which|versus|vs|(?:brief|brainstorm)\s+or\s+(?:brief|brainstorm))\b/i.test(goal)) return "chat";
  const action = /(?:生成|新建|制作|创建|编写|整理|起草|撰写|写|修改|更新|完善|核验|核对|验证|评审|设计(?!稿|文档))|\b(?:design|develop|draft|create|validate|write|generate|prepare|check|update|review)\b/i;
  const target = /简报|头脑风暴|发散|设计稿|机制|叙事|交互|视觉|游戏设计|设计文档|\b(?:brief|brainstorm|narrative|ux|gdd|prd)\b/i;
  const direct = /^(?:请|帮我|先|给我|麻烦|重新|继续|\s)*(?:头脑风暴|创意发散|(?:设计|制作|创建|生成|编写)(?:一个|一款|一份).+|(?:please\s+)?(?:brainstorm|develop|design)\s+.+)/i;
  const verb = action.exec(goal);
  const object = verb && goal.slice(verb.index + verb[0].length);
  return direct.test(goal) || (object && target.test(object)) ? "design" : "chat";
}
function projectChatNextAction(state, project, revision, designSource) {
  const started = designStarted(state);
  const inProgress = designResumePoint(state, designSource) || (!started && state.mode !== "design" &&
    state.turns.findLast(t => t.kind === "research" && !t.inherited && t.activity && t.activity.option_current !== false &&
      !obsoleteResearchStart(state,t) && (["queued","starting","session_ready","running","stopping","awaiting_answer",
        "paused","retryable","invalid_result"].includes(t.activity.status) || canResumeResearchWithoutSession(t.activity))));
  if (inProgress) {
    const task = inProgress.activity;
    const kind = inProgress.kind === "research" ? "公开研究" : "设计任务";
    const verb = stageQuestion(state,inProgress) || ["awaiting_answer", "retryable", "paused", "invalid_result"].includes(task.status) ||
      canResumeResearchWithoutSession(task) ? "继续" : "查看";
    return { key: "activity", task, label: verb + kind,
      reason: pausedResearch(inProgress) ? "回到主会话查看暂停的研究，不会重新搜索。" :
        stageQuestion(state,inProgress) || canAnswerGDSCheckpoint(task) ? "在步骤卡里答复，主聊天可以继续讨论。" : "在右侧子会话查看任务状态。" };
  }
  const savedResearch = started || !state.isMain || state.branch ? null : project.option_state?.research_task;
  const last = state.turns.findLast(turn => turn.kind === "research")?.activity;
  if (!started && state.isMain && !state.branch && state.research?.choice === "enabled" && closedResearchReason(last) &&
      last.option_current !== false && (!savedResearch || savedResearch.current && savedResearch.task_id === last.task_id))
    return {key:"compose", mode:"research", label:"新建公开研究", reason:"可先讨论游戏、目标和范围，确认主题后再搜索。"};
  if (savedResearch?.current && savedResearch.task_id && !state.turns.some(t => t.activity?.task_id === savedResearch.task_id && obsoleteResearchStart(state,t)) &&
      (savedResearch.status !== "completed" || !state.turns.some(t => t.activity?.task_id === savedResearch.task_id))) return {
    key: "saved-research", taskId: savedResearch.task_id, label: "查看已保存的公开研究",
    reason: "在主会话查看已保存的内容，再决定是否激活公开研究。",
  };
  const hasDraft = project.design_inputs?.some(input => input.revision === revision) ||
    (project.design_preview?.status === "ready" && project.revision === revision);
  if (designSource === null) return {key:"checks", designSource, label:"查看 GDD 核验", reason:"已有设计稿，查看核验时可选择具体版本。"};
  const draft = state.guideInputs?.drafts?.find(d => designSource && d.source_id === designSource);
  if (draft && draftStage(draft) !== "ready") return {key:"checks", designSource, label:"查看 GDD 核验", reason:draftAdvice(draft)};
  if (designSource || hasDraft) return { key: "checks", designSource, label: "查看 GDD 核验",
    reason: "当前修订已有 GDD。先查看原稿核验结果，再处理需要修改的地方。" };
  const brief = state.guideInputs?.briefs?.length || state.turns.some(turn => turn.activity?.gds?.workflow_id === "gds-create-game-brief" &&
    turn.activity.status === "completed" && turn.activity.option_current !== false);
  if (brief) return {key:"compose", mode:"design", label:"继续设计", reason:"简报已保存。可以开始编写 GDD，或继续讨论设计。"};
  if (state.needsResearch && (state.mode === "design" || !state.suggested)) return {
    key: "research", mode: "research", label: "填写公开研究主题", reason: "可以从同类游戏的玩法或玩家反馈入手。只填写适合公开检索的主题。",
  };
  if (state.turns.length || project.sources?.length) return { key: "compose", mode: "design", label: "准备设计任务",
    reason: "写下下一步设计目标并发送。" };
  return { key: "compose", label: "写下设计想法",
    reason: "从一个创意、玩家要做的事或需要决定的问题开始。已有文稿可以在项目操作中导入。" };
}
function bindProjectChatGuide(document, api, active, getScope, refresh, recallResearch, focusMode, focusCheckpoint) {
  const flow = document.getElementById("project-flow");
  const delivery = state => flow?.delivery?.project_id === state.project.id && flow.delivery.root_id && flow.delivery;
  const guide = document.getElementById("project-chat-guide");
  const hint = document.getElementById("project-chat-guide-text");
  const next = document.getElementById("project-chat-next-action"), skip = document.getElementById("project-chat-research-skip");
  const visibility = bindGuideVisibility(document, api, guide);
  const notice = document.getElementById("project-chat-guide-note");
  let shown, recommendation, pending = false;
  function render(state, blocked) {
    if (state !== shown) notice.textContent = "";
    const designing = (shown = state).mode === "design";
    // ADR-0041. The guide and the child editor share one dismissal and reveal control.
    const checkpoint = globalThis.activeCheckpointTurn?.(state,api);
    guide.hidden = !checkpoint && ((!state.loaded && !state.turns.length) || !state.isMain && !designing || state.mode === "research");
    const navigation = projectChatPanels.get(document);
    const project = navigation?.project() || state.project;
    state.needsResearch = state.isMain && !state.branch && !designStarted(state) && state.research?.choice === "enabled" &&
      !project.option_state?.research_task && !state.turns.some(turn => turn.kind === "research");
    const briefs = state.guideInputs?.briefs || [];
    const changed = () => {
      if (!active(state)) return;
      notice.textContent = "";
      if (state.refreshDraftStatus && globalThis.bindChatActions) state.refreshDraftStatus();
      else render(state, blocked);
    };
    guidePicker(document, "guide-brief", project.id, briefs, designing && briefs.length > 0, blocked, "简报", state, changed);
    const drafts = state.guideInputs?.drafts || [];
    guidePicker(document, "guide-draft", project.id, drafts, designing && (drafts.length > 0 || !!state.designInputs?.draft), blocked, "GDD", state, () => {
      // Only an explicit draft choice may replace a deliberate historical inspection.
      if (active(state)) state.revealDraft = state.designInputs?.draft?.version_id;
      changed();
    });
    const draftChoice = drafts.find(d => d.version_id === document.getElementById("guide-draft").value);
    const designSource = draftChoice?.source_id ?? (drafts.length || state.designInputs?.draft ? null : undefined);
    if (state.loaded) {
      const flow = document.getElementById("project-flow");
      const briefVersion = document.getElementById("guide-brief").value;
      state.guideSource = designSource; state.guideBrief = briefVersion;
      flow?.observe?.({designSource, briefVersion, draftVersion:draftChoice?.version_id});
      if (flow?.observe && designSource && state.revealDraft === draftChoice.version_id &&
          document.getElementById("rule-checks")?.selectSource?.(designSource)) delete state.revealDraft;
    }
    recommendation = projectChatNextAction(state, project, navigation?.revision(project) ?? project.revision, designSource);
    state.hasDesign = recommendation.key === "checks";
    const progress = flow?.readProgress?.(project.id);
    state.designNext = state.hasDesign && (!delivery(state) || progress?.needsMechanics) && designStep(progress,draftChoice);
    if (state.designNext) recommendation = state.designNext;
    if (flow?.readProgress) flow.refreshGuide = ()=>{ if (active(state) && state.loaded) state.refreshDraftStatus?.(); };
    if (designing && !guide.hidden) {
      const offer = state.needsResearch ? "建议先进行公开研究。可从加号打开「公开领域研究」，也可以直接继续创作。 " : "";
      const draft = state.attachment ? "、所附文字" : "", reference = state.referenceChoice ? "、已选参考" : "";
      const intro = offer + "「" + project.name + "」的 GDD 创作将参考本次输入" + draft + reference +
        "。发送前可调整。直接输入想法或问题即可发散讨论，输入「创建简报 + 已确定内容」启动创作。例如，失败后什么会让玩家愿意再试一次？";
      if (recommendation.key === "compose" && !recommendation.mode) recommendation.mode = "design";
      const prepare = drafts.length || state.hasDesign ? "" : briefs.length ? " 输入「生成 GDD」使用游戏简报。" : " 请先从已有想法整理简报，再生成 GDD。";
      const options = project.option_state;
      const fit = options?.draft_narratives?.find(s => s.source.source_id === draftChoice?.source_id);
      const story = options?.choices?.narrative?.choice === "declined" ? "" :
        fit ? " 「" + fit.event + "」影响「" + fit.consequence + "」。可在项目选项采用或拒绝叙事。" : " 可输入「创建叙事」。";
      const branches = draftChoice?.ready && fit && state.designNext?.id!=="mechanics" ? story : "";
      state.guidance = [globalThis.bindChatActions ? offer.trim() : intro, recommendation.reason, globalThis.bindChatActions ? "" : prepare.trim(), branches.trim()].filter(Boolean).join("\n");
    }
    if (flow) flow.changedDelivery = () => {
      if (!active(state)) return;
      changed();
      state.deliveryAnswer?.(flow.delivery?.project_id === state.project.id ? flow.delivery : undefined);
    };
    if (flow) flow.prepareDelivery = () => active(state) && state.loaded && !blocked && !!delivery(state) && focusMode("design");
    if (delivery(state)) {
      recommendation = {key:"delivery", label:delivery(state).owner?.current ? "在摘要核对签认版本与导出" : "查看预审材料", reason:delivery(state).reason};
      state.guidance = recommendation.reason;
    }
    next.textContent = recommendation.label; next.dataset.route = recommendation.key;
    next.dataset.mode = recommendation.mode || "";
    next.disabled = !state.loaded || (["compose", "research"].includes(recommendation.key) && blocked);
    hint.textContent = checkpoint ? "请在下方核对当前步骤，也可以继续在主会话讨论。" :
      designing ? state.guidance : recommendation.reason;
    skip.hidden = !state.isMain || designStarted(state) || recommendation.key !== "research" &&
      (state.research?.choice !== "undecided" || recommendation.key !== "compose");
    skip.disabled = blocked || pending;
    visibility(state, checkpoint?.activity || recommendation.task);
    return pending;
  }
  next.addEventListener("click", async () => {
    if (!shown || !active(shown) || next.disabled) return;
    if (recommendation.key === "stage") {
      if (recommendation.id==="mechanics") openMechanics(document,shown,active,focusMode,notice,recommendation.extract && (text=>notice.textContent=text));
      else flow.querySelector('[data-step="'+recommendation.id+'"]')?.click();
    } else if (recommendation.key === "delivery") {
      flow.openDelivery?.();
    } else if (recommendation.key === "activity") {
      const task = recommendation.task;
      if (designResumePoint(shown)?.activity === task) return resumeCreation(shown,focusMode);
      if (focusCheckpoint(task)) return;
      const card = document.getElementById("project-chat-activity-" + task.task_id);
      card?.focus();
      card?.scrollIntoView({ block: "nearest" });
    } else if (recommendation.key === "saved-research") {
      const saved = (projectChatPanels.get(document)?.project() || shown.project).option_state?.research_task;
      if (saved?.task_id === recommendation.taskId) await recallResearch(shown, saved);
    } else if (recommendation.key === "checks") {
      openGuideChecks(document,shown,active,focusMode,recommendation.designSource,notice);
    } else {
      focusMode(recommendation.mode || "chat");
    }
  });
  skip.addEventListener("click", async () => {
    const state = shown;
    if (!state?.isMain || !active(state) || skip.disabled || pending) return;
    const choice = state.research;
    if (!["undecided", "enabled"].includes(choice?.choice)) return;
    const namespace = ["local01.chat.research-skip", state.workspace, state.project.id, choice.generation].join(".") + (api.cacheScope || "");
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
  return { render, busy: () => pending, question(state, text, input) {
    return answerOrientation(state, text, input, focusMode, notice) ||
      (!state.referenceChoice && deliveryQuestion(state, text, flow, delivery(state), active, notice, recommendation));
  }, intent(state, text, attachment) {
    delete state.deliveryAnswer; notice.textContent = "";
    state.designSelection = null;
    const kind = guideIntent(state, text, attachment, message => { notice.textContent = message; });
    if (kind === "public") return "design";
    if (kind === "design" && delivery(state)) return deliveryBranch(state, text, delivery(state), notice);
    const briefRequest = /(?:新建|创建|生成|编写|制作|整理|起草|撰写|写|\b(?:create|draft|write|generate|prepare)\b)([^，。！？,;；!?\n]*?)(?:简报|\bbrief\b)(?!中的|里的|的)/i.exec(text);
    if (briefRequest && !/根据|基于|利用|参考|使用|按照|针对|借助|\b(?:from|for|using|based on)\b/i.test(briefRequest[1])) return kind;
    if (kind === "design" && state.guideInputs && guideCreatesGDD(text)) {
      const brief = document.getElementById("guide-brief").value;
      if (!brief) {
        notice.textContent = state.guideInputs.briefs.length ? "请先选定本次写作的来源文件。" : "还没有可用简报。请直接输入「创建简报」，沿用已讨论的想法。";
        if (state.guideInputs.briefs.length) chooseGuideFile(document,state,active,"brief");
        return;
      }
      if (state.guideInputs.drafts?.length) {
        const same = state.threadId && projectChatPanels.get(document)?.project()?.design_inputs?.some(
          item => !item.edit_blocked && item.thread_id === state.threadId);
        const prompt = same ? "将根据简报重新生成当前会话的 GDD，原内容保留在修订历史中。确定继续吗？" :
          "项目已有 GDD。继续将在本会话创建独立版本，原会话的工作稿不变。确认创建吗？";
        if (!document.defaultView?.confirm?.(prompt)) {
          notice.textContent = "已取消生成，未发送任务。";
          return;
        }
      }
      state.designSelection = {brief};
    } else if (kind === "design" && state.guideInputs && /叙事|视觉|交互|\bnarrative\b|\bux\b/i.test(text) &&
        !/头脑风暴|brainstorm|validate|\bprd\b/i.test(text)) {
      const draft = document.getElementById("guide-draft").value;
      const item = state.guideInputs.drafts?.find(i => i.version_id === draft);
      if (!item?.ready) {
        notice.textContent = item?.brief_verified === false ? "请先在成果目录中为这份 GDD 核对并确认复用简报。" :
          !item && state.guideInputs.drafts?.length ? "请先选定本次创作使用的 GDD。" :
          "请先保存含核心循环、主要机制和目标体验的 GDD 初稿。目前可直接输入想法进行讨论。";
        if (!item && state.guideInputs.drafts?.length) chooseGuideFile(document,state,active,"draft");
        return;
      }
      if (/叙事|narrative/i.test(text) && state.project.option_state?.choices?.narrative?.choice === "declined") {
        notice.textContent = "此前已拒绝叙事。如需重开，请在项目选项中选择「重新开启叙事」。";
        return;
      }
      state.designSelection = {draft};
    }
    return kind;
  }};
}
