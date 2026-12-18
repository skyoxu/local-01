"use strict";
// Project timeline and composer follow the OpenBot message conventions. See OPENBOT.md.
function bindProjectChat(document, api, selectedProject, revision, workspaceIdentity, openTask,
    navigation = () => null, onConversationChange = () => {}, root) {
  const get = id => document.getElementById("project-chat" + id);
  const panel = get("");
  const input = get("-text");
  const timeline = get("-timeline");
  const composer = bindProjectChatComposer(document, focusMode, () => attachments.pick());
  const setNote = composer.setNote;
  let view;
  let timer;
  api.onClose?.(() => clearTimeout(timer));
  const active = state => !api.closed && view === state && selectedProject()?.id === state.project.id;
  const attachments = bindProjectChatAttachment(document, () => view, active, render);
  const scope = state => ({ name: state.project.name, project_id: state.project.id });
  const key = state => "local01.chat.pending." + state.workspace + "." + state.project.id + (api.cacheScope || "");
  const latest = state => state.turns.at(-1);
  const running = task => ["queued", "starting", "session_ready", "running", "stopping"].includes(task?.status);
  const uncertain = task => task?.status === "paused";
  const canContinue = task => (task?.session_id && task.status !== "missing_session") || cancelledUnsentChat(task);
  const visibleTask = turn => turn?.activity || turn?.task;
  const guide = bindProjectChatGuide(document, api, active, scope, state => refreshSoon(state, 0),
    bindResearchRecall({api, active, scope, render, focusMode, readChild, selectedProject}), focusMode, focusActivity);
  const activity = bindProjectChatActivities(document, api, active, scope, state => refreshSoon(state, 0));
  const childChat = bindProjectChildChat(document, api, () => view, active, scope,
    activity, state => refreshSoon(state, 0), render, openChild, openTask, () => revision(selectedProject()));
  const branches = bindChatBranches(document, api, active, scope, validate, open, render, refreshSoon);
  const drafts = projectChatDrafts(input, setNote, conversationViews(api, root, input, active, setNote));
  function edited() {
    if (view && !view.loaded) (view.earlyInput ??= new Map()).set(view.mode, input.value);
    if (view?.nameError) { view.nameError = ""; setNote(); }
    if (view) view.mainEdit = input.value && mainTargetKey(view, mainSkillTurn(view));
    drafts.save(view);
    if (view && active(view)) {
      if (view.progressOnly) render(view);
      else updateButton(view);
    }
  }
  input.addEventListener("input", edited);
  bindArtifactMentions(document, api, () => view, active, render);
  globalThis.bindPillarDraft?.(document, api, () => view, active, render, focusMode);
  const branchKey = state => "local01.chat.branch." + state.workspace + "." + state.project.id + (api.cacheScope || "");
  function validate(state, result) {
    if (!result || result.workspace_id !== state.workspace || result.project_id !== state.project.id) {
      throw new Error("对话收据与当前项目不匹配。");
    }
    return result;
  }
  function blockedTask(task) {
    return running(task) || uncertain(task) || verifiedGap(task);
  }
  async function readChild(state, operation, kind) {
    const { turn } = validate(state, await api("/api/projects/chat/history", { ...scope(state), operation_id: operation }));
    if (!turn || turn.thread_id !== state.threadId || turn.operation_id !== operation || turn.kind !== kind) {
      throw new Error("子会话不属于当前对话。");
    }
    return mergeChatTurn(state, state.turns.find(item => item.operation_id === operation) || state.detachedTurn, turn);
  }
  function selectChild(state, turn) {
    if (state.mechanismTab) state.mechanismTab.selected = false;
    if (!state.loaded) state.earlyChild = true;
    if (projectChildId(projectChatSkillTurn(state)) !== projectChildId(turn)) state.discussion = false;
    state.hiddenChildren.delete(projectChildId(turn));
    state.rightOpen = true;
    state.childrenOpen = true;
    state.skillOperation = turn.operation_id;
    state.childKind = turn.kind;
    state.replyTaskId = turn.operation_id ? undefined : turn.activity?.task_id;
    state.detachedTurn = turn.operation_id && !state.turns.includes(turn) ? turn : null;
  }
  async function openChild(state, skill) {
    if (!active(state)) return;
    const selection = ++state.childSelection;
    try {
      const turn = skill.external ? state.externalActivity : state.turns.find(item => item.operation_id === skill.operation_id) ||
        await readChild(state, skill.operation_id, skill.kind);
      if (!active(state) || state.childSelection !== selection) return;
      selectChild(state, turn);
      render(state);
      childChat.focus();
    } catch (error) {
      if (active(state) && selection === state.childSelection) setNote(error.message);
    }
  }
  function accept(state, turn, revision) {
    const request = state.request;
    if (!turn || turn.operation_id !== request.operation_id || !matchesProjectArtifactRequest(request, turn) || !sameMentions(request.view_guard,turn)
        || (turn.kind || "chat") !== (request.kind || "chat")
        || request.attachment?.filename !== turn.attachment?.filename
        || (request.thread_id && turn.thread_id !== request.thread_id)
        || turn.task.project_id !== state.project.id || turn.task.workspace_id !== state.workspace) {
      throw new Error("发送收据与原消息不匹配。");
    }
    const staged = drafts.release(state, request, turn);
    if (state.record && request.view_guard) {
      if (!staged && Number.isSafeInteger(revision) && state.record.address.thread_id === turn.thread_id)
        state.record.revision = revision;
      else {
        state.loaded = false;
        state.record = null;
      }
    }
    state.threadId = turn.thread_id;
    api.syncGddThread?.();
    if (state.receiptThread) restoreLoadingInput(state, api.cacheScope);
    if (state.isMain && !state.branch) state.mainThreadId = turn.thread_id;
    if (!state.turns.some(item => item.operation_id === turn.operation_id)) state.turns.push(turn);
    if ((turn.kind || "chat") === "chat") state.nativeTask = turn.task;
    state.request = null;
    state.check = false;
    state.scrollToEnd = true;
    sessionStorage.removeItem(key(state));
    clearSentDraft(state, request, input);
    if (request.attachment && state.attachment === request.attachment) state.attachment = null;
    if (request.skill_reference && state.referenceChoice?.operation_id === request.skill_reference) state.referenceChoice = null;
    if (turn.kind === "research" || turn.kind === "design") {
      (state.mainTarget ??= {})[turn.kind] = turn.operation_id;
      state.mainEdit = state.stageScreen = null;
    }
    setNote();
  }
  function refreshSoon(state, delay) {
    clearTimeout(timer);
    if (!api.closed) timer = setTimeout(() => refresh(state), delay);
  }
  async function refresh(state) {
    if (!active(state) || state.busy || state.inFlight || state.forking) return;
    // ADR-0035. Only an ordinary background read may yield to an explicit send.
    const read = state.busy = {background:state.loaded && !state.request};
    try {
      if (state.request) {
        const { turn } = validate(state, await api("/api/projects/chat/history", {
          ...scope(state), operation_id: state.request.operation_id,
        }));
        if (!active(state)) return;
        if (turn) accept(state, turn);
        else if (!state.inFlight) {
          state.check = true;
          setNote(state.request?.kind === "research" ? "尚未查到公开研究回执。可点「核对原发送」用原操作重试。" : "尚未找到原发送收据。可用原操作核对并重试。");
        }
      }
      const explicitNew = state.threadId === null;
      const result = validate(state, await api("/api/projects/chat/history", {
        ...scope(state), ...(state.threadId && { thread_id: state.threadId }),
      }));
      if (!active(state) || state.busy !== read) return;
      read.background = false;
      if (!explicitNew) {
        if ((state.threadId && state.threadId !== result.thread_id) ||
            (state.isMain && !result.branch && result.thread_id !== result.main_thread_id)) throw new Error("对话与所选会话不匹配。");
        if (result.thread_id) state.threadId = result.thread_id;
        state.isMain = Boolean(result.branch) || (result.main_thread_id === state.threadId) || state.isMain;
      }
      applyHistory(state, result);
      api.syncGddThread?.();
      if (!state.loaded || state.record && state.threadId !== state.record.address.thread_id) {
        await drafts.load(state);
        if (!active(state)) return;
      }
      retireUnboundRequest(state, key, input);
      if (state.restoreChild) {
        const child = projectChildEntries(state).find(item => item.operation_id === state.restoreChild);
        if (child && !state.skillOperation) {
          state.rightOpen = true;
          state.childrenOpen = true;
          state.skillOperation = child.operation_id;
          state.childKind = child.kind;
        }
        state.restoreChild = null;
      }
      const { skillOperation, childKind } = state;
      if (skillOperation && (state.childrenOpen || !state.detachedTurn) && !result.turns.some(turn => turn.operation_id === skillOperation)) {
        const detail = await readChild(state, skillOperation, childKind);
        if (active(state) && state.skillOperation === skillOperation) {
          const index = state.turns.findIndex(turn => turn.operation_id === skillOperation);
          if (index < 0) state.detachedTurn = detail;
          else state.turns[index] = detail;
        }
      }
      if (state.recall?.turn) await refreshRecalledResearch(state, active, readChild);
      if (state.externalActivity) await refreshProjectExternalCheckpoint(api, state, active, scope, validate);
      if (!active(state)) return;
      childChat.confirm(state);
      const tail = state.nativeTask;
      if (!state.request) {
        if (canRetryStoppedTask(tail)) setNote("已确认未发送，可在原消息下重试原任务。");
        else if (uncertain(tail) && !canRetryChatGPTMessage(tail)) setNote("请核对原发送后再继续。");
        else if (verifiedGap(tail)) setNote("原生会话历史不可读。可确认在此对话中恢复尚未发出的原消息。");
        else if (tail && !canContinue(tail) && !running(tail)) {
          setNote("原生会话不可用。可检查执行器状态后新建对话。");
        }
        else if (state.nameError || !researchStepRequest(input.value)) setNote(state.nameError);
      }
      state.loaded = true;
      render(state);
    } catch (error) {
      if (active(state) && state.busy === read) setNote(error.code === "unknown_chat_thread"
        ? "原会话已失效，请核对项目后自行选择其他会话。未自动重发。" : error.message);
    } finally {
      if (state.busy !== read) return;
      state.busy = false;
      if (active(state)) {
        const pending = state.request || state.turns.some(t => running(visibleTask(t))) || running(state.nativeTask);
        const discussing = running(projectChatSkillTurn(state)?.discussion?.at(-1)?.task);
        refreshSoon(state, pending || discussing || running(state.externalActivity?.activity) || state.mainSending || state.record?.dispatch ? 650 : api.invitedIdleMs || 2400);
      }
    }
  }
  async function submit(state) {
    if (!active(state) || state.inFlight || (state.busy && !state.busy.background)) return;
    state.busy = false;
    state.inFlight = true;
    state.check = false;
    const request = state.request;
    setNote();
    render(state);
    try {
      drafts.hold(state, request);
      if (state.freshRequest === request && !request.view_guard && !request.kind && !request.discussionSlot &&
          !request.attachment && !request.skill_reference && !state.pins.get("chat")?.length && input.value === request.text) {
        state.clearedRequest = request;
        input.value = "";
      }
      if (state.record?.saving) await state.record.saving;
      if (!active(state)) return;
      if (api.operation) drafts.bind(state, request, key);
      const { research_choice, discussionSlot, ...payload } = projectArtifactRequest(request);
      if (research_choice && research_choice.choice !== "enabled") {
        // Register the choice, topic and references in one transaction.
        payload.research_choice = { choice: research_choice.choice, generation: research_choice.generation };
      }
      if (!active(state)) return;
      const result = validate(state, await api("/api/projects/chat/send", { ...scope(state), ...payload }));
      if (!active(state)) return;
      accept(state, result.turn, result.view_revision);
    } catch (error) {
      if (!active(state)) return;
      state.pauseQueue?.(error.code && error.status >= 400 && error.status < 500 && ![401,403].includes(error.status) ? request : null);
      if (state.clearedRequest === request && state.mode === "chat" && !input.value) input.value = request.text;
      if (error.status === 401 || error.status === 403) {
        state.check = false;
        setNote("请用 Windows 启动器重新连接后核对原发送。");
      } else if (error.code && error.status >= 400 && error.status < 500) {
        drafts.release(state, request);
        state.request = null;
        sessionStorage.removeItem(key(state));
        if (error.code === "operation_conflict" && state.record) {
          state.record.halted = true;
          state.viewError = "发送冲突。已保留本页未发输入，请先复制，再刷新核对。";
        }
        const attachmentError = request.attachment && projectChatAttachmentErrors[error.code];
        if (attachmentError) state.attachmentNote = attachmentError;
        else setNote((state.nameError = projectArtifactMessage(error)) || error.message);
      } else {
        state.check = true;
        setNote(request.kind === "research" ? "公开研究回执暂未收到，正在核对原操作。请勿重复发送。" : "未收到发送确认。请核对原操作。");
      }
    } finally {
      state.inFlight = false;
      if (active(state)) {
        render(state);
        if (!state.request && (!document.activeElement || document.activeElement === get("-send"))) input.focus();
        refreshSoon(state, 400);
      }
    }
  }
  function open(project, threadId, request = null) {
    clearTimeout(timer);
    composer.close();
    drafts.save(view);
    const sameProject = view?.project.id === project.id && view.workspace === workspaceIdentity();
    const main = sameProject && threadId && threadId === view.mainThreadId;
    const pendingMain = request?.main && threadId !== sessionStorage.getItem(branchKey({ project, workspace: workspaceIdentity() }));
    view = {
      project, workspace: workspaceIdentity(), threadId, request, turns: [], threads: [], mode: "chat",
      isMain: request?.main ?? threadId === undefined, activities: new Map(), drafts: new Map(), skills: [],
      pins: new Map(), hiddenChildren: new Set(), earlierDrafts: [], rightOpen:true,
      loaded: false, busy: false, scrollToEnd: true, attachment: request?.attachment || null,
      childReplies: new Map(), childSelection: 0, saveDraft: drafts.save, navigation: navigation(project),
    };
    const owner = main || pendingMain || threadId === undefined ? view.navigation?.main_thread_id : threadId;
    drafts.restore(view, owner);
    restoreLoadingInput(view, api.cacheScope);
    timeline.replaceChildren();
    if (request) view.drafts.set(request.discussionSlot || request.kind || "chat", request.text);
    input.value = view.drafts.get(view.mode) || "";
    setNote("正在读取对话…");
    render(view);
    return refresh(view);
  }
  function update() {
    if (api.closed) return;
    const project = selectedProject();
    panel.hidden = !project;
    if (!project) {
      drafts.save(view);
      clearTimeout(timer);
      get("-children").hidden = true;
      view = undefined;
      timeline.replaceChildren();
      input.value = "";
      return;
    }
    if (view?.project.id === project.id && view.workspace === workspaceIdentity()) return;
    const state = { project, workspace: workspaceIdentity() };
    let request;
    try { request = JSON.parse(sessionStorage.getItem(key(state))); }
    catch { sessionStorage.removeItem(key(state)); }
    const thread = request ? request.thread_id ?? (request.main ? undefined : null) :
      drafts.selected(state, sessionStorage.getItem(branchKey(state)) || undefined);
    const info = navigation(project);
    const hidden = info?.hidden.includes(thread);
    return open(project, hidden && !request ? undefined : thread, request);
  }
  const {render:draw, applyHistory, updateButton} = bindChatView({
    current:() => view, document, api, selectedProject, revision, navigation, onConversationChange, branchKey,
    get, composer, setNote, active, attachments, scope, key, latest, uncertain, canContinue, visibleTask,
    guide, childChat, branches, validate, blockedTask, openChild, refreshSoon, open, submit, focusMode,
  });
  function render(state, options) {
    draw(state, options);
    if (active(state) && state.viewError) setNote(state.viewError);
  }
  function focusResearch() {
    const project = selectedProject();
    if (!project || !view || view.request) return false;
    const saved = project.option_state?.research_task;
    const known = saved?.current && view.turns.find(t => t.kind === "research" && t.activity?.task_id === saved.task_id);
    if (known && mainPoint(view, known)) return focusMainTurn(view, known, focusMode);
    if (!view.isMain) open(project, undefined);
    if (!focusMode("research")) return false;
    drafts.save(view);
    return true;
  }
  function switchMode(state, mode) {
    if (state.recall && state.recall.phase !== "read" && !(state.recall.phase === "active" && mode === "research")) state.recall = null;
    const previous = state.mode;
    if (previous === mode) return;
    const carry = mode === "design" && previous === "chat" && !state.request && !state.pins.get(previous)?.length && !state.drafts.has(mode);
    if (carry && state.earlyInput?.has(previous)) {
      state.earlyInput.delete(previous);
      state.earlyInput.set(mode, input.value);
    }
    if (carry) state.drafts.delete(previous);
    else state.drafts.set(previous, input.value);
    if (!carry) input.value = state.drafts.get(mode) || "";
    if (mode === "research") state.referenceChoice = null;
    state.mode = mode;
    state.mainEdit = input.value && mainTargetKey(state, mainSkillTurn(state));
    if (!state.request) { state.nameError = ""; setNote(); }
  }
  function focusMode(mode, researchTask) {
    if (!view || !active(view)) return false;
    if (!view.loaded) view.earlyMode = true;
    switchMode(view, mode);
    render(view);
    input.focus();
    if (researchTask) revealPausedResearch(timeline, researchTask);
    return true;
  }
  function focusActivity(task) {
    if (!view || !active(view) || task.project_id !== view.project.id || task.workspace_id !== view.workspace) return false;
    const choose = turn => { selectChild(view, turn); render(view); childChat.focus(); };
    const known = [...view.turns, view.detachedTurn].find(item => item?.activity?.task_id === task.task_id);
    if (known && view.turns.includes(known) && !known.inherited && known.activity.option_current !== false &&
        (mainPoint(view, known) || pausedResearch(known))) return focusMainTurn(view, known, focusMode);
    if (known) { view.childSelection++; choose(known); return true; }
    if (!canAnswerGDSCheckpoint(task)) return false;
    if (view.record) locateConversationTask(view, task, api, active, readChild, choose, setNote);
    else if (api.operation || view.branch || !view.isMain) return false;
    else choose(view.externalActivity = {kind:task.gds.workflow_id === "gds-domain-research" ? "research" : "design", activity:task});
    return true;
  }
  function focusCheckpoint(task) {
    return canAnswerGDSCheckpoint(task) && focusActivity(task);
  }

  const canNavigate = () => Boolean(view && active(view) && !view.request && !view.forking && !view.inFlight);
  function navigate(thread) {
    if (!canNavigate()) return false;
    const info = navigation(view.project);
    if (thread && info && !info.threads.some(item => item.thread_id === thread)) return false;
    const main = info?.main_thread_id || view.mainThreadId;
    // Studio also passes null before this project's first conversation exists.
    const target = (thread && thread === main) || (!main && thread === null && view.isMain) ? undefined : thread;
    if (target !== view.threadId && thread !== view.threadId) open(view.project, target);
    input.dataset.pointerFocus = "";
    input.focus({ preventScroll: true });
    return true;
  }
  function syncNavigation() {
    if (!canNavigate()) return;
    const info = navigation(view.project);
    if (!info) return;
    if (info.hidden.includes(view.threadId)) open(view.project, info.main_thread_id ? null : undefined);
    else if (view.loaded) render(view);
  }
  const setRight = bindConversationPanels(get, () => view, active, render);
  return { setRight, update, focusResearch, focusCheckpoint, navigate, canNavigate, syncNavigation,
    selectedThread: () => view?.threadId };
}
