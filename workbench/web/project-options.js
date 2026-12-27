"use strict";

function newerOptionState(previous, incoming) {
  if (!previous || previous.project_id !== incoming?.project_id) return incoming ?? previous;
  const older = incoming.revision < previous.revision || (incoming.event_cursor ?? 0) < (previous.event_cursor ?? 0)
    || Object.entries(previous.choices).some(([scope, choice]) =>
    choice.generation > (incoming.choices[scope]?.generation ?? 0));
  return older ? previous : incoming;
}

// AD-6/8, ADR-0031/35. Authored UX and delivery evidence have different completion criteria.
// Prefer verified parents. Regeneration may start a new chain in the same working edition.
async function priorUxSources(items, project, revision, draft) {
  const revisions = new Map(items.filter(i=>i.native_name==="gdd.md" && i.edition_id &&
    i.edition_head===draft.version_id && Number.isInteger(i.base_revision) && i.base_revision<=revision &&
    i.origin_status!=="unverified" &&
    (!i.project_id || i.project_id===project)).map(i=>[i.version_id,i]));
  let child = revisions.get(draft.version_id);
  if (!child || child.base_revision!==revision || !draft.sha256 || child.sha256!==draft.sha256) return [];
  const head = child;
  const sources = [];
  async function add(source) {
    const revision = source.base_revision;
    if (source.publication==="current") {
      if (source.design_id) sources.push({id:source.design_id,revision});
      return;
    }
    const key = new TextEncoder().encode(project+"/generated/"+source.version_id);
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256",key));
    sources.push({id:Array.from(hash,b=>b.toString(16).padStart(2,"0")).join(""),revision});
  }
  while (child.publication==="manual" && child.parent) {
    revisions.delete(child.version_id);
    const parent = revisions.get(child.parent.version_id);
    if (!parent || parent.thread_id!==child.thread_id || (!child.thread_id && parent.base_revision!==revision) ||
        parent.edition_id!==child.edition_id || parent.sha256!==child.parent.sha256) break;
    await add(parent);
    child = parent;
  }
  if (child.publication==="current" && head.thread_id) {
    revisions.delete(child.version_id);
    const earlier = [...revisions.values()].filter(i=>i.thread_id===head.thread_id &&
      i.edition_id===head.edition_id && ["manual","current"].includes(i.publication));
    earlier.sort((a,b)=>(b.saved_utc||"").localeCompare(a.saved_utc||""));
    for (const origin of earlier) await add(origin);
  }
  return sources;
}

// Prefer this exact revision, then the nearest earlier complete pair.
function publishedUx(items, projectId, revision, draft, prior=[]) {
  const sources = new Map([[draft.source_id,revision]]);
  for (const {id,revision:base} of prior) if (!sources.has(id)) sources.set(id,base);
  const groups = new Map();
  for (const item of items) {
    if (item.project_id !== projectId || item.workflow_id !== "gds-ux" || !sources.has(item.source_id) ||
        item.base_revision !== sources.get(item.source_id) || item.publication !== "current" || item.origin_status === "unverified" ||
        !["candidate","adopted","signed"].includes(item.status) || !item.result_id || !item.task_id || !item.operation_id) continue;
    const key = JSON.stringify([item.source_id,item.result_id,item.task_id,item.operation_id]);
    if (!groups.has(key)) groups.set(key,[]);
    groups.get(key).push(item);
  }
  const pairs = new Map();
  for (const group of groups.values()) {
    if (group.length !== 2 || group[0].version_id === group[1].version_id ||
        !["DESIGN.md","EXPERIENCE.md"].every(name=>group.some(item=>item.native_name===name && item.version_id && item.sha256))) continue;
    const {source_id, result_id} = group[0];
    if (!pairs.has(source_id)) pairs.set(source_id,result_id);
  }
  for (const source of sources.keys()) {
    if (pairs.has(source)) return {source,version:draft.version_id,result:pairs.get(source),
      inherited:source!==draft.source_id};
  }
}

function bindUxProgress(flow, api, selectedProject, selectionToken) {
  if (!flow) return;
  let last;
  function read(project, revision, completed, draft, force) {
    const selection = selectionToken();
    const key = JSON.stringify([project,revision,completed,draft.version_id,draft.sha256]);
    if (last?.key===key && last.selection===selection && (!force||last.pending)) return last;
    const current = selectedProject();
    if (!current || current.id!==project) return;
    const same = last?.key===key && last.selection===selection;
    const record = last = {key,selection,project,revision,completed,items:same ? last.items : [],prior:same ? last.prior : []};
    const valid = ()=>last===record && selectionToken()===selection && selectedProject()?.id===project;
    record.pending = api("/api/projects/artifacts/list",{name:current.name,project_id:project}).then(async data=>{
      if (!valid() || data.project_id!==project || api.pairedWorkspace && data.workspace_id!==api.pairedWorkspace ||
          !Array.isArray(data.artifacts)) return;
      record.items = data.artifacts.filter(a=>a.workflow_id==="gds-ux");
      record.prior = await priorUxSources(data.artifacts,project,revision,draft);
      record.verified = true;
    }).catch(()=>{record.verified=false;}).finally(()=>{
      record.pending = null;
      if (valid()) flow.observe?.({});
    });
    return record;
  }
  flow.uxFor = (project,revision,draft,tasks=[])=>{
    const completed = tasks.filter(t=>t.project_id===project && t.base_revision===revision &&
      t.gds?.workflow_id==="gds-ux" && t.status==="completed").map(t=>t.operation_id).sort();
    const record = read(project,revision,completed,draft,false);
    return (record?.verified || record?.pending) && publishedUx(record.items,project,revision,draft,record.prior);
  };
  flow.checkUx = async (project,draft)=>{
    if (!last || last.project!==project || last.selection!==selectionToken()) return;
    const record = read(project,last.revision,last.completed,draft,true);
    if (!record) return;
    await record.pending;
    if (last!==record || record.selection!==selectionToken() || !record.verified) return;
    return publishedUx(record.items,project,record.revision,draft,record.prior) || null;
  };
}

// ADR-0035. A stale suggestion can only read the current pair. Repeating UX needs a separate action.
function uxStage(flow, state) {
  const progress = flow?.readProgress?.(state.project.id);
  const draft = state.guideInputs?.drafts?.find(d=>d.source_id===state.guideSource);
  if (!draft || progress?.version!==draft.version_id) return;
  const status = progress.steps.find(item=>item.id==="direction")?.status;
  return {draft, status, saved:progress.ux?.result,
    busy:progress.uxBusy || status==="active" || status==="answer"};
}

async function requestUx(flow, state, previous, valid, tell, submit) {
  const original = uxStage(flow,state);
  if (!original || !flow.checkUx || original.busy) return tell("请核对当前设计稿与已有视觉与交互任务。");
  if (state.checkingUx) return;
  state.checkingUx = true;
  const current = ()=>valid() && state.mode==="design" && !flow.delivery?.owner?.current &&
    uxStage(flow,state)?.draft.version_id===original.draft.version_id;
  try {
    const pair = await flow.checkUx(state.project.id,original.draft);
    if (!current()) return;
    if (pair===undefined) return tell("暂时无法核对已有成果，未启动新任务。请稍后再试。");
    if ((pair?.result||null)!==(previous||null)) return tell("本版成果已更新，未重复启动。");
    if (uxStage(flow,state).busy) return tell("请先继续已有任务。");
    const origin = pair?.inherited ? "这份工作稿修订前" : "本版";
    if (pair && !globalThis.confirm(origin+"已有视觉与交互成果。另做一版会保留原件并使用模型额度，继续吗？")) return;
    if (current()) submit();
  } finally {
    state.checkingUx = false;
  }
}

function bindProjectOptions(document, api, selectedProject, selectionToken, openWorkflow) {
  bindUxProgress(document.getElementById("project-flow"), api, selectedProject, selectionToken);
  const panel = document.getElementById("project-options");
  const skip = document.getElementById("research-skip");
  const start = document.getElementById("research-start");
  const note = document.getElementById("option-note");
  const narrative = document.getElementById("narrative-suggestion");
  const narrativeStart = document.getElementById("narrative-start");
  const accept = document.getElementById("narrative-accept");
  const decline = document.getElementById("narrative-decline");
  const history = document.getElementById("option-history");
  const list = document.getElementById("option-decisions");
  const older = document.getElementById("option-older");
  const topic = document.getElementById("research-topic");
  let viewedSelection;
  let pending;
  const narrativeReasons = {
    decision: "这段叙事会改变玩家可以做出的选择，可用叙事工作流细化取舍。",
    outcome: "这段叙事会改变玩法结果，可用叙事工作流梳理分支和后果。",
    feedback: "这段叙事会改变玩家接收到的玩法反馈，可用叙事工作流细化提示。",
    pillar: "这段叙事会改变玩家体验设计支柱的方式，可用叙事工作流核对取舍。",
  };
  const actions = { start: "开始研究", skip: "跳过研究", restart: "重启研究", accept: "采用叙事建议",
    decline: "拒绝叙事", reopen: "开启叙事" };
  let lastRendered;
  let lastSuggestionId;
  let historyHead;
  let historyBefore;
  let previousDecisions = [];
  let loadingEarlier;

  function showNote(message = "") {
    note.hidden = !message;
    note.textContent = message;
  }

  const draftPicker = document.getElementById("guide-draft");
  const visibleSuggestion = state => {
    if (!state?.draft_narratives?.length) return state?.narrative_suggestion;
    const draft = state.guide_inputs?.drafts?.find(d => d.version_id === draftPicker?.value);
    return draft ? state.draft_narratives.find(s => s.source.source_id === draft.source_id)
      : state.guide_inputs?.drafts?.length === 1 ? state.narrative_suggestion : null;
  };
  draftPicker?.addEventListener("change", () => update());

  function update() {
    const project = selectedProject();
    const state = project?.option_state;
    const choice = state?.choices.research.choice;
    if (viewedSelection !== selectionToken()) {
      viewedSelection = selectionToken();
      showNote();
      history.open = false;
      lastRendered = null;
      lastSuggestionId = undefined;
      historyHead = undefined;
      historyBefore = null;
      previousDecisions = [];
    }
    panel.hidden = !state;
    skip.hidden = !state || choice === "skipped";
    skip.disabled = pending?.projectId === project?.id;
    start.disabled = skip.disabled;
    start.textContent = choice === "skipped" ? "重启研究" : "选择研究主题";
    document.getElementById("project-flow")?.observe?.({});
    const choiceNarrative = state?.choices.narrative.choice;
    const suggestion = visibleSuggestion(state);
    narrative.hidden = !suggestion;
    narrativeStart.hidden = !state || Boolean(suggestion);
    narrativeStart.textContent = choiceNarrative === "declined" ? "重新开启叙事" :
      choiceNarrative === "enabled" ? "进入叙事流程" : "开启叙事";
    for (const button of [narrativeStart, accept, decline]) button.disabled = start.disabled;
    if (lastSuggestionId !== suggestion?.id) {
      lastSuggestionId = suggestion?.id;
      const reason = suggestion ? narrativeReasons[suggestion.effect] : "";
      document.getElementById("narrative-reason").textContent = suggestion
        ? `${reason} 事件「${suggestion.event}」，实际影响「${suggestion.consequence}」。` : "";
      document.getElementById("narrative-excerpt").textContent = suggestion?.source.excerpt || "";
      document.getElementById("narrative-original").replaceChildren(
        ...(suggestion ? suggestionSources(suggestion).map(source => sourceDetails(project, source)) : []));
    }
    const head = state?.history[0]?.operation_id;
    if (head !== historyHead) {
      historyHead = head;
      historyBefore = state?.history_next_before ?? null;
      previousDecisions = [];
    }
    older.hidden = historyBefore === null;
    older.disabled = loadingEarlier?.selection === selectionToken();
    const signature = JSON.stringify([project?.id, state?.history, state?.research_task, previousDecisions]);
    if (lastRendered === signature) return;
    lastRendered = signature;
    history.hidden = !state || (!state.history.length && !state.research_task);
    list.replaceChildren(...[...(state?.history || []), ...previousDecisions].map(decision => {
      const item = document.createElement("li");
      item.dataset.optionOperation = decision.operation_id;
      item.textContent = actions[decision.action] + " · v" + decision.revision + " · " + decision.saved_utc;
      if (decision.suggestion) item.append(...suggestionSources(decision.suggestion).map(source => sourceDetails(project, source)));
      return item;
    }));
    topic.hidden = !state?.research_task;
    topic.textContent = state?.research_task ? "上次研究主题：" + state.research_task.topic : "";
  }

  older.addEventListener("click", async () => {
    const project = selectedProject();
    if (!project || historyBefore === null || loadingEarlier?.selection === selectionToken()) return;
    const request = { selection: selectionToken(), head: historyHead, before: historyBefore };
    const current = () => request.selection === selectionToken() && request.head === historyHead
      && selectedProject()?.id === project.id;
    loadingEarlier = request;
    update();
    try {
      const page = await api("/api/projects/options/history", {
        name: project.name, project_id: project.id, before: request.before,
      });
      if (!current()) return;
      if (page.project_id !== project.id || !Array.isArray(page.history)
          || (page.next_before !== null && (!Number.isSafeInteger(page.next_before) || page.next_before >= request.before))) {
        throw new Error("历史记录与所选项目或页不匹配。");
      }
      previousDecisions.push(...page.history);
      historyBefore = page.next_before;
    } catch (error) {
      if (current()) showNote(error.message);
    } finally {
      if (loadingEarlier === request) loadingEarlier = null;
      update();
    }
  });

  function observe(state) {
    const project = selectedProject();
    if (state?.project_id !== project?.id || !state) return;
    if (newerOptionState(project.option_state, state) !== state) return;
    project.option_state = state;
    for (const [scope, choice] of Object.entries(state.choices)) project.options[scope] = choice.choice;
    update();
  }

  async function choose(option, action, suggestionId) {
    const project = selectedProject();
    if (!project || pending?.projectId === project.id) return;
    const request = { projectId: project.id, selection: selectionToken() };
    const current = () => selectedProject()?.id === request.projectId && selectionToken() === request.selection;
    const observed = project.option_state.choices[option];
    const key = ["local01.option", project.id, option, action, suggestionId || ""].join(".") + (api.cacheScope || "");
    const scope = { name: project.name, project_id: project.id };
    pending = request;
    update();
    showNote();
    try {
      const metadata = JSON.parse(sessionStorage.getItem(key)) || {
        operation_id: crypto.randomUUID(), generation: observed.generation,
      };
      sessionStorage.setItem(key, JSON.stringify(metadata));
      const receipt = await api("/api/projects/options", { ...scope, ...metadata, scope: option, action,
        ...(suggestionId ? { suggestion_id: suggestionId } : {}) });
      if (receipt.project_id !== project.id || receipt.operation_id !== metadata.operation_id
          || receipt.scope !== option || receipt.action !== action || receipt.previous_generation !== metadata.generation
          || (receipt.suggestion?.id ?? undefined) !== suggestionId) {
        throw new Error("项目选择回执不匹配。");
      }
      sessionStorage.removeItem(key);
      if (!current()) return;
      observe(await api("/api/projects/options", scope));
      if (!current()) return;
      showNote("已保存项目选择。");
      if ((action === "start" || action === "restart") && project.option_state.choices.research.choice === "enabled") {
        await openResearch();
      }
      if ((action === "accept" || action === "reopen") && project.option_state.choices.narrative.choice === "enabled") {
        await openNarrative(receipt.suggestion?.source.source_id);
      }
    } catch (error) {
      if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(key);
      if (current()) showNote(error.message);
    } finally {
      if (pending === request) pending = null;
      update();
    }
  }

  async function openResearch() {
    const project = selectedProject();
    if (!project) return;
    const token = selectionToken();
    const opened = await openWorkflow("gds-domain-research", project.option_state.research_task?.topic);
    if (!opened && token === selectionToken()) showNote("领域研究工作流暂不可用。");
  }

  async function openNarrative(sourceId) {
    const token = selectionToken();
    const opened = await openWorkflow("gds-create-narrative", "", sourceId);
    if (!opened && token === selectionToken()) showNote("叙事工作流暂不可用。");
  }

  function suggestionSources(suggestion) {
    const references = new Map();
    for (const source of [suggestion.source, suggestion.event_source, suggestion.consequence_source]) {
      if (!source) continue;
      const identity = JSON.stringify([source.source_id, source.revision, source.sha256, source.line, source.start, source.end]);
      references.set(identity, source);
    }
    return [...references.values()];
  }

  function sourceDetails(project, source) {
    const token = selectionToken();
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = `查看原文 · ${source.name} · v${source.revision} · 第 ${source.line} 行`;
    const original = document.createElement("pre");
    original.className = "source-text";
    details.append(summary, original);
    let loading = false;
    let loaded = false;
    details.addEventListener("toggle", async () => {
      if (!details.open || loading || loaded) return;
      loading = true;
      original.textContent = "正在读取原文…";
      const request = { name: project.name, project_id: project.id, source_id: source.source_id,
        source_revision: source.revision, source_sha256: source.sha256, line: source.line, start: source.start, end: source.end };
      try {
        const result = await api("/api/projects/options/source", request);
        if (selectionToken() !== token || selectedProject()?.id !== project.id) return;
        if (result.excerpt !== source.excerpt || Object.keys(request).some(field => field !== "name" && result[field] !== request[field])) {
          throw new Error("原文与建议出处不匹配。");
        }
        original.textContent = result.lines.map(line => `${line.line}: ${line.text}`).join("\n");
        loaded = true;
      } catch (error) {
        original.textContent = error.message;
      } finally {
        loading = false;
      }
    });
    return details;
  }

  skip.addEventListener("click", () => choose("research", "skip"));
  start.addEventListener("click", () => {
    const project = selectedProject();
    const choice = project?.option_state.choices.research.choice;
    if (choice === "skipped") choose("research", "restart");
    else if (choice === "undecided") choose("research", "start");
    else if (choice) openResearch();
  });

  for (const [button, action] of [[accept, "accept"], [decline, "decline"]]) {
    button.addEventListener("click", () => {
      const suggestion = visibleSuggestion(selectedProject()?.option_state);
      if (suggestion && suggestion.id === lastSuggestionId) choose("narrative", action, suggestion.id);
    });
  }
  narrativeStart.addEventListener("click", () => {
    const choice = selectedProject()?.option_state.choices.narrative.choice;
    if (choice === "enabled") openNarrative();
    else if (choice) choose("narrative", "reopen");
  });

  return { update, observe, openResearch };
}
