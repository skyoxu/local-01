"use strict";

const projectStatusLabels = {
  ready: "已就绪", recoverable: "可恢复", needs_initialization: "待初始化", unavailable: "无法读取",
};

// Render captured material separately from the live GDD selection (AD-6, ADR-0031).
function renderProjectMaterials(project) {
  const byId = name => document.getElementById(name);
  byId("source-name").textContent = project?.design_source || "暂无 GDD 来源";
  const preview = project?.design_preview;
  const previewPanel = byId("design-preview");
  if (previewPanel.dataset.project !== project?.id) previewPanel.open = false;
  previewPanel.dataset.project = project?.id || "";
  previewPanel.hidden = preview?.status !== "ready";
  byId("design-preview-text").textContent = preview?.text || "";
  const previewStatus = byId("design-preview-status");
  previewStatus.hidden = !preview || preview.status === "ready";
  previewStatus.textContent = preview?.status === "too_large"
    ? "本地文件大于 1 MiB，请直接查看原文件。"
    : "无法读取本地 GDD 文件，请检查文件和权限。";

  const rows = [];
  for (const message of project?.messages || []) {
    if (typeof message?.text !== "string") continue;
    const row = document.createElement("article");
    row.dataset.slot = "message";
    row.dataset.align = message.role === "user" ? "end" : "start";
    const content = document.createElement("p");
    content.dataset.slot = "message-content";
    content.textContent = message.text;
    row.append(content);
    rows.push(row);
  }
  for (const source of project?.sources || []) rows.push(renderSource(source, project.revision));
  byId("transcript").replaceChildren(...rows);
}

function renderSource(source, revision) {
  const row = document.createElement("article");
  row.className = "intake-source";
  row.dataset.slot = "card";
  row.dataset.sourceId = source.id;
  row.dataset.disposition = source.disposition;
  const title = document.createElement("h4");
  title.textContent = source.kind === "chat" ? "文字素材" : source.filename;
  const status = document.createElement("p");
  status.className = "secondary source-status";
  if (source.disposition === "competing") {
    status.textContent = `冲突输入 · 基础 v${source.base_revision} · 提交时当前 v${source.revision}`;
  } else {
    const label = source.revision === revision ? "当前修订" : "已保存为";
    status.textContent = `${label} v${source.revision}`;
  }
  const text = document.createElement("pre");
  text.className = "source-text";
  text.textContent = source.text;
  row.append(title, status, text);
  if (source.kind === "txt") row.append(renderSourcePositions(source));
  if (source.diff) {
    const comparison = document.createElement("details");
    comparison.open = true;
    const summary = document.createElement("summary");
    summary.textContent = `比较同一基础修订已保存的 v${source.compared_revision} 与此输入`;
    const diff = document.createElement("pre");
    diff.className = "source-diff";
    diff.textContent = source.diff.length
      ? source.diff.map(line => line.replace(/\r\n$/, " [CRLF]").replace(/\n$/, " [LF]").replace(/\r$/, " [CR]")).join("\n")
      : "两份输入的解码正文相同。";
    comparison.append(summary, diff);
    row.append(comparison);
  }
  return row;
}

function renderSourcePositions(source) {
  const offsets = source.offsets;
  const details = document.createElement("details");
  details.className = "source-positions";
  const summary = document.createElement("summary");
  summary.textContent = `原文位置 · ${source.encoding.toUpperCase()}`;
  const label = document.createElement("label");
  label.textContent = "原文行号 ";
  const line = document.createElement("input");
  line.type = "number";
  line.min = "1";
  line.max = String(offsets.line_starts.length);
  line.value = "1";
  label.append(line);
  const position = document.createElement("p");
  position.className = "source-range";
  position.setAttribute("aria-live", "polite");
  function showPosition() {
    const index = line.valueAsNumber - 1;
    const start = offsets.line_starts[index];
    const end = offsets.line_starts[index + 1] ?? offsets.end;
    position.textContent = start === undefined ? `请输入第 1 至 ${line.max} 行。`
      : `第 ${index + 1} 行的字符偏移为 ${start}–${end}（从 0 开始，末端不含）。`;
  }
  line.addEventListener("input", showPosition);
  showPosition();
  details.append(summary, label, position);
  return details;
}

function bindProjectCreation(document, create) {
  const get = id => document.getElementById(id);
  const dialog = get("new-project-dialog");
  const form = get("project-form");
  const name = get("project-name");
  const cancel = get("cancel-project");
  const submit = get("create-project");
  const error = get("project-form-error");
  const fields = [name, get("project-research-options"), cancel, submit];
  const report = problem => {
    error.textContent = problem.message;
    error.hidden = false;
  };

  get("new-project").addEventListener("click", () => {
    form.reset();
    error.hidden = true;
    dialog.showModal();
    name.focus();
  });
  cancel.addEventListener("click", () => dialog.close());
  dialog.addEventListener("cancel", event => {
    if (submit.disabled) event.preventDefault();
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const research = form.elements.namedItem("project-research").value;
    error.hidden = true;
    for (const field of fields) field.disabled = true;
    submit.textContent = "创建中…";
    let status;
    try {
      status = await create(name.value, research, report);
    } catch (problem) {
      report(problem);
    } finally {
      for (const field of fields) field.disabled = false;
      submit.textContent = "创建";
    }
    if (!status) {
      if (error.hidden) report(new Error("项目列表尚未就绪，请稍后再试。"));
      name.focus();
      return;
    }
    dialog.close();
    // AD-9. A research preference never selects the composer or starts a task.
  });
}

function bindProjectList(document, openProject, removeProject) {
  const list = document.getElementById("projects");
  const dialog = document.getElementById("remove-project-dialog");
  const note = document.getElementById("remove-project-note");
  const errorMessage = document.getElementById("remove-project-error");
  const cancel = document.getElementById("cancel-remove-project");
  const confirm = document.getElementById("confirm-remove-project");
  let removal;

  cancel.addEventListener("click", () => dialog.close());
  dialog.addEventListener("cancel", event => {
    if (confirm.disabled) event.preventDefault();
  });
  document.getElementById("remove-project-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (confirm.disabled) return;
    confirm.disabled = cancel.disabled = true;
    errorMessage.hidden = true;
    try {
      await removeProject(removal.request);
      removal.row.remove();
      dialog.close();
      document.getElementById("new-project").focus();
    } catch (error) {
      const stale = ["root_changed", "project_changed", "unknown_project"].includes(error.code);
      errorMessage.textContent = stale ? "项目列表已变化，请取消并刷新页面。"
        : "尚未确认移除。请检查本机连接后重试。";
      errorMessage.hidden = false;
    } finally {
      confirm.disabled = cancel.disabled = false;
    }
  });

  function render(projects, activeName, rootId) {
    const rows = projects.map(project => {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "project-row";
      button.dataset.project = project.name;
      button.setAttribute("aria-current", String(project.name === activeName));
      const name = document.createElement("span");
      const display = project.navigation?.title || project.name;
      name.textContent = display;
      const status = document.createElement("small");
      status.textContent = projectStatusLabels[project.status] || "";
      button.append(name, status);
      button.addEventListener("click", () => openProject(project));
      row.append(button);
      if (project.directory_id) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "quiet project-remove";
        remove.textContent = "删除";
        remove.setAttribute("aria-label", "删除项目 " + display);
        remove.addEventListener("click", () => {
          removal = { row, request: { name: project.name, root_id: rootId, directory_id: project.directory_id } };
          note.textContent = "将「" + display + "」从项目列表移除？目录和文件会保留。";
          errorMessage.hidden = true;
          dialog.showModal();
        });
        row.append(remove);
      }
      return row;
    });
    list.replaceChildren(...rows);
  }

  return { render };
}

// AD-6/8/10, ADR-0031. A projected stage is neither a dispatch nor a delivery authorization.
const projectSteps = [
  ["brief", "游戏简报", "gds-create-game-brief"],
  ["draft", "设计稿（GDD）", "gds-gdd"],
  ["mechanics", "提取并核对机制"],
  ["narrative", "叙事设计", "gds-create-narrative"],
  ["direction", "核对视觉与交互", "gds-ux"],
  ["review", "交付预审"], ["sign", "创作者签认（H1）"], ["export", "导出交付包"],
];

function savedProjectConfirmation(baseline) {
  return /^[a-f0-9]{32}$/.test(baseline?.confirmation_id) && /^[a-f0-9]{64}$/.test(baseline.review_id) &&
    Number.isSafeInteger(baseline.project_revision) && Number.isSafeInteger(baseline.source_revision) &&
    typeof baseline.creator === "string" && baseline.creator.trim() && Number.isFinite(Date.parse(baseline.confirmed_utc));
}
function canOpenPreflight(view) { return view?.eligible && view.preflight?.reason !== "local"; }
function deliveryProgress(view) {
  const blocked = place => view.gaps.some(g => g.location === place);
  const result = {};
  if (!view.root || blocked("gdd")) return result;
  const signed = view.owner?.current, check = view.preflight;
  if (signed?.status === "confirmed" && signed.decision === "H1" && signed.combination_id === view.combination_id &&
      signed.project_id === view.project_id && signed.root_id === view.root_id && signed.snapshot_id) {
    result.review = result.sign = result.direction = "done";
    if (view.owner.exports?.some(r => r.status === "generated" && r.root_id === view.root_id &&
        r.snapshot_id === signed.snapshot_id && r.confirmation_id === signed.confirmation_id && r.project_id === view.project_id &&
        r.workspace_id === view.workspace_id && r.members_sha256 === signed.members_sha256)) result.export = "done";
    else if (view.owner.can_export) result.export = "exportable";
  }
  result.draft = "done";
  if (view.pins.brief && !blocked("brief") && !blocked("source")) result.brief = "done";
  if (view.pins.mechanics && !blocked("mechanics")) result.mechanics = "done";
  if (view.pins.narrative && !blocked("narrative")) result.narrative = "done";
  if (!blocked("ux") && view.direction?.visual && view.direction?.interaction) result.direction = "done";
  // ADR-0035. Missing prerequisites are waiting. Only a reported preflight issue blocks that step.
  if (canOpenPreflight(view) && !result.sign) result.review = check?.status === "passed" && check.review_id ? "done" :
    check?.status === "running" ? "active" : check?.status === "conflict" ||
    (check?.status === "incomplete" && check.operation_id && check.reason !== "recheck") ? "blocked" : "ready";
  if (!result.sign && result.review === "done" && view.owner?.can_confirm && view.owner.seen) result.sign = "signable";
  return result;
}
function projectProgress(project, { revision, review, delivery, exported, checks, tasks = [], designSource, draftVersion, briefVersion }) {
  const tree = delivery?.root_id && delivery.project_id === project?.id && delivery;
  const result = tree ? deliveryProgress(tree) : {};
  const options = project?.option_state;
  if (project?.status !== "ready" || !options || options.project_id !== project.id || options.revision !== revision) return result;
  const guide = options.guide_inputs;
  const draft = guide?.drafts?.find(d => tree ? d.version_id === tree.root_id :
    d.source_id === designSource && d.version_id === draftVersion);
  if (tree) {
    if (!draft || !result.draft || tree.snapshot_id || result.sign || tree.source &&
        (tree.source.id !== draft.source_id || tree.source.sha256 !== draft.sha256 || tree.source.revision !== revision)) return result;
    designSource = draft.source_id;
    draftVersion = draft.version_id;
  }
  const current = view => draft && view?.project_id === project.id && view.project_revision === revision &&
    view.source?.id === designSource && view.source.revision === revision && view.source.sha256 === draft.sha256;
  const evidence = current(checks) && checks.source_status === "current" &&
    checks.save_evidence?.version_id === draftVersion ? checks.save_evidence : null;
  if (!tree) {
    const bundle = current(review) && Array.isArray(review.combination?.blockers) ? review.combination : null;
    if (draft?.brief_verified || (!designSource && guide?.briefs?.some(b => b.version_id === briefVersion))) result.brief = "done";
    if (draft) result.draft = (draft.stage_status ? draft.stage_status === "ready" : draft.ready) ? "done" : "active";
    if (draft?.direction_ready || bundle?.direction && !bundle.blockers.some(item => /^(visual|interaction)_/.test(item.code)))
      result.direction = "done";
    if (draft?.narrative_ready && options.choices.narrative.choice === "enabled") result.narrative = "done";
    if (evidence?.mechanics_ready && evidence.mechanics && evidence.jobs.some(job =>
      job.kind === "mechanics" && job.state === "completed" && job.result_id === evidence.mechanics.result_id))
      result.mechanics = "done";
    if (bundle?.mechanics && !bundle.blockers.some(item => /^mechanic/.test(item.code))) result.mechanics = "done";
    // AD-11. A legacy review ID and a complete local selection never count as a passed preflight.
    const baseline = review?.comparison?.baseline;
    if (bundle?.ready_for_review && !bundle.blockers.length && draft.sha256 &&
        review.comparison?.status === "unchanged" && savedProjectConfirmation(baseline) &&
        baseline.review_id === review.review_id && baseline.project_revision === revision &&
        baseline.source_revision === review.source.revision) {
      result.review = result.sign = "done";
      if (exported === baseline.confirmation_id) result.export = "done";
    }
  }
  const active = ["starting", "session_ready", "running", "stopping"];
  for (const task of tasks) {
    if (task.project_id !== project.id || task.base_revision !== revision || task.option_current === false) continue;
    const window = task.choice_window;
    if (window && (window.revision !== revision || options.choices[window.scope]?.generation !== window.generation)) continue;
    const gds = task.gds;
    const key = task.mechanics ? "mechanics" :
      projectSteps.find(([, , workflow]) => workflow && workflow === gds?.workflow_id)?.[0];
    if (!key || gds?.mode === "validate" || tree && result[key] === "done") continue;
    if (key === "brief" || key === "draft") {
      if (draft || designSource === null || key === "draft" &&
          (!briefVersion || gds.checkpoint?.gdd_brief?.version_id !== briefVersion)) continue;
    } else if (!draft || (task.mechanics?.source_id || gds?.checkpoint?.branch_input?.source_id || gds?.source_id) !== designSource)
      continue;
    if (active.includes(task.status)) result[key] = "active";
    else if (task.status === "awaiting_answer" && !result[key]) result[key] = "answer";
  }
  const job = evidence?.jobs.find(j => j.kind === "mechanics");
  if (!result.mechanics && job?.state === "completed" && evidence.mechanics_ready === false &&
      job.result_id && evidence.mechanics?.result_id === job.result_id) result.mechanics = "answer";
  if ((!tree || !result.mechanics) && job?.state === "running") result.mechanics = "active";
  if (!result.mechanics && ["unknown","failed","blocked","cancelled_unknown","unsent"].includes(job?.state)) result.mechanics = "blocked";
  return result;
}
function bindProjectProgress(document) {
  const list = document.getElementById("project-flow"), summary = document.getElementById("flow-summary");
  let selected, state = {}, signature, observed, timer, snapshot;
  const span = (className, textContent = "") => Object.assign(document.createElement("span"), {className, textContent});
  const labels = { available: "可开始", exportable: "可手动导出", signable: "可本人签认", ready: "可手动预审", done: "已完成", active: "进行中", answer: "待回复", waiting: "未开始", blocked: "受阻，待处理" };
  list.readProgress = id => id === selected?.id ? snapshot : undefined;
  list.observe = changes => {
    Object.assign(state, changes);
    if (!selected) return;
    const options = selected.option_state;
    const valid = options && options.project_id === selected.id && options.revision === state.revision;
    const delivery = state.delivery?.project_id === selected.id && state.delivery?.root_id && state.delivery;
    const narrative = delivery ? delivery.narrative?.choice === "enabled" : valid && options.choices?.narrative?.choice === "enabled";
    // Inspection changes the read-only projection, never the next generation request.
    const inspected = state.inspection?.projectId === selected.id && state.inspection;
    const historical = inspected && (!inspected.current || inspected.revision !== state.revision);
    const draft = valid && !historical && options.guide_inputs?.drafts?.find(d => inspected
      ? d.source_id === inspected.id : d.source_id === state.designSource && d.version_id === state.draftVersion);
    const projection = inspected ? {...state, designSource:draft?.source_id ?? null,
      draftVersion:draft?.version_id, briefVersion:undefined} : state;
    const progress = projectProgress(selected, projection);
    const needsMechanics = !!draft && draft.source_id===state.designSource &&
      needsFullMechanics(state.delivery,selected.id,draft);
    if (needsMechanics && ["answer","done"].includes(progress.mechanics)) delete progress.mechanics;
    const ux = !delivery && draft && list.uxFor?.(selected.id,state.revision,draft,state.tasks);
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
    const inputs = JSON.stringify([state.checks?.active_evidence,state.checks?.save_evidence?.version_id,state.checks?.save_evidence?.prototype?.state,selected.id,state.revision,narrative,options?.guide_inputs?.drafts,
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
        (draft.source_id !== state.designSource ? " · 仅浏览，生成来源见设计流程" : "") : "尚未选定 GDD";
    const baseline = state.review && state.review.project_id === selected.id && state.review.comparison?.baseline;
    const receipt = state.delivery?.owner?.history?.find(r => r.status === "confirmed" && r.project_id === selected.id);
    const h1 = receipt ? "项目最近签认 · v" + receipt.revision + " · " + receipt.confirmed_utc : savedProjectConfirmation(baseline) ? "项目最近签认 · v" + baseline.project_revision + " · " + baseline.confirmed_utc : "尚无 H1";
    const job = currentMechanicsJob(state, selected.id, draft);
    const stepLabel = id => id === "direction" && ux?.inherited && !uxBusy
      ? "已完成 · 成果来自同一工作稿的早期修订，交付时需另行核对" : id === "mechanics" && progress[id] === "answer" && job?.state === "completed"
      ? "已提取，待核对" : labels[progress[id] || "waiting"];
    snapshot = valid && !historical || delivery ? { source, version:draft?.version_id, ux, uxBusy,
      needsMechanics, mechanic:mechanicsProgress(job), reason:delivery?.reason, chooseDraft:!delivery && projection.designSource === null,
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
    const reason = delivery ? delivery.reason : projection.designSource === null ? "请在设计流程选择 GDD 版本" :
      !next ? "所选版本已有签认和导出记录" :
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
          progress.sign === "signable" ? "核对所见版本" : progress.review === "done" ? "请刷新并核对预审结果" : "请先通过交付预审，再进行创作者签认。", delivery?.owner?.can_export ? "核对并导出" : delivery?.owner?.current ? "请核对登录和签认快照" : receipt ? "选择已签认快照" : "请先完成创作者签认（H1），再导出交付包。"][i]);
      if (id !== "export" && progress[id] === "done") button.dataset.completed = "true";
      if (id === "sign" && ["signable","done"].includes(progress.sign) || id === "export" && receipt &&
          (!delivery?.owner?.current || delivery.owner.can_export)) {
        button.disabled = false;
        button.setAttribute("aria-haspopup","dialog");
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
