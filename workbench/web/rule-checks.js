"use strict";

// ADR-0032. Layer keys remain stable on the wire and in stored receipts.
const ruleStageNames = {G1:"文档结构与引用", G2:"数值与单位一致性", G3:"规则分支与场景", G4:"数值叠加与复算"};
const ruleCheckStatus = { pass: "通过", issue: "有问题", pending: "待判定", stale: "待复查", not_applicable: "不适用" };
const ruleFindingTitle = {
  missing_file: "找不到附件", missing_anchor: "找不到章节或锚点", missing_design_body: "缺少设计正文",
  missing_table: "找不到对应表原件", resolved_table: "表原件已定位", ambiguous_table: "有多份同名表待确认",
  outside_project: "引用超出项目范围", unsafe_reference: "无法安全读取引用", invalid_reference: "引用格式无效",
  absolute_reference: "请使用相对路径", private_reference: "引用指向项目私有数据", external_unverified: "未核验外部引用",
  undefined_reference: "引用未定义", duplicate_reference: "引用定义重复", unknown_document_status: "文稿状态待确认",
  unverified_anchor: "锚点待核验", attachment_too_large: "附件超过核验大小", attachment_limit: "附件超出核验数量",
  unreadable_file: "附件不可读", resolved_reference: "引用已定位", missing_rule_rows: "规则表缺少可核验条目",
  explicit_exclusion: "原稿说明不适用", unproven_exclusion: "缺少明确的不适用依据",
  conflicting_applicability: "不适用声明与原稿规则冲突", unresolved_dbt_entry: "数据条目缺少明确字段", ambiguous_dbt_scope: "作用域待裁定",
  missing_dbt_authority: "缺少权威定义", multiple_dbt_authorities: "权威定义重复",
  dbt_unit_ambiguous: "引用单位需裁定", dbt_value_conflict: "引用取值冲突", dbt_value_match: "引用取值一致",
  dbt_authority: "权威定义", unresolved_rt_entry: "分支定义待核对", duplicate_rt_branch: "分支编号重复",
  rt_branch_shadowed: "分支被先前条件遮挡", unresolved_rt_initial_state: "初始状态不完整",
  missing_rt_expectation: "缺少场景预期", unexpected_rt_branch: "实际命中与预期不同", rt_branch_match: "命中预期分支",
  rt_fallback_match: "命中预期兜底", rt_no_matching_branch: "场景没有可用分支",
  missing_rt_branches_or_scenarios: "缺少分支或场景", rt_fallback_not_verified: "兜底尚未验证",
  rt_branches_not_verified: "有分支尚未验证", rt_no_unmatched_state: "已证明数值域完全覆盖",
  rt_fallback_unreachable: "已证明数值域内无需触发兜底", rt_branch_outside_domain: "分支不在声明的数值域内",
  rt_initial_state_outside_domain: "初始状态超出声明的数值域", rt_multiple_domains: "同一流程声明了多个数值域", missing_or_ambiguous_led_declarations: "账本输入或步骤不完整",
  led_declaration_order: "账本声明顺序有误", led_step_order: "步骤顺序不符",
  unresolved_led_input_or_operation: "数值、单位或运算待核对", unresolved_native_supply: "供应原文尚不能复算",
  unresolved_led_entry: "账本条目尚不能复算", led_result_match: "结果与原稿一致", led_result_mismatch: "结果与原稿有差异",
};

function bindRuleChecks(document, api, selectedProject, openRequest, isCurrent) {
  const panel = document.getElementById("rule-checks");
  const form = document.getElementById("rule-check-form");
  const picker = document.getElementById("rule-check-source");
  const output = document.getElementById("rule-check-output");
  const note = document.getElementById("rule-check-note");
  const submit = form.querySelector("button");
  let options = new Map();
  let displayed, fingerprint, activeInputs, controller, chosen, thread;
  const awaiting = new Set();
  // ADR-0055. Finish existing reads before replacing the head. Never poll the retired source again.
  api.withDraftSave = async (projectId, owner, version, save) => {
    const draft = api.gddGuide?.()?.drafts?.[0];
    const loading = controller;
    if (!loading || displayed?.projectId !== projectId || thread !== owner ||
        !draft || draft.version_id !== version || picker.value !== draft.source_id) return save();
    if (loading.saving) throw new Error("正在保存，请先核对本稿。");
    loading.saving = true;
    try {
      await Promise.allSettled([...loading.reads]);
      if (loading !== controller || api.gddGuide?.()?.drafts?.[0]?.version_id !== version)
        throw new Error("工作稿已变化，请重新核对。");
      const saved = await save();
      loading.retired = true;
      return saved;
    } finally {
      loading.saving = false;
    }
  };
  // Earlier caches mixed automatic defaults with explicit choices. Only pin deliberate selections.
  const key = () => "local01.evidenceChoice." + displayed.projectId + (api.cacheScope || "") +
    (thread ? "." + thread : "");
  const choose = value => {
    chosen = picker.value = value;
    globalThis.sessionStorage?.setItem(key(), value);
  };
  panel.pillarReview = (job, list) => renderEvidenceReview(document, panel, job, list, api, openRequest, isCurrent, load);
  // Keep the same confirmation and admission boundary for the task panel and the inspector.
  panel.confirmMechanics = async (title, description, confirm) => {
    if (panel.assessmentBusy?.()) return false;
    if (panel.askMechanics) return panel.askMechanics(title, description, confirm);
    // The classic workspace has no React root.
    const dialog = document.createElement("dialog");
    dialog.className = "ls-prompt ls-refresh-prompt";
    const heading = document.createElement("h3"), text = document.createElement("p");
    heading.textContent = title+"？";
    text.textContent = description;
    const cancel = document.createElement("button"), accept = document.createElement("button");
    cancel.textContent = "取消";
    accept.textContent = confirm;
    cancel.onclick = () => dialog.close();
    accept.onclick = () => dialog.close("yes");
    dialog.append(heading,text,cancel,accept);
    document.body.append(dialog);
    return new Promise(resolve=>{
      dialog.onclose = () => {dialog.remove();resolve(dialog.returnValue==="yes");};
      dialog.showModal();
    });
  };
  const inFlight = new Set();
  panel.readMechanics = () => load({force:true});
  panel.runMechanics = async (request, source_id, perform, direct=false) => {
    if (!isCurrent(request) || source_id!==picker.value || inFlight.has(source_id) || panel.assessmentBusy?.())
      throw new Error("请核对当前会话，等待本次操作完成。");
    const finish = panel.beginRefresh?.("mechanics",{project_id:request.projectId,source_id});
    if (finish===false) throw new Error("当前操作尚未结束。");
    const scope = controller;
    inFlight.add(source_id);
    document.querySelector?.("dialog.ls-inspection[open]")?.close();
    try {
      const result = await perform();
      const view = isCurrent(request) && scope===controller && await load({force:true});
      finish?.(view ? {direct} : {error:"暂时无法核对提取进度，请查看原任务。"},view);
      return result;
    } catch (error) {
      finish?.({error:"机制提取未能确认，请查看本版任务。"});
      throw error;
    } finally {
      inFlight.delete(source_id);
    }
  };
  panel.repeatMechanics = async task => {
    const request = openRequest();
    const { source_id, version_id, event_id, attempt } = task.new_extraction;
    const job = panel.evidence?.save_evidence?.jobs?.find(j => j.kind === "mechanics" && j.event_id === event_id);
    if (!request || !isCurrent(request) || request.projectId !== task.project_id || !job ||
        job.task_id !== task.task_id || job.source_id !== source_id || job.version_id !== version_id ||
        job.attempt !== attempt || picker.value !== source_id || job.state !== "unknown") {
      throw new Error("请核对当前版本的机制任务。");
    }
    return panel.runMechanics(request,source_id,async()=>{
      const receipt = await api("/api/projects/execution/retry-evidence", { ...(api.gddThread&&{thread_id:thread}),
        name: request.name, project_id: request.projectId, source_id, version_id, event_id, attempt,
        task_id: task.task_id, operation_id: task.operation_id, generation: task.run.generation, confirm_new_extraction:true,
      });
      if (receipt.project_id !== request.projectId || receipt.event_id !== event_id ||
          typeof receipt.recovered !== "boolean") throw new Error("回执不匹配。");
      return receipt.recovered;
    });
  };
  panel.reconcileMechanics = async job => {
    const request = openRequest();
    if (!request || !isCurrent(request) || request.projectId !== panel.evidence?.project_id ||
        panel.evidence.source_status !== "current" || !panel.evidence.save_evidence?.jobs.includes(job) ||
        job.kind!=="mechanics" || job.state!=="unknown" || !job.task_id || !job.operation_id ||
        !Number.isInteger(job.generation) || !["outcome_unknown","write_outcome_review"].includes(job.diagnostic))
      throw new Error("请核对原任务和所选版本。");
    const {task_id,operation_id,generation}=job;
    const result = await panel.runMechanics(request,job.source_id,async()=>{
      const receipt=await api("/api/projects/execution/control",{
        name:request.name,project_id:request.projectId,task_id,operation_id,generation,action:"reconcile",
      });
      if (receipt.project_id!==request.projectId || receipt.task_id!==task_id ||
          receipt.operation_id!==operation_id || receipt.run?.generation!==generation)
        throw new Error("原任务回执不匹配。");
      return receipt.status;
    });
    return result==="completed";
  };
  panel.retryEvidence = async (job, verify) => {
    const request = openRequest();
    if (job.kind==="mechanics") {
      const scope = controller;
      const remaining = Math.max(0,(job.correction_limit??5)-(job.correction??0));
      const details = job.can_recheck
        ? job.can_correct && remaining ? "先核对已保存的结果，通过后直接复用。如仍有错误，AI 最多修正 "+remaining+" 次。修正和支柱评审会使用模型额度，原稿不变。"
          : "先核对已保存的结果，不重新提取。核验成功后将使用模型额度评审支柱。"
        : "按当前 GDD 重新提取机制。长稿可能分段发送，每段单独使用模型额度。若校验失败，AI 最多修正 5 次。提取、修正和支柱评审会使用模型额度，原稿不变。";
      if (!await panel.confirmMechanics(job.can_recheck?"核验已保存的机制提取结果":"重新提取机制",
          details,job.can_recheck?"确认核验":"确认提取")) return;
      if (verify) await verify();
      const latest = panel.evidence?.save_evidence?.jobs?.find(j=>j.event_id===job.event_id);
      if (controller!==scope || !latest || latest.task_id!==job.task_id || latest.attempt!==job.attempt ||
          latest.correction!==job.correction || latest.generation!==job.generation ||
          latest.state!==job.state || latest.result_id!==job.result_id || latest.can_refresh!==job.can_refresh || latest.can_recheck!==job.can_recheck || latest.can_correct!==job.can_correct)
        throw new Error("任务已变化，请核对最新结果。");
      await panel.runMechanics(request,job.source_id,()=>retry(request,latest));
      return true;
    }
    await retry(request,job);
    if (isCurrent(request)) await load({force:true});
  };
  async function retry(request,job) {
    if (!request || !isCurrent(request) || !panel.evidence?.save_evidence.jobs.includes(job) ||
        job.source_id !== picker.value || !(job.retry || job.can_recheck || job.can_refresh)) throw new Error("重新核对所选版本。");
    const { source_id, version_id, event_id, attempt } = job;
    if (job.can_refresh && job.kind==="mechanics" && job.state==="completed") {
      const receipt = await api("/api/projects/execution/retry-evidence", { ...(api.gddThread&&{thread_id:thread}),
        name:request.name,project_id:request.projectId,source_id,version_id,event_id,attempt,
        task_id:job.task_id,result_id:job.result_id,confirm_refresh:true,
      });
      if (receipt.project_id!==request.projectId || receipt.event_id!==event_id ||
          !receipt.task_id || receipt.task_id===job.task_id) throw new Error("新提取回执未确认，请核对本版任务。");
      return;
    }
    if (job.can_recheck) {
      const {task_id, operation_id, generation} = job;
      const checked = await api("/api/projects/execution/retry-evidence", { ...(api.gddThread&&{thread_id:thread}),
        name: request.name, project_id: request.projectId, source_id, version_id, event_id, attempt,
        task_id, operation_id, generation, confirm_recheck:true,
        ...(job.can_correct ? {confirm_correction:true} : {}),
      });
      const reused = checked.task?.task_id === task_id && checked.task.status === "completed";
      const prior = job.correction??0, limit = job.correction_limit??5;
      const exhausted = job.can_correct && prior===limit && checked.exhausted===true &&
        checked.event_id===event_id && checked.correction===limit && checked.task?.task_id===task_id &&
        checked.task.status==="invalid_result" && checked.task.run?.generation===generation;
      const correcting = job.can_correct && prior<limit && checked.correction === prior+1 && checked.prior_task === task_id &&
        checked.task?.task_id && checked.task.task_id !== task_id;
      if (checked.project_id !== request.projectId || !(reused || correcting || exhausted)) throw new Error("原结果核验未确认。");
      return;
    }
    const receipt = await api("/api/projects/execution/retry-evidence", { ...(api.gddThread&&{thread_id:thread}),
      name: request.name, project_id: request.projectId, source_id, version_id, event_id, attempt,
    });
    if (receipt.project_id !== request.projectId || receipt.event_id !== event_id) throw new Error("回执不匹配。");
  }
  // AD-8, ADR-0032. Only a missing receipt or changed rule evidence warrants a new record.
  // A returned passage requires editing the source, not repeating the same check.
  function action(view) {
    if (!view?.source || view.source_status !== "current" || !Array.isArray(view.history) ||
        view.save_evidence?.jobs?.some(job => job.kind === "layers" && ["pending","running"].includes(job.state)))
      return "refresh";
    if (!view.history.length) return "initial";
    return Object.values(view.layers).some(layer => layer.status === "stale" && !layer.returned_passage_ids?.length)
      ? "changed" : "refresh";
  }
  function summary(view, pendingSource, failure = "") {
    submit.textContent = {refresh:"刷新核验回执", initial:"首次核验 GDD", changed:"重新核验变更"}[action(view)];
    const focus = view?.prototype_focus;
    const refreshable = focus && action(view) === "refresh" && api.operation?.role !== "observer";
    panel.refreshPrototype = refreshable ? receipt => {
      if (receipt === panel.evidence?.prototype_focus?.receipt_id && !submit.disabled &&
          panel.evidence.prototype_focus.state !== "running") form.requestSubmit(submit);
    } : undefined;
    submit.title = refreshable || action(view) !== "refresh" ?
      "文档结构与引用通过后会使用模型额度更新原型三问和支柱评审" : "";
    const source = view?.source ?? pendingSource;
    const inspection = source && {projectId:displayed.projectId, id:source.id, revision:source.revision,
      current:options.get(source.id)?.current && view?.source_status !== "historical"};
    document.getElementById("project-flow")?.observe?.({ checks:view, inspection });
    panel.evidence = view;
    const newResult = view?.save_evidence?.jobs?.some(job => job.kind === "layers" && job.state === "completed") &&
      awaiting.delete(view.source.id);
    document.dispatchEvent?.(new CustomEvent("local01-evidence", { detail:{newResult} }));
    const counts = view?.source_status === "historical" ? "历史原稿" :
      view ? view.counts.passed + " / " + view.counts.applicable +
        (view.counts.unknown ? " · 待确定 " + view.counts.unknown : "") : failure || "读取中";
    document.getElementById("summary-check-counts").hidden = !source;
    document.getElementById("summary-check-counts").textContent =
      (source ? source.filename + " · 原稿 v" + source.revision : "未选原稿") + " · " + counts;
  }
  function status(message = "") {
    note.textContent = message;
    note.hidden = !message;
  }
  function payload(request) {
    const selected = options.get(picker.value);
    return { name: request.name, project_id: request.projectId, ...(api.gddThread&&{thread_id:thread}),
      source_id: selected?.id ?? null, source_revision: selected?.revision ?? null };
  }
  function matches(request, parameters, result) {
    return result.project_id === request.projectId &&
      (!request.workspaceId || request.workspaceId === result.workspace_id) &&
      (result.source?.id ?? null) === parameters.source_id &&
      (result.source?.revision ?? null) === parameters.source_revision;
  }

  async function load({ refresh = false, force = false } = {}) {
    const request = openRequest();
    if (!request || !isCurrent(request)) return;
    const parameters = payload(request);
    if(api.gddThread&&(!parameters.source_id||thread!==api.gddThread()))return;
    const revision = Math.max(request.projectRevision, selectedProject().revision);
    const key = JSON.stringify([request.projectId, revision, parameters.source_id, activeInputs]);
    const changed = key !== fingerprint;
    if (!force && !refresh && !changed) return;
    if (changed) {
      fingerprint = key;
      controller = { turn: 0, pending: false, view: undefined, reads: new Set() };
      output.replaceChildren();
      status("正在读取核验记录");
      summary(undefined, options.get(picker.value));
    }
    const loading = controller;
    if (!loading || loading.saving || loading.retired) return;
    if (!force && (loading.pending || (request.checkingGdd===picker.value && !changed))) return;
    const turn = ++loading.turn;
    loading.pending = true;
    const selected = () => isCurrent(request) && loading === controller &&
      picker.value === (parameters.source_id ?? "");
    const current = () => selected() && turn === loading.turn;
    try {
      const read = api("/api/projects/execution/gdd-checks", parameters);
      loading.reads.add(read);
      let result;
      try { result = await read; } finally { loading.reads.delete(read); }
      if (!current()) return;
      if (!matches(request, parameters, result) || result.project_revision < revision) {
        throw new Error("所选修订与核验记录不匹配。");
      }
      // Older GDDs return an empty object when there has never been a save event.
      if (result.save_evidence && !Object.keys(result.save_evidence).length) delete result.save_evidence;
      const {prototype_focus, save_evidence, active_evidence, ...checks} = result;
      const view = JSON.stringify(checks);
      if (loading.view === view) {
        if (JSON.stringify(active_evidence) !== JSON.stringify(panel.evidence?.active_evidence) ||
            JSON.stringify(prototype_focus) !== JSON.stringify(panel.evidence?.prototype_focus) ||
            JSON.stringify(save_evidence) !== JSON.stringify(panel.evidence?.save_evidence)) summary(result);
        return result;
      }
      loading.view = view;
      status();
      panel.renderLayers = renderRuleChecks(document, output, result, async ref => {
        const active = () => selected() && loading.view === view;
        if (!active()) return null;
        const reply = await api("/api/projects/execution/gdd-check-original", { ...parameters,
          document_id: ref.source_id, sha256: ref.sha256, line: ref.line, start: ref.start, end: ref.end, excerpt: ref.excerpt });
        if (!active()) return null;
        if (!matches(request, parameters, reply) || ref.source_id !== reply.citation.source_id ||
            ref.sha256 !== reply.citation.sha256 || ref.line !== reply.citation.line ||
            ref.start !== reply.citation.start || ref.end !== reply.citation.end || ref.excerpt !== reply.citation.excerpt) {
          throw new Error("原文与所选核验依据不匹配。");
        }
        return reply.context;
      });
      summary(result);
      return result;
    } catch (error) {
      if (current()) {
        loading.view = undefined;
        output.replaceChildren();
        status(error.message);
        summary(undefined, options.get(picker.value), "读取失败");
      }
    } finally {
      if (turn === loading.turn) loading.pending = false;
    }
  }

  function update() {
    const request = openRequest();
    const project = selectedProject();
    panel.hidden = !request || project?.status !== "ready";
    const nextThread = api.gddThread?.();
    if (request !== displayed || thread !== nextThread) {
      thread = nextThread;
      displayed = request;
      awaiting.clear();
      chosen = request && globalThis.sessionStorage?.getItem(key());
      activeInputs = undefined;
      fingerprint = undefined;
      controller = undefined;
      panel.open = false;
      output.replaceChildren();
      picker.replaceChildren();
      status();
      summary();
    }
    if (!request || panel.hidden) return;
    const inputs = request.mechanicsInputs || project.design_inputs || [];
    const all = api.gddThread ? currentGddSources(inputs).filter(item=>thread&&item.thread_id===thread&&
      (!api.gddGuide||item.id===api.gddGuide()?.drafts?.[0]?.source_id)) : inputs;
    if(api.gddThread){
      panel.hidden=!all.length;
      picker.hidden=true;
      const label=document.querySelector?.('label[for="rule-check-source"]');
      if(label)label.hidden=true;
      if(!all.length&&activeInputs){controller=undefined;activeInputs=fingerprint=undefined;options.clear();picker.replaceChildren();output.replaceChildren();summary();}
      if(!all.length)return;
    }
    const active = new Set(currentGddSources(all).map(item => item.id));
    const signature = JSON.stringify(all.map(item => [item.id, active.has(item.id), item.thread_id]));
    const own = thread && all.findLast(item => item.thread_id === thread && active.has(item.id));
    if (activeInputs !== signature) {
      const previous = picker.value;
      const browsingHistory = activeInputs !== undefined && options.get(chosen)?.current === false;
      const added = activeInputs === undefined ? [] : [...active].filter(id => !options.has(id));
      added.forEach(id => awaiting.add(id));
      activeInputs = signature;
      options = new Map([...all].reverse().map(item => [item.id, { ...item, current: active.has(item.id) }]));
      picker.replaceChildren(...Array.from(options.values(), (item,index) => {
        const option = document.createElement("option");
        option.value = item.id;
        option.textContent = (item.current ? "当前" : "历史") + " · " + item.filename + " · v" + item.revision + " · 稿件 " + (index+1);
        return option;
      }));
      if (!options.size) {
        const empty = document.createElement("option");
        empty.value = "";
        empty.textContent = "暂无 GDD";
        picker.append(empty);
      } else if (browsingHistory && options.has(chosen)) {
        picker.value = chosen;
      } else if (added.length) {
        chosen = undefined;
        globalThis.sessionStorage?.removeItem(key());
        picker.value = own?.id || added[added.length - 1];
      } else if (chosen && options.has(chosen) && (active.has(chosen) || activeInputs && previous === chosen)) {
        picker.value = chosen;
      } else if (own) {
        picker.value = own.id;
      } else if (active.has(previous)) {
        picker.value = previous;
      } else if (active.size) {
        picker.value = [...options.keys()].find(id => active.has(id));
      }
    }
    submit.disabled = request.checkingGdd===picker.value || !active.has(picker.value);
    load();
  }

  // AD-8. Reveal the requested current design without submitting the check form.
  panel.selectSource = id => {
    const request = openRequest();
    if (!request || request !== displayed || !isCurrent(request) || request.checkingGdd===picker.value || !options.get(id)?.current)
      return false;
    choose(id);
    update();
    return !panel.hidden && picker.value === id && options.get(id)?.current;
  };
  picker.addEventListener("change", () => { choose(picker.value); update(); });
  panel.addEventListener("toggle", () => {
    if (panel.open) load({ force: true });
  });
  async function refreshPrototype(parameters, receipt_id, selected) {
    const key = ["local01.prototype", api.cacheScope, parameters.project_id, receipt_id].join(".");
    const operation_id = sessionStorage.getItem(key) || crypto.randomUUID();
    sessionStorage.setItem(key, operation_id);
    let result;
    try {
      result = await api("/api/projects/execution/gdd-focus", {...parameters, receipt_id, operation_id});
      if (result.receipt_id !== receipt_id) throw new Error("原型三问与所选回执不匹配。");
      sessionStorage.removeItem(key);
    } catch (error) {
      if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(key);
      throw error;
    }
    if (selected() && await load({force:true}) && selected()) status("核验回执已刷新，未新增记录。三问与支柱评审进度见摘要顶部。");
    return result;
  }
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const request = openRequest();
    if (!request || !isCurrent(request) || submit.disabled) return;
    const displayedView = panel.evidence;
    const intent = action(displayedView);
    const parameters = payload(request);
    const base = Math.max(request.projectRevision, selectedProject().revision);
    const scope = controller;
    const selected = () => isCurrent(request) && scope === controller && picker.value === parameters.source_id;
    const key = "local01.ruleCheck." + request.projectId + "." + base + "." + parameters.source_id;
    // ADR-0045. Only the questions shortcut supplies a submitter. Track the accepted task, not a timer.
    if (inFlight.has(parameters.source_id)) return;
    const finish = panel.beginRefresh?.(event.submitter === submit ? "focus" : "check", parameters);
    if (finish===false) return;
    let outcome, observed;
    request.checkingGdd = parameters.source_id;
    update();
    try {
      status(event.submitter === submit ? "正在刷新原型三问…" : "正在重新核验 G1–G4…");
      const live = observed = await load({force:true});
      if (!live || !selected()) return;
      const pending = sessionStorage.getItem(key);
      const recovered = pending && live.history?.some(item => item.operation_id === pending);
      if (recovered) sessionStorage.removeItem(key);
      const next = action(live);
      if (intent === "refresh" || next !== intent || recovered || live.project_revision !== base ||
          live.history?.[0]?.result_id !== displayedView?.history?.[0]?.result_id) {
        if (next === "changed") status("核验依据已变更，请点击「重新核验变更」。");
        else if (next === "initial") status("当前原稿还没有核验回执，可进行首次核验。");
        else if (!live.history?.length) status("暂未生成回执，请稍后刷新。");
        else if (intent === "refresh" && !recovered && live.project_revision === base &&
            api.operation?.role !== "observer" && live.prototype_focus && live.layers.G1?.status === "pass" &&
            live.prototype_focus.receipt_id === live.history[0].result_id &&
            displayedView?.prototype_focus?.receipt_id === live.prototype_focus.receipt_id &&
            !live.save_evidence?.jobs?.some(j => j.kind === "pillars" && ["pending","running"].includes(j.state)) &&
            displayedView.prototype_focus.task_id === live.prototype_focus.task_id &&
            ![displayedView.prototype_focus.state, live.prototype_focus.state].includes("running")) {
          outcome = await refreshPrototype(parameters, live.prototype_focus.receipt_id, selected);
        } else {
          status("G1–G4 已重新核验，回执已刷新，未新增记录。");
          outcome = {readOnly:true};
        }
        return;
      }
      status("正在核验 GDD…");
      const operation = pending || crypto.randomUUID();
      sessionStorage.setItem(key, operation);
      const receipt = await api("/api/projects/execution/check-gdd", {
        ...parameters, base_revision: base, operation_id: operation,
      });
      if (!matches(request, parameters, receipt) || receipt.operation_id !== operation ||
          receipt.project_revision !== base) throw new Error("核验回执与所选 GDD 或操作不匹配。");
      sessionStorage.removeItem(key);
      outcome = {receipt_id:receipt.result_id, error:receipt.focus_error && "核验已保存，三问与支柱评审暂未开始。"};
      if (selected()) observed = await load({ force: true });
      if (receipt.focus_error && selected()) status("核验已保存，三问与支柱评审暂未开始。请稍后刷新核验回执。");
    } catch (error) {
      if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(key);
      if (selected()) status(error.message);
      outcome = {error:error.message};
    } finally {
      finish?.(outcome || {error:note.textContent || "暂时无法确认刷新结果。"}, selected() ? observed : undefined, displayedView);
      if (request.checkingGdd===parameters.source_id) request.checkingGdd = false;
      if (isCurrent(request)) update();
    }
  });
  api.syncGddThread = () => {
    update();
  };
  return { update, refresh: () => load({ refresh: true }) };
}

function renderRuleChecks(document, output, view, readOriginal) {
  const node = (tag, value) => handoffText(document, tag, value);
  const layers = ruleLayerRenderer(document, view, readOriginal);
  const expanded = new Set([...output.querySelectorAll(":scope > details[data-layer][open]")].map(item => item.dataset.layer));
  output.replaceChildren();
  output.append(node("p", (view.source?.filename || "暂无 GDD") +
    (view.source_status === "historical" ? " · 历史原稿" : "")));
  const counts = node("p", "通过 " + view.counts.passed + " / 适用 " + view.counts.applicable +
    (view.counts.unknown ? " · 待确定 " + view.counts.unknown : ""));
  counts.dataset.checkCounts = "";
  output.append(counts);
  layers(output, view.layers);
  for (const item of output.querySelectorAll(":scope > details[data-layer]")) {
    item.open = expanded.has(item.dataset.layer);
  }
  for (const [index,check] of (view.history || []).entries()) {
    const past = document.createElement("details");
    past.dataset.checkReceipt = check.result_id;
    past.append(node("summary", "核验回执 " + (index+1)),
      node("code", check.operation_id + " · 编辑 v" + check.project_revision));
    layers(past, check.layers);
    output.append(past);
  }
  if (view.source) {
    const meta = document.createElement("div");
    meta.className = "ls-identifier ls-check-meta";
    const labels = document.createElement("div");
    meta.append(labels);
    for (const [title,value] of [["版本","原稿 v" + view.source.revision + " · 编辑 v" + view.project_revision + " · " + view.source.id],
        ["哈希", "SHA-256 " + view.source.sha256]]) {
      const button = node("button",title), content = node("div",value);
      button.type = "button";
      content.hidden = true;
      button.ariaExpanded = "false";
      button.addEventListener("click",()=>{
        content.hidden = !content.hidden;
        button.ariaExpanded = String(!content.hidden);
      });
      labels.append(button);
      meta.append(content);
    }
    output.append(meta);
  }
  return layers;
}
