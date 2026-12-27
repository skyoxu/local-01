"use strict";

// Verify paired H1 identities before displaying or recovering records (AD-5, ADR-0032).
const handoffReviewId = /^[a-f0-9]{64}$/;
const handoffConfirmationId = /^[a-f0-9]{32}$/;
const handoffOperationId = /^[A-Za-z0-9._-]{1,128}$/;
const handoffRoute = "/api/projects/handoff/";

function validHandoffIdentifier(value, pattern) {
  return typeof value === "string" && pattern.test(value);
}

function recoverableHandoffOperation(record) {
  return validHandoffIdentifier(record.preparation_id, handoffReviewId) &&
    validHandoffIdentifier(record.review_id, handoffReviewId) &&
    validHandoffIdentifier(record.source_id, handoffOperationId) &&
    Number.isSafeInteger(record.source_revision) && record.source_revision >= 0 &&
    Number.isSafeInteger(record.project_revision) && record.project_revision >= 0 &&
    (record.released === undefined || typeof record.released === "boolean");
}

function registerHandoffOperation(key, record) {
  const encoded = JSON.stringify(record);
  localStorage.setItem(key, encoded);
  if (localStorage.getItem(key) !== encoded) throw new Error("The operation ID could not be verified in durable storage.");
}

function handoffPreparation(view) {
  return {
    review_id: view.review_id, project_revision: view.project_revision,
    source_id: view.source.id, source_revision: view.source.revision,
    baseline_confirmation_id: view.comparison.baseline?.confirmation_id ?? null,
    selection: { ...view.combination.selection, mechanic_ids: [...view.combination.selection.mechanic_ids].sort() },
  };
}

function sameHandoffPreparation(left, right) {
  const fields = ["review_id", "project_revision", "source_id", "source_revision", "baseline_confirmation_id"];
  const a = left?.selection;
  const b = right.selection;
  return left && fields.every(field => left[field] === right[field]) &&
    a && ["mechanics_result_id", "pillar_result_id", "ux_result_id"].every(field => a[field] === b[field]) &&
    Array.isArray(a.mechanic_ids) && a.mechanic_ids.length === b.mechanic_ids.length &&
    a.mechanic_ids.every((id, index) => id === b.mechanic_ids[index]);
}

function matchHandoffProject(result, active) {
  return result?.workspace_id === active.workspaceId && result.project_id === active.projectId;
}

function matchHandoffPreparation(result, active, expected) {
  const portfolio = result?.portfolio;
  return matchHandoffProject(result, active) && result.project_name === active.name &&
    result.status === "prepared" && validHandoffIdentifier(result.preparation_id, handoffReviewId) &&
    (!expected.preparation_id || result.preparation_id === expected.preparation_id) &&
    Number.isFinite(Date.parse(result.prepared_utc)) && matchHandoffProject(portfolio, active) &&
    portfolio.project_revision === expected.project_revision && portfolio.source?.id === expected.source_id &&
    portfolio.source.revision === expected.source_revision && portfolio.readiness?.ready_for_review === true &&
    sameHandoffPreparation({ ...result, selection: portfolio.selection }, expected);
}

function matchHandoffReceipt(receipt, active, expected) {
  // An operation alias can refer to a receipt whose operation and preparation are the originals.
  return matchHandoffProject(receipt, active) && receipt.project_name === active.name &&
    receipt.status === "confirmed" && receipt.review_id === expected.review_id &&
    receipt.snapshot_id === expected.review_id && receipt.project_revision === expected.project_revision &&
    receipt.source?.id === expected.source_id && receipt.source.revision === expected.source_revision &&
    validHandoffIdentifier(receipt.confirmation_id, handoffConfirmationId) && validHandoffIdentifier(receipt.preparation_id, handoffReviewId) &&
    validHandoffIdentifier(receipt.operation_id, handoffOperationId) && typeof receipt.creator === "string" &&
    Boolean(receipt.creator.trim()) && Number.isFinite(Date.parse(receipt.confirmed_utc));
}

const handoffDocumentFields = ["name", "kind", "sha256", "encoding", "size_bytes"];

function handoffObservedPortfolio(view) {
  const { combination } = view;
  const mechanics = combination.mechanics;
  const byId = (left, right) => left < right ? -1 : Number(left > right);
  return {
    project_revision: view.project_revision, source: view.source, rule_evidence: view.rule_evidence,
    selection: handoffPreparation(view).selection, pillars: combination.pillars, direction: combination.direction,
    mechanics: mechanics ? { ...mechanics, mechanisms: [...mechanics.mechanisms].sort((left, right) => byId(left.id, right.id)) } : null,
    readiness: { ready_for_review: combination.ready_for_review, blockers: [...combination.blockers].sort((left, right) =>
      byId(left.mechanic_id ?? "", right.mechanic_id ?? "")) },
    decisions: view.decisions,
    documents: Object.fromEntries(view.documents.map(doc => [doc.name, Object.fromEntries(
      ["document_id", ...handoffDocumentFields].map(field => [field, doc[field]]))])),
  };
}

function handoffComparable(value) {
  return JSON.stringify(value, (_key, entry) => {
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return entry;
    return Object.fromEntries(Object.keys(entry).sort().map(key => [key, entry[key]]));
  });
}

function compareHandoffPreparation(before, after, materialOnly) {
  const oldDocs = before.documents ?? {};
  const newDocs = after.documents;
  const changes = { documents: [], locator_rebinds: [], sections: {} };
  for (const name of new Set([...Object.keys(oldDocs), ...Object.keys(newDocs)])) {
    const earlier = Object.hasOwn(oldDocs, name) ? oldDocs[name] : null;
    const later = Object.hasOwn(newDocs, name) ? newDocs[name] : null;
    if (!earlier || !later || handoffDocumentFields.some(field => earlier[field] !== later[field])) {
      changes.documents.push({ name, before: earlier, after: later });
    } else if (earlier.document_id !== later.document_id) {
      changes.locator_rebinds.push({ name, before_document_id: earlier.document_id, after_document_id: later.document_id });
    }
  }
  const fields = materialOnly ? ["project_revision", "source"] :
    ["project_revision", "source", "rule_evidence", "selection", "mechanics", "pillars", "direction", "readiness", "decisions"];
  for (const field of fields) {
    const missing = field === "decisions" ? [] : null;
    const earlier = before[field] ?? missing;
    const later = after[field] ?? missing;
    if (handoffComparable(earlier) !== handoffComparable(later)) changes.sections[field] = { before: earlier, after: later };
  }
  return changes;
}

async function readHandoffPreparationChanges(request, active, record, before) {
  const binding = { name: active.name, project_id: active.projectId, source_id: record.source_id,
    source_revision: record.source_revision };
  const minimumRevision = Math.max(record.project_revision, active.latestRevision);
  let unavailable = false;
  const capture = async selection => {
    const body = { ...binding, ...selection };
    const view = await request("review", body);
    if (!matchHandoffReview(view, body, active.workspaceId, minimumRevision)) {
      throw new Error("差异响应与原工作区、项目或原稿选择不匹配。");
    }
    return view;
  };
  try {
    let view;
    try {
      view = await capture(record.selection);
    } catch (error) {
      if (error.code !== "review_evidence_mismatch") throw error;
      unavailable = true;
      view = await capture(blankHandoffSelection());
    }
    return {
      comparison_status: unavailable ? "evidence_selection_required" : "current_selection",
      previous_confirmation_id: record.baseline_confirmation_id,
      current_confirmation: view.comparison.baseline,
      changes: compareHandoffPreparation(before, handoffObservedPortfolio(view), unavailable),
      ...(unavailable ? { evidence_choices: view.combination.choices } : {}),
    };
  } catch (error) {
    if (error.code !== "gds_source_mismatch") throw error;
    return { comparison_status: "source_selection_required" };
  }
}

// ADR-0035. Render verified stage and receipt status in the project flow and delivery shortcuts.
function bindProjectProgress(document) {
  const list = document.getElementById("project-flow"), summary = document.getElementById("flow-summary");
  let selected, state = {}, signature, observed, timer, snapshot;
  const span = (className, textContent = "") => Object.assign(document.createElement("span"), {className, textContent});
  const labels = { available: "可开始", exportable: "可手动导出", signable: "可本人签认", ready: "可手动预审", done: "已完成", active: "进行中", answer: "待回复", waiting: "未开始", blocked: "受阻，待处理" };
  list.readProgress = id => id === selected?.id ? snapshot : undefined;
  list.observe = changes => {
    // ADR-0055. A selection epoch covers a project, so reset the projection on thread changes as well.
    if("thread" in changes&&state.thread!==changes.thread){
      state={selection:state.selection,revision:state.revision,tasks:state.tasks};
      snapshot=signature=observed=undefined;
      if(timer)clearTimeout(timer);
      if(list.delivery?.thread_id!==changes.thread)delete list.delivery;
      else state.delivery=list.delivery;
    }
    Object.assign(state, changes);
    if (!selected) return;
    const options = selected.option_state;
    const valid = options && options.project_id === selected.id && options.revision === state.revision;
    const delivery = state.delivery?.project_id === selected.id && state.delivery?.root_id && state.delivery;
    const narrative = delivery ? delivery.narrative?.choice === "enabled" : valid && options.choices?.narrative?.choice === "enabled";
    // Inspection changes the read-only projection, never the next generation request.
    const inspected = state.inspection?.projectId === selected.id && state.inspection;
    const selectedDraft = valid && (state.guide??options.guide_inputs)?.drafts?.find(d => inspected
      ? d.source_id === inspected.id : d.source_id === state.designSource && d.version_id === state.draftVersion);
    const historical = inspected && (!inspected.current ||
      inspected.revision !== (selectedDraft?.source_revision ?? state.revision));
    const draft = !historical && selectedDraft;
    const projection = inspected ? {...state, designSource:draft?.source_id ?? null,
      draftVersion:draft?.version_id, briefVersion:undefined} : state;
    const progress = projectProgress(selected, projection);
    const needsMechanics = !!draft && draft.source_id===state.designSource &&
      needsFullMechanics(state.delivery,selected.id,draft);
    if (needsMechanics && ["answer","done"].includes(progress.mechanics)) delete progress.mechanics;
    const ux = draft && list.uxFor?.(selected.id,draft.source_revision ?? state.revision,draft,state.tasks);
    const uxBusy = ["active","answer"].includes(progress.direction);
    if (ux && !uxBusy) progress.direction = "done";
    if (!delivery && !inspected && valid && state.designSource === null && options.guide_inputs?.drafts?.length) progress.draft = "active";
    const steps = projectSteps.filter(([key]) => key !== "narrative" || narrative);
    const roots = !delivery && state.delivery?.project_id === selected.id ? state.delivery?.roots : undefined;
    // Direct extractions on legacy drafts have no save job. Only a full, current result
    // can produce the delivery tree's version-bound prototype analysis.
    const analyzed = roots?.find(r=>r.version_id===draft?.version_id)?.prototype;
    if (draft && analyzed?.source_id===draft.source_id && !needsMechanics && !progress.mechanics)
      progress.mechanics = ["ready","warning","waiting"].includes(analyzed.state) && analyzed.blockers===0 ? "done" : "answer";
    const review = (delivery || valid && roots) && list.reviewEntry?.(state.delivery, state.checks);
    const gate = delivery?.prototype || (roots?.length === 1 ? roots[0].prototype : null);
    const inputs = JSON.stringify([state.checks?.active_evidence,state.checks?.save_evidence?.version_id,state.checks?.save_evidence?.prototype?.state,selected.id,state.thread,state.revision,narrative,(state.guide??options)?.drafts,
      state.checks?.save_evidence?.jobs?.map(j=>[j.kind,j.state,j.result_id]),state.tasks?.map(t=>[t.task_id,t.status])]);
    const check = state.checks?.save_evidence;
    const stale = delivery && !delivery.snapshot_id && check?.version_id === delivery.root_id &&
      check?.prototype && gate?.state !== check.prototype.state && !delivery.options?.mechanics?.length;
    if (observed !== inputs) {
      observed = inputs;
      if (timer) clearTimeout(timer);
      if (list.refreshDelivery && (roots || stale || needsMechanics)) {
        const project = selected.id, generation = state.delivery.generation;
        // A read already in flight may still show the previous pending stage.
        const refresh = async retry => {
          if (selected?.id!==project || list.delivery?.snapshot_id || list.delivery?.generation!==generation) return;
          const updated = await list.refreshDelivery?.();
          if (!updated && retry && observed===inputs && list.delivery) timer=setTimeout(()=>refresh(false),500);
        };
        timer = setTimeout(()=>refresh(true),350);
      }
    }
    const next = steps.find(([id]) => progress[id] !== "done");
    const source = delivery ? (delivery.root?.filename || "失效版本") + " · " + delivery.root_id.slice(0,12) : historical ? "历史核验 · " + inspected.id.slice(0,12) + " · 不计入当前进度" :
      draft ? draft.filename + " · " + draft.version_id.slice(0,12) +
        (draft.source_id !== state.designSource ? " · 仅浏览，生成来源见设计流程" : "") : "本会话暂无 GDD";
    const baseline = !state.guide && state.review && state.review.project_id === selected.id && state.review.comparison?.baseline;
    const receipt = state.delivery?.owner?.history?.find(r => r.status === "confirmed" && r.project_id === selected.id&&r.root_id===delivery?.root_id);
    // ADR-0032. A legacy project baseline is not proof for a different draft.
    const legacyScope = progress.sign === "done" && !delivery ? "本稿" : "项目";
    const h1 = receipt ? "本稿最近签认 · v" + receipt.revision + " · " + receipt.confirmed_utc : savedProjectConfirmation(baseline) ? legacyScope + "最近签认 · v" + baseline.project_revision + " · " + baseline.confirmed_utc : "尚无 H1";
    const job = currentMechanicsJob(state, selected.id, draft);
    const stepLabel = id => id === "direction" && ux?.inherited && !uxBusy
      ? "已完成 · 沿用同一工作稿的早期修订成果，交付预审时核对一致性" : id === "mechanics" && progress[id] === "answer" && job?.state === "completed"
      ? "已提取，待核对" : labels[progress[id] || "waiting"];
    snapshot = valid && !historical || delivery ? { source, version:draft?.version_id, ux, uxBusy,
      needsMechanics, mechanic:mechanicsProgress(job), reason:gate?.state==="waiting"&&!delivery?.options?.mechanics?.length?
        "请重新核验当前 GDD，再提取本版机制。":delivery?.reason, chooseDraft:!delivery && projection.designSource === null,
      steps:steps.map(([id,title]) => ({id,title,status:progress[id] || "waiting",label:stepLabel(id)})) } : undefined;
    if (!delivery && draft && draft.version_id === state.draftVersion && draft.source_id === state.designSource &&
        !progress.direction && designStep(snapshot, draft)?.id === "direction") {
      progress.direction = "available";
      Object.assign(snapshot.steps.find(step => step.id === "direction"), {status:"available",label:labels.available});
    }
    const key = JSON.stringify([steps, progress, needsMechanics, ux?.result, uxBusy, snapshot?.mechanic, source, h1, review, roots, state.delivery?.generation, delivery?.reason, delivery?.snapshot_id, state.designSource, selected.id]);
    if (key === signature) return;
    signature = key;
    const current = state.delivery;
    const step = progress.sign === "done" && delivery?.owner?.can_export ? ["export","导出交付包"] :
      progress.sign === "signable" ? ["sign","创作者签认（H1）"] :
      !needsMechanics && review && !review.disabled && !review.inspect && review.gate !== "blocked" && progress.review !== "done"
        ? ["review", progress.review === "active" ? "查看预审进度" : review.text] : null;
    list.deliveryAction = step ? {project:selected.id, id:step[0], label:step[1], generation:current.generation} : null;
    if (list.refreshGuide) Promise.resolve().then(()=>list.refreshGuide?.());
    list.replaceChildren(...steps.map(([id, title], index) => {
      const row = document.createElement("li"), status = progress[id] || "waiting";
      row.dataset.step = id;
      row.dataset.status = status;
      row.append(span("flow-icon"), span("flow-number", String(index+1) + "."), span("flow-title", title));
      const description = id==="mechanics" && status==="blocked" && ["unknown","cancelled_unknown"].includes(job?.state)
        ? "原任务待核对，点击查看子智能体" : stepLabel(id);
      row.title = title + " · " + description;
      row.setAttribute("aria-label", [index+1, title, description].join("，"));
      return row;
    }));
    const reason = delivery ? delivery.reason : projection.designSource === null ? "请在本会话核对 GDD 工作稿" :
      !next ? "本版已有签认和导出记录" :
      next[0] === "review" ? "交付预审尚未就绪，请先核对本版证据" :
      (progress[next[0]] === "active" ? "查看进度" : progress[next[0]] === "answer" ? "继续回复" : "待补") + " · " + next[1];
    const line = document.createElement("div");
    const version = delivery?.root_id || (historical ? inspected.id : draft?.version_id);
    const name = delivery ? delivery.root?.filename || "失效版本" : historical ? "历史核验 · 不计入当前进度" :
      draft ? draft.filename + (draft.source_id !== state.designSource ? " · 仅浏览，生成来源见设计流程" : "") : source;
    line.textContent = name + " · " + h1;
    if (version) {
      const meta = document.createElement("details");
      meta.className = "ls-identifier";
      meta.append(Object.assign(document.createElement("summary"), {textContent:"版本"}),
        Object.assign(document.createElement("code"), {textContent:version}));
      line.append(meta);
    }
    summary.replaceChildren(line, ...steps.slice(-3).map(([id,title],i) => {
      const button = document.createElement("button");
      button.disabled = true; button.type = "button";
      button.textContent = title;
      button.className = "delivery-action"; button.dataset.action = id;
      button.title = (progress[id] === "done" ? "已有记录" :
        [canOpenPreflight(delivery) ? (progress.review === "active" ? "核对中" : "查看预审与访谈") : "待核对交付组合",
          progress.sign === "signable" ? "核对所见版本" : progress.review === "done" ? "请刷新并核对预审结果" : "请先通过交付预审，再进行创作者签认。", delivery?.owner?.can_export ? "下载当前已签认的交付包" : delivery?.owner?.current ? "请核对登录和签认快照" : receipt ? "请在「查看签认与导出记录」中打开要下载的只读快照。" : "请先完成创作者签认（H1），再导出交付包。"][i]);
      if (id !== "export" && progress[id] === "done") button.dataset.completed = "true";
      if (id === "sign" && delivery && ["signable","done"].includes(progress.sign) || id === "export" && receipt &&
          delivery?.owner?.current && delivery.owner.can_export) {
        button.disabled = false;
        if (id === "sign") button.setAttribute("aria-haspopup","dialog");
        const generation = state.delivery.generation;
        button.addEventListener("click", () => button.isConnected && list.openOwner?.(id,generation));
      }
      if (id === "review" && review) {
        button.disabled = !!review.disabled;
        button.setAttribute("aria-haspopup","dialog");
        button.textContent = review.text;
        button.title = review.hint;
        if (review.gate) button.dataset.gate = review.gate;
        const generation = state.delivery.generation;
        if (!review.disabled) button.addEventListener("click", () => {
          if (!button.isConnected) return;
          if (review.inspect) document.dispatchEvent(new CustomEvent("local01-inspect-version", {cancelable:true,detail:review.inspect}));
          else list.preparePreflight?.(generation);
        });
      } else if (id === "review") {
        const pending = roots?.find(r=>r.pending_stage && r.pending_stage !== "historical")?.pending_stage;
        const title = steps.find(([id])=>id===pending)?.[1];
        button.title = title ? "请先完成「" + title + "」，再核对预审材料。" : button.title + " · " + reason;
      }
      button.setAttribute("aria-description", button.title);
      return button;
    }));
  };
  return (project, revision, selection) => {
    if (project?.id !== selected?.id || state.selection !== selection) { state = {selection}; snapshot = undefined; delete list.delivery; }
    selected = project;
    list.observe({ revision });
  };
}

function wireProjectFlow(flow,api,current,active,visit) {
  if (!flow) return;
  const sync = () => {
    for (const row of flow.querySelectorAll("li[data-step]")) {
      row.tabIndex = 0;
      row.setAttribute("role","button");
    }
  };
  const observer = new MutationObserver(sync);
  observer.observe(flow,{childList:true});
  api.onClose?.(()=>observer.disconnect());
  sync();
  const navigate = event => {
    const row = event.target.closest("li[data-step]");
    const state = current();
    if (!row || !state || !active(state) || api.operation?.role === "observer") return;
    if (event.type === "keydown" && !["Enter"," "].includes(event.key)) return;
    event.preventDefault();
    visit(state,row.dataset.step);
  };
  flow.addEventListener("click",navigate);
  flow.addEventListener("keydown",navigate);
}
