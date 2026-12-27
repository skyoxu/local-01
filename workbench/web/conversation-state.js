"use strict";

// AD-8, ADR-0031, ADR-0035. Persist choices, never a dispatch request or native identity.
function conversationViews(api, root, input, active, note) {
  const route = "/api/projects/chat/view";
  const pending = new Map();
  let selecting;
  const cacheScope = api.cacheScope || "";
  const pointer = state => "local01.thread." + JSON.stringify([state.workspace, root(), state.project.id]) + cacheScope;
  const keyFor = address => "local01.unsaved." + JSON.stringify(address) + cacheScope;
  const supported = () => Boolean(root?.()) && api.operation?.role === "operator";
  const conflict = "另一页面已保存更新。已保留本页未发输入，请先复制，再刷新核对。";
  const failed = "无法保存会话，请保留本页输入并刷新核对。";

  const canonical = value => JSON.stringify(value, (_, item) =>
    item && typeof item === "object" && !Array.isArray(item)
      ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);

  function selected(state, fallback) {
    if (!supported()) return fallback;
    const saved = api.recovery?.get(state.project.id);
    if (saved) return saved.thread_id === "" ? undefined : saved.thread_id;
    try {
      const raw = sessionStorage.getItem(pointer(state)) ?? globalThis.localStorage?.getItem(pointer(state));
      const id = raw && JSON.parse(raw);
      if (raw && (id === null || typeof id === "string")) return id || (id === null ? null : undefined);
    } catch { /* Browser storage may be disabled. */ }
    return fallback;
  }

  function capture(state) {
    const drafts = [];
    for (const slot of ["chat", "design", "research"]) {
      const text = (slot === state.mode ? input.value : state.drafts.get(slot)) || "";
      const versions = state.pins.get(slot) || [];
      if (text || versions.length) drafts.push({slot, child:null, checkpoint:null, text, versions});
    }
    for (const [child, entry] of state.childReplies) {
      if (!entry.text && !entry.versions?.length) continue;
      drafts.push({slot:"child", child, checkpoint:boundDraftPoint(entry),
        text:entry.text, versions:entry.versions || []});
    }
    drafts.push(...state.earlierDrafts);
    const selected = state.skillOperation || state.replyTaskId || null;
    return {mode:state.mode, discussion:Boolean(state.discussion), right_open:state.rightOpen !== false,
      panel:state.childrenOpen && !state.mechanismTab?.selected && selected ? "child" : "summary", selected, hidden:[...state.hiddenChildren],
      reference:state.referenceChoice?.operation_id || null, drafts,
      ...(state.designInputs && {design_inputs:state.designInputs})};
  }

  function apply(state, view, receipt, local) {
    const items = new Map(receipt.children.map(row => [row.id, row]));
    state.instances = items;
    state.versions = new Map(receipt.references.map(row => [row.version_id, row]));
    state.viewIssues = receipt.issues;
    if (!view) return;
    if (!local) {
      state.mode = view.mode;
      state.designInputs = view.design_inputs;
      state.discussion = view.discussion;
      state.rightOpen = view.right_open;
      state.hiddenChildren = new Set(view.hidden.filter(id => items.has(id)));
      state.childrenOpen = view.panel === "child" && items.has(view.selected);
      state.restoreChild = null;
      const selected = items.get(view.selected);
      for (const row of items.values()) {
        if (!row.external && !state.skills.some(t => t.operation_id === row.id)) state.skills.push(row);
      }
      if (selected?.external) {
        const kind = selected.workflow_id === "gds-domain-research" ? "research" : "design";
        state.replyTaskId = selected.id;
        state.externalActivity = {kind, activity:{...selected, project_id:state.project.id, workspace_id:state.workspace,
          gds:{workflow_id:selected.workflow_id}}};
      } else if (selected) {
        state.skillOperation = selected.id;
        state.childKind = selected.kind;
      }
      if (items.has(view.reference)) {
        state.referenceChoice = {operation_id:view.reference, title:items.get(view.reference)?.title || "原引用已失效"};
      } else state.referenceChoice = null;
    }
    if (!local) {
      state.earlierDrafts = [];
      state.drafts.clear();
      state.pins.clear();
      for (const [key, entry] of state.childReplies) {
        if (!entry.request && !entry.pending && !entry.attachment && !entry.discussionFile) state.childReplies.delete(key);
      }
    }
    for (const draft of view.drafts) {
      if (draft.slot === "child") {
        if (!items.has(draft.child)) {
          state.earlierDrafts.push(draft);
          state.childReplies.delete(draft.child);
          continue;
        }
        const entry = state.childReplies.get(draft.child);
        if (entry?.pending || entry?.request) {
          if (boundDraftPoint(entry) !== draft.checkpoint) state.earlierDrafts.push(draft);
          else reconcileChildDraft(state, entry, draft, receipt.revision);
          continue;
        }
        // A checkpoint ID alone does not establish that an answer is being requested.
        // Detached and standalone turns are rebound by resumeDraft after the full task read.
        const turn = state.turns?.find(t => t.operation_id === draft.child);
        const point = draftPoint(state, turn);
        if (draft.checkpoint !== point
            && (draft.checkpoint || view.drafts.some(d => d.child === draft.child && d.checkpoint))) {
          state.earlierDrafts.push(draft);
          continue;
        }
        const file = entry?.discussionFile || (entry?.attachment && entry);
        const files = !file ? {} : draft.checkpoint ? {discussionFile:file} : {attachment:file.attachment};
        state.childReplies.set(draft.child, {...files, text:draft.text, edit:entry?.edit || 0,
          checkpoint:draft.checkpoint, versions:draft.versions});
      } else {
        state.drafts.set(draft.slot, draft.text);
        state.pins.set(draft.slot, draft.versions);
      }
    }
    input.value = state.drafts.get(state.mode) || "";
  }

  function verify(state, address, receipt) {
    if (!receipt || receipt.workspace_id !== state.workspace || !Number.isSafeInteger(receipt.revision) ||
        Object.keys(address).some(key => address[key] !== receipt[key])) throw new Error("会话视图归属不匹配。");
  }

  const {hold, transit, transitKey, release, stageChild, recoverChild, bind} =
    conversationDispatch(api, root, pointer, keyFor, capture, canonical, supported, save);

  async function load(state) {
    if (!supported()) return;
    const address = {name:state.project.name, project_id:state.project.id, root_id:root(), thread_id:state.threadId ?? ""};
    if (state.threadId === null) address.thread_id = null;
    const key = keyFor(address);
    if (state.record?.key === key) return;
    if (pending.has(key)) await pending.get(key);
    while (selecting) await selecting;
    if (!active(state)) return;
    const remember = state.receiptThread !== address.thread_id && api.recovery?.changed(address);
    const read = api(route, remember ? {...address, remember:true} : address);
    if (remember) {
      // A retired tab can still change the service selection. Order the next read after its receipt.
      selecting = read.then(data => {
        verify(state, address, data);
        api.recovery.select(address);
      }).catch(() => api.recovery.invalidate()).finally(() => { selecting = null; });
    }
    const receipt = await read;
    if (remember) await selecting;
    if (!active(state)) return;
    verify(state, address, receipt);
    delete state.receiptThread;
    state.retained = receipt.retained;
    let unsaved;
    try {
      unsaved = JSON.parse(sessionStorage.getItem(key));
      const preparing = JSON.parse(sessionStorage.getItem(key + ".preparing"));
      if (preparing && !state.request?.view_guard) {
        if (receipt.revision === preparing.revision + 1 && canonical(preparing.base) === canonical(receipt.view))
          preparing.revision = receipt.revision;
        unsaved = preparing;
        sessionStorage.setItem(key, JSON.stringify(unsaved));
      }
      if (preparing) sessionStorage.removeItem(key + ".preparing");
      sessionStorage.setItem(pointer(state), JSON.stringify(address.thread_id));
      globalThis.localStorage?.setItem(pointer(state), JSON.stringify(address.thread_id));
    } catch { /* The saved project record remains available. */ }
    const promoted = Boolean(state.record);
    const record = state.record = {key, address, revision:receipt.revision};
    const mode = state.mode;
    const choice = state.earlyChild && {skillOperation:state.skillOperation, childKind:state.childKind,
      replyTaskId:state.replyTaskId, externalActivity:state.externalActivity, detachedTurn:state.detachedTurn,
      childrenOpen:true, rightOpen:true, discussion:state.discussion};
    if (state.request?.view_guard) {
      state.transit = transit(state, state.request);
      if (state.transit) unsaved = {revision:state.request.view_guard.revision, view:state.transit.view};
    }
    if (unsaved && !unsaved.halted && canonical(unsaved.view) === canonical(receipt.view)) {
      try { sessionStorage.removeItem(key); } catch { /* Already persisted. */ }
      unsaved = null;
    }
    if (unsaved && (unsaved.halted || (unsaved.guard ? !recoverChild(state, record, unsaved, receipt)
        : unsaved.revision !== receipt.revision))) {
      state.viewError = conflict;
      record.halted = true;
    }
    apply(state, receipt.view, receipt, false);
    if (unsaved) {
      // A newly edited sibling need not appear in the previous saved view.
      // Only actual child turns from this thread may supplement the receipt.
      const children = [...receipt.children];
      for (const turn of state.turns || []) {
        if (turn.thread_id !== address.thread_id || !["design","research"].includes(turn.kind) ||
            turn.inherited || children.some(item => item.id === turn.operation_id) ||
            !unsaved.view.drafts.some(d => d.child === turn.operation_id) && unsaved.view.selected !== turn.operation_id) continue;
        children.push({id:turn.operation_id, operation_id:turn.operation_id, kind:turn.kind, title:turn.text || "",
          sequence:turn.sequence, status:turn.activity?.status, checkpoint:turn.activity?.gds?.checkpoint?.id});
      }
      state.skillOperation = state.replyTaskId = state.externalActivity = null;
      apply(state, unsaved.view, {...receipt,children}, false);
    }
    record.last = canonical(capture(state));
    // The tab copy can include an edit made after dispatch. Compare against the
    // actual saved view only after the original receipt has been reconciled.
    for (const entry of state.childReplies.values()) {
      if (!(entry.request || entry.pending)?.view_guard) continue;
      record.dispatch = entry;
      record.last = canonical(receipt.view);
    }
    if (state.earlyMode) state.mode = mode;
    for (const [slot, text] of state.earlyInput || []) {
      // No revision was visible when this text was entered. Never replace unseen work.
      if (!unsaved && state.loadingKey && state.drafts.has(slot) && state.drafts.get(slot) !== text) {
        state.viewError = conflict;
        record.halted = true;
      }
      state.drafts.set(slot, text);
    }
    if (choice) {
      Object.assign(state, choice);
      state.hiddenChildren.delete(choice.skillOperation || choice.replyTaskId);
    }
    if (state.request) {
      const slot = state.request.discussionSlot || state.request.kind || "chat";
      if (!state.transit && !state.drafts.has(slot)) state.drafts.set(slot, state.request.text);
    }
    input.value = state.drafts.get(state.mode) || "";
    if (promoted || unsaved || !receipt.view && (state.savedDraft || state.earlyMode || state.earlyInput || choice)) {
      record.last = canonical(receipt.view);
    }
    delete state.earlyMode;
    delete state.earlyInput;
    delete state.earlyChild;
  }

  // A tab can reload its local draft before the service knows about its newly pinned versions.
  function restorePins(state, record, snapshot, receipt) {
    if (!active(state) || state.record !== record || !receipt.references?.length) return;
    const current = capture(state).drafts;
    const rows = new Map(receipt.references.map(row => [row.version_id, row]));
    let restored = false;
    for (const draft of snapshot.drafts) {
      if (!draft.versions.length || !receipt.view?.drafts.some(d => canonical(d) === canonical(draft))) continue;
      if (!current.some(d => d.slot === draft.slot && d.child === draft.child && d.checkpoint === draft.checkpoint &&
          canonical(d.versions) === canonical(draft.versions))) continue;
      for (const id of draft.versions) {
        const row = rows.get(id);
        if (state.versions.has(id) || !/^[a-f0-9]{64}$/.test(row?.sha256)) continue;
        state.versions.set(id, row);
        restored = true;
      }
    }
    if (restored) state.refreshDraftStatus?.();
  }

  function save(state, outgoing) {
    const record = state?.record;
    if (!record || !state.loaded || api.closed || record.address.thread_id !== (state.threadId === undefined ? "" : state.threadId)) return;
    // A newer read does not authorize rebasing a private conflict copy.
    if (record.halted && !state.request && !record.dispatch) {
      try { sessionStorage.setItem(record.key, JSON.stringify({halted:true, view:capture(state)})); }
      catch { if (active(state)) note(failed); }
      return;
    }
    if (state.request && state.transit) {
      state.transit.view = capture(state);
      try {
        const key = state.request.view_guard ? transitKey(state, state.request) : record.key + ".preparing";
        sessionStorage.setItem(key, JSON.stringify(state.transit));
      } catch { note(failed); }
      return;
    }
    if (record.dispatch) {
      try { stageChild(state, record); } catch { note(failed); }
      return;
    }
    if (state.request?.view_guard) return;
    if (record.childBase && !record.halted) {
      delete record.childBase;
      sessionStorage.removeItem(record.key);
    }
    const view = outgoing || capture(state);
    const raw = canonical(view);
    if (raw === record.last || raw === record.queued) return;
    record.last = raw;
    record.queued = raw;
    const {key, address} = record;
    try { sessionStorage.setItem(key, JSON.stringify({revision:record.revision, view})); }
    catch { if (active(state)) note(failed); }
    if (record.saving || record.halted) return;
    // ADR-0035. Reconcile a lost view receipt before dispatch. Never retry a model operation.
    async function saveSnapshot(snapshot) {
      const body = {...address, revision:record.revision, view:snapshot};
      try { return await api(route, body, {keepalive:true}); }
      catch (error) {
        if (!["connection_interrupted","gateway_unavailable"].includes(error.code) || api.closed || !active(state)) throw error;
        const saved = await api(route, address);
        verify(state, address, saved);
        if (saved.revision === body.revision + 1 && canonical(saved.view) === canonical(snapshot)) return saved;
        if (saved.revision !== body.revision) throw Object.assign(new Error(conflict), {code:"operation_conflict"});
        if (api.closed || !active(state) || state.record !== record) throw error;
        return api(route, body, {keepalive:true});
      }
    }
    async function flush() {
      while (record.queued && !api.closed) {
        const snapshot = JSON.parse(record.queued);
        record.queued = null;
        let receipt;
        try {
          receipt = await saveSnapshot(snapshot);
        } catch (error) {
          // ADR-0035. A definite pre-write refusal leaves the revision unchanged.
          // Only a newer edit may continue. Ambiguous results still halt the queue.
          if (!["restricted_request","artifact_unavailable"].includes(error.code)) throw error;
          record.restricted = true;
          state.viewError = error.code === "artifact_unavailable" ? "引用失效，请移除后输入 @ 换选，草稿已保留。" :
            "草稿含受限内容，尚未保存。请修改后再发送。";
          if (active(state)) {
            state.refreshDraftStatus?.();
            note(state.viewError);
          }
          continue;
        }
        verify(state, address, receipt);
        record.revision = receipt.revision;
        restorePins(state, record, snapshot, receipt);
        if (!record.queued && receipt.issues) state.viewIssues = receipt.issues;
        if (record.restricted && !record.queued) {
          record.restricted = false;
          state.viewError = "";
          if (active(state)) {
            state.refreshDraftStatus?.();
            note("");
          }
        }
        if (!record.queued) sessionStorage.removeItem(key);
        else sessionStorage.setItem(key, JSON.stringify({revision:record.revision, view:JSON.parse(record.queued)}));
      }
    }
    record.saving = flush().catch(error => {
      record.halted = true;
      if (error.code === "operation_conflict") {
        try { sessionStorage.setItem(key, JSON.stringify({halted:true, view:JSON.parse(record.last)})); }
        catch { if (active(state)) note(failed); }
      }
      state.viewError = error.code === "operation_conflict" ? conflict : failed;
      if (active(state)) {
        note(state.viewError);
        const button = globalThis.document?.getElementById("project-chat-discard-local");
        if (button) button.hidden = false;
      }
    }).finally(() => {
      pending.delete(key);
      record.saving = null;
    });
    pending.set(key, record.saving);
  }
  return {load, save, selected, hold, bind, release, cacheScope};
}

// Initial operator snapshot. Polling never changes the active project or thread.
function conversationRecovery(api, root, projects) {
  const records = new Map();
  const initialRoot = root();
  let latest;
  for (const row of projects) {
    const nav = row.navigation;
    if (!nav?.resume || row.error) continue;
    records.set(nav.project_id, {...nav.resume});
    if (!latest || BigInt(nav.resume.selected) > BigInt(latest.navigation.resume.selected)) latest = row;
  }
  let current = latest?.navigation.project_id;
  function get(id) {
    if (root() !== initialRoot) return;
    return records.get(id);
  }
  function changed(address) {
    return address.project_id !== current || get(current)?.thread_id !== address.thread_id;
  }
  function select({project_id,thread_id}) {
    records.set(project_id, {...get(project_id), thread_id});
    current = project_id;
  }
  function promote(id, slot, thread) {
    const saved = get(id);
    if (saved?.thread_id === slot) saved.thread_id = thread;
  }
  async function advance(request) {
    const saved = get(request.projectId);
    if (!saved || api.closed || saved.cursor != null && saved.cursor >= request.cursor) return;
    const receipt = await api("/api/projects/chat/view", {...executionScope(request), root_id:root(), cursor:request.cursor});
    checkedExecutionScope(request, receipt);
    if (!Number.isSafeInteger(receipt.cursor) || receipt.cursor < request.cursor) throw new Error("无法核对原事件游标。");
    saved.cursor = receipt.cursor;
  }
  return {last:() => latest, get, changed, select, promote, invalidate:() => { current = undefined; }, advance};
}
