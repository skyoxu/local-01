"use strict";

// The null slot belongs to the existing discussion. A separate retained edit can
// be copied, but its receipt address cannot match an answerable checkpoint.
function interviewEditPoint(drafts, child, operation) {
  return drafts.some(d => d.slot === "child" && d.child === child && d.checkpoint === null)
    ? "interview-edit:" + operation : null;
}

// AD-8, ADR-0035. Private copies held only until the corresponding receipt is reconciled.
function conversationDispatch(api, root, pointer, keyFor, capture, canonical, supported, save) {
  // Hold a private copy between saving the sent revision and receiving its new address.
  const transitKey = (state, request) => pointer(state) + ".sending." + request.operation_id;
  function hold(state, request) {
    if (!state.record || request.view_guard || state.freshRequest !== request) return;
    const base = capture(state);
    if (state.queuedRequest === request) {
      // Registration consumes the queued draft. Keep the live slot separate even if text matches.
      const slot = request.discussionSlot || "chat";
      const drafts = base.drafts.filter(d=>d.slot!==slot);
      drafts.push({slot,child:null,checkpoint:null,text:request.text,versions:[]});
      const outgoing = {...base,drafts};
      save(state,outgoing);
      state.transit = {base:outgoing, view:base, revision:state.record.revision, queued:true};
    } else state.transit = {base, view:base, revision:state.record.revision};
    sessionStorage.setItem(state.record.key + ".preparing", JSON.stringify(state.transit));
  }
  function transit(state, request) {
    return state.transit || JSON.parse(sessionStorage.getItem(transitKey(state, request)));
  }
  function release(state, request, turn) {
    if (!supported()) return false;
    const copy = transit(state, request);
    const guard = request.view_guard;
    if (turn && guard && guard.thread_id !== turn.thread_id) {
      // Registration already migrated the position conditionally. Reading the
      // receipt must never act as a new selection, even after a lost response.
      state.receiptThread = turn.thread_id;
      api.recovery?.promote(state.project.id, guard.thread_id, turn.thread_id);
      sessionStorage.setItem(pointer(state), JSON.stringify(turn.thread_id));
    }
    let changed = false;
    if (copy && guard && turn && (copy.queued || canonical(copy.base) !== canonical(copy.view))) {
      const {base, view} = copy;
      const kind = request.kind || "chat";
      if (!copy.queued) view.drafts = view.drafts.filter(d => d.slot !== (request.discussionSlot || kind) || d.text !== request.text ||
        !sameVersions(d.versions,guard));
      if (request.skill_reference === view.reference) view.reference = null;
      const address = {name:state.project.name, project_id:state.project.id, root_id:root(), thread_id:turn.thread_id};
      // Registration consumes one revision even for TXT alone. A newly allocated
      // thread starts at zero. Never adopt a later tab's revision on replay.
      const revision = (guard.thread_id === turn.thread_id ? guard.revision : 0) + 1;
      sessionStorage.setItem(keyFor(address), JSON.stringify({revision, view}));
      changed = true;
    }
    sessionStorage.removeItem(transitKey(state, request));
    if (state.record) sessionStorage.removeItem(state.record.key + ".preparing");
    delete state.transit;
    return changed;
  }

  // A child operation consumes only one slot. Keep all other edits separate
  // until history confirms that operation, even across multiple page loads.
  function withoutChild(view, guard) {
    if (!view || guard.button_answer) return view;
    return {...view, drafts:view.drafts.filter(d => d.slot !== "child" ||
      d.child !== guard.child || d.checkpoint !== guard.checkpoint)};
  }
  function stageChild(state, record) {
    const entry = record.dispatch;
    const operation = entry.request || entry.pending;
    const guard = operation?.view_guard;
    if (!guard || record.halted) return;
    const base = record.childBase ??= JSON.parse(record.last);
    const edited = entry.interviewEntry && entry.interviewEntry.edit !== entry.edit;
    const view = edited ? capture(state) : withoutChild(capture(state), guard);
    const interview = entry.interviewEntry && {id:operation.interview_id, task:operation.stage_task};
    if (canonical(view) === canonical(withoutChild(base,guard))) {
      sessionStorage.removeItem(record.key);
      return;
    }
    sessionStorage.setItem(record.key, JSON.stringify({revision:guard.revision, view, base,
      operation:operation.operation_id || operation.operationId, guard, interview}));
  }
  function recoverChild(state, record, copy, receipt) {
    const guard = copy.guard;
    const entry = state.childReplies.get(guard.child);
    const operation = entry?.request || entry?.pending;
    if (guard.button_answer) return receipt.revision === guard.revision && canonical(copy.base) === canonical(receipt.view);
    if (copy.interview) {
      // An interview never restores an executable request. Match the consumed answer
      // to its exact source before moving a later edit into the discussion slot.
      const session = state.guideInputs?.interviews?.[copy.interview.task];
      const question = session?.asked?.find(q => q.id === guard.checkpoint);
      const slot = d => d.slot === "child" && d.child === guard.child;
      const bound = d => slot(d) && d.checkpoint === guard.checkpoint;
      const original = copy.base?.drafts.find(bound);
      if (!original || guard.thread_id !== record.address.thread_id || session?.id !== copy.interview.id ||
          !question || session.offer.task_id !== copy.interview.task) return false;
      const newer = copy.view.drafts.find(bound);
      if (question.status === "answered" && newer) {
        if (question.answer !== original.text ||
            question.answer_operation_id && question.answer_operation_id !== copy.operation) return false;
        newer.checkpoint = interviewEditPoint(copy.view.drafts, guard.child, copy.operation);
      }
    } else if (!operation || (operation.operation_id || operation.operationId) !== copy.operation ||
        canonical(guard) !== canonical(operation.view_guard)) return false;
    record.childBase = copy.base;
    const consumed = withoutChild(copy.base,guard);
    const matches = expected => canonical(expected) === canonical(receipt.view);
    return receipt.revision === guard.revision && matches(copy.base) ||
      receipt.revision === guard.revision + 1 && consumed?.drafts.length < copy.base.drafts.length && matches(consumed);
  }

  const bind = (state, request, key) => bindSavedRequest(state, request, key, transitKey);
  return {hold, transit, transitKey, release, stageChild, recoverChild, bind};
}

// Attach a registration receipt only while the original checkpoint is still displayed.
// A later history poll may already have delivered the next question.
function applyChildReceipt(state, turn, task, receipt, prompt) {
  const id = projectChildId(turn);
  const owner = [...state.turns, state.detachedTurn, state.externalActivity, state.recall?.turn].find(t => projectChildId(t) === id);
  const current = owner?.activity;
  if (current?.task_id !== task.task_id || current?.gds?.checkpoint?.id !== task.gds.checkpoint.id ||
      current?.operation_id !== task.operation_id) return;
  if (owner !== state.externalActivity && (!receipt.gds?.checkpoint?.id ||
      receipt.gds.checkpoint.id === task.gds.checkpoint.id)) return;
  if (keepChatReceipt(state, current, receipt)) return;
  if (owner === state.externalActivity) {
    owner.activity = {...receipt, replies:[...(current.replies || []), {operation_id:receipt.operation_id, text:prompt}]};
  } else {
    owner.activity = {...current, ...receipt};
  }
}

function childGuard(state, turn, entry, checkpoint = boundDraftPoint(entry), button = false) {
  if (!state.record) return;
  const {address, revision} = state.record;
  return {thread_id:address.thread_id, revision, child:projectChildId(turn), checkpoint,
    ...(button ? {button_answer:true} : mentionFields(state,entry.versions))};
}

// A later tab may have saved the same slot after the original dispatch, even with identical text.
function reconcileChildDraft(state, entry, draft, revision) {
  const guard = (entry.request || entry.pending).view_guard;
  if (!guard || revision <= guard.revision) return;
  const originalEdit = entry.request ? entry.requestEdit : entry.pending.draftEdit;
  if (entry.edit !== originalEdit && entry.text !== draft.text) {
    childConflict(state);
    return;
  }
  entry.text = draft.text;
  entry.versions = draft.versions;
  entry.edit++;
}

function childConflict(state) {
  if (!state.record) return;
  state.record.halted = true;
  state.viewError = "子会话已更新。已保留本页输入，请先复制，再刷新核对。";
}

function finishChildDispatch(state, entry, revision) {
  const record = state.record;
  if (record?.dispatch !== entry) return;
  const operation = entry.request || entry.pending;
  const guard = operation?.view_guard;
  delete record.dispatch;
  if (!guard || guard.button_answer || record.revision !== guard.revision) return;
  const view = JSON.parse(record.last);
  const draft = view?.drafts.find(d => d.slot === "child" && d.child === guard.child &&
    d.checkpoint === guard.checkpoint && d.text === (operation.text ?? operation.prompt));
  if (revision === undefined) revision = guard.revision + Number(Boolean(draft));
  if (revision === guard.revision + 1 && draft) {
    view.drafts.splice(view.drafts.indexOf(draft),1);
    record.last = JSON.stringify(view);
    record.revision = revision;
  }
}


// AD-6/8/9, ADR-0031/35. Link only the exact selection captured before dispatch.
function deliveryQuestion(state, text, flow, tree, active, notice, recommendation) {
  if (state.mode === "research" || !(tree || flow?.refreshDelivery || globalThis.studioNavigation) ||
      !/^(?:下一步(?:是什么|怎么做)?|还缺什么|(?:如何|怎么)(?:交付|导出)(?:交付包)?|what(?:'s| is) next)[？?。!！]*$/i.test(text.trim())) return false;
  const local = () => state.mode === "design" ? state.guidance : recommendation?.reason;
  const explain = view => {
    if (!/(?:交付|导出)/.test(text)) return view?.reason;
    if (view?.owner?.current) return view.reason;
    const signed = view?.owner?.history?.filter(r => r.status === "confirmed" && r.project_id === view.project_id);
    return signed?.length ? "请在摘要的「查看签认与导出记录」中打开只读快照，再点「导出交付包」。已签认版本 · " +
      signed.map(r => "修订 " + r.revision + " · " + r.snapshot_id.slice(0,12)).join("、") :
      "请在摘要点击「交付预审」，核对材料并手动启动预审，由已登录的用户手动签认后再单独导出。";
  };
  const mode = state.mode, thread = state.threadId;
  // A concurrent Studio read returns no promise result to the second caller.
  // Its changedDelivery notification is authoritative, including when the read fails.
  const answer = view => {
    if (!active(state) || state.deliveryAnswer !== answer || state.mode !== mode || state.threadId !== thread) return;
    notice.textContent = (view && explain(view)) || (view && local()) || "请刷新选材，核对当前项目。";
  };
  state.deliveryAnswer = answer;
  notice.textContent = tree?.reason || local() || "正在核对当前项目。";
  const before = flow?.delivery;
  flow?.refreshDelivery?.().then(view => {
    if (view && flow.delivery === before) answer(view);
  });
  return true;
}

function deliveryBranch(state, text, tree, notice) {
  const command = text.trim();
  const kind = command === "核对视觉与交互" ? "ux" : command === "创建叙事" ? "narrative" : null;
  if (!kind || !tree.pins?.brief || !tree.gaps?.some(g => g.location === kind) ||
      tree.gaps.some(g => ["brief", "gdd"].includes(g.location))) {
    notice.textContent = "请先在摘要核对本会话的交付缺项。当前输入已保留。";
    return;
  }
  state.designSelection = {draft:tree.root_id, delivery_brief:tree.pins.brief.id};
  return "design";
}

function mentionFields(state, versions) {
  if (!versions?.length) return {};
  const view = globalThis.document?.getElementById("project-flow")?.delivery;
  const bound = view && view.project_id === state.project?.id ? {delivery_generation:view.generation} : {};
  return {...bound,mentions:versions.map(version_id => ({version_id, sha256:state.versions?.get(version_id)?.sha256 || ""}))};
}

function showMentionIssue(document, creator, turn) {
  if (!turn.mention_error) return;
  const note = document.createElement("p");
  note.setAttribute("role", "status");
  note.textContent = "这条消息的引用无法核实。请重新选择材料后另发消息。";
  creator.append(note);
}

function sameMentions(guard, turn) {
  if (turn.mention_error) return false;
  const selected = guard?.mentions || [], actual = turn.mentions || [];
  return selected.length === actual.length &&
    selected.every((v,i) => actual[i].version_id === v.version_id && actual[i].sha256 === v.sha256);
}

function sameVersions(versions, guard) {
  const original = guard?.mentions || [];
  return (versions?.length || 0) === original.length && original.every((v,i) => versions[i] === v.version_id);
}

function clearSentDraft(state, request, input) {
  const mode = request.discussionSlot || request.kind || "chat";
  const current = mode === state.mode;
  if ((current ? input.value : state.drafts.get(mode)) !== request.text ||
      !sameVersions(state.pins.get(mode), request.view_guard)) return;
  state.pins.delete(mode);
  state.drafts.delete(mode);
  if (current) input.value = "";
}

function mentionLabel(item, version) {
  if (!item) return "失效引用 · " + version.slice(0,12) + " · 请移除后用 @ 重新选择";
  const types = {"gds-create-game-brief":"简报","gds-domain-research":"研究","gds-gdd":"设计稿",
    "gds-ux":"视觉与交互","gds-create-narrative":"叙事","gds-prd":"需求","gds-brainstorm-game":"发散",
    intake:"导入文字",recovered:"恢复原件"};
  const citation = item.native_name === "public-url";
  const origin = item.publication === "snapshot" ? "签认快照 · 只读" : citation ? "已核实引用" : item.thread_id ? "会话 " + item.thread_id.slice(0,8) :
    item.task_id ? "任务 " + item.task_id.slice(0,8) : "项目修订 " + item.base_revision;
  return [citation ? "公开来源" : types[item.workflow_id] || item.native_name, item.filename,
    version.slice(0,12), origin].join(" · ");
}

function bindArtifactMentions(document, api, current, active, render) {
  for (const child of [false,true]) {
    const prefix = child ? "project-chat-child-" : "project-chat-";
    const input = document.getElementById(prefix+"text");
    const menu = document.createElement("div");
    menu.id = prefix+"mentions";
    menu.className = "artifact-mentions";
    menu.setAttribute("role","listbox");
    menu.setAttribute("aria-label",child ? "子会话可引用版本" : "主会话可引用版本");
    input.setAttribute("aria-controls",menu.id);
    input.setAttribute("aria-autocomplete","list");
    menu.hidden = true;
    let selected, rows, context;
    function close() {
      menu.hidden = true;
      context = null;
      input.removeAttribute("aria-activedescendant");
    }
    function matches(c) {
      if (!c || context !== c || !active(c.state) || input.value !== c.value || c.record !== c.state.record ||
          input.selectionStart !== c.end || c.mode !== c.state.mode) return false;
      if (c.tree !== document.getElementById("project-flow")?.delivery?.generation) return false;
      if (!child) return !c.state.request;
      const turn = projectChatSkillTurn(c.state);
      return c.state.childrenOpen && c.state.rightOpen && projectChildId(turn) === c.id &&
        c.state.childReplies.get(c.id) === c.entry && draftPoint(c.state,turn) === c.point;
    }
    function choose(c, item) {
      if (!matches(c)) return close();
      const {state, entry, mode} = c;
      close();
      if (item) {
        state.versions.set(item.version_id,item);
        if (entry) entry.versions = [...(entry.versions || []),item.version_id];
        else state.pins.set(mode,[...(state.pins.get(mode) || []),item.version_id]);
      }
      input.setRangeText("",c.start,c.end,"end");
      input.dispatchEvent(new Event("input",{bubbles:true}));
      render(state);
      input.focus();
    }
    function highlight(index) {
      selected = index;
      for (const [i,button] of [...menu.children].entries()) button.setAttribute("aria-selected",String(i === index));
      const button = menu.children[index];
      if (button) {
        input.setAttribute("aria-activedescendant",button.id);
        button.scrollIntoView({block:"nearest"});
      }
    }
    async function search(event) {
      if (event.target !== input || event.isComposing || api.operation?.role !== "operator") return;
      const state = current(), value = input.value, end = input.selectionStart;
      const match = value.slice(0,end).match(/@([^@\s]*)$/u);
      if (!match || !state?.loaded || !state.record || !active(state) || state.request) {
        if (context) close();
        return;
      }
      const start = end - match[0].length, query = match[1].toLowerCase();
      const mode = state.mode, turn = child && projectChatSkillTurn(state);
      const id = child ? projectChildId(turn) : null;
      const entry = id && state.childReplies.get(id);
      if (child && (!entry || entry.inFlight || entry.request || entry.pending)) return;
      const point = child ? draftPoint(state,turn) : null;
      const tree = document.getElementById("project-flow")?.delivery?.generation;
      const c = context = {state,tree,record:state.record,mode,id,point,entry,start,end,value};
      const pins = {};
      if (!child && mode === "design") for (const key of ["brief","draft"]) {
        const v = document.getElementById("guide-"+key)?.value;
        if (v && (key !== "draft" || !guideCreatesGDD(value.slice(0,start)+value.slice(end)) ||
            state.designInputs?.draft?.version_id === v)) pins[key] = v;
      }
      const text = value.slice(0,start)+value.slice(end);
      input.before(menu);
      menu.hidden = false;
      menu.textContent = "正在核对可引用版本…";
      rows = [];
      try {
        const result = await api("/api/projects/artifacts/mentions", {name:state.project.name,project_id:state.project.id,
          thread_id:state.record.address.thread_id, slot:child ? "child" : mode, child:id, checkpoint:point, text, pins, ...(tree != null && {delivery_generation:tree})});
        if (!matches(c)) return;
        if (result.workspace_id !== state.workspace || result.project_id !== state.project.id) throw new Error();
        const used = (child ? entry.versions : state.pins.get(mode)) || [];
        rows = result.artifacts.filter(i => !used.includes(i.version_id) &&
          (mentionLabel(i,i.version_id)+" "+i.version_id).toLowerCase().includes(query));
        if (!rows.length) {
          menu.textContent = "当前用途没有匹配的可用版本。按 Esc 取消。";
          return;
        }
        menu.replaceChildren(...rows.map((item,index) => {
          const button = document.createElement("button");
          button.type = "button";
          button.id = menu.id + "-" + index;
          button.tabIndex = -1;
          button.setAttribute("role","option");
          button.dataset.version = item.version_id;
          button.textContent = mentionLabel(item,item.version_id);
          button.title = item.version_id;
          button.addEventListener("mousedown",e => e.preventDefault());
          button.addEventListener("click",() => choose(c,item));
          return button;
        }));
        highlight(0);
      } catch {
        if (matches(c)) menu.textContent = "无法核实候选，请刷新选材并核对会话和步骤后重新输入 @。";
      }
    }
    document.addEventListener("input",search);
    document.addEventListener("focusout",event => { if (context && event.target === input) close(); });
    input.addEventListener("keydown",event => {
      if (!context || event.isComposing || !["ArrowDown","ArrowUp","Enter","Escape"].includes(event.key)) return;
      if (!matches(context)) return close();
      event.preventDefault();
      event.stopImmediatePropagation();
      if (event.key === "Escape") return choose(context);
      if (!rows.length) return;
      if (event.key === "Enter") return choose(context,rows[selected]);
      highlight((selected+(event.key === "ArrowDown" ? 1 : -1)+rows.length)%rows.length);
    },true);
  }
}
