"use strict";

// ADR-0032. Layer keys remain stable on the wire and in stored receipts.
const ruleStageNames = {G1:"文档结构与引用", G2:"数值与单位一致性", G3:"规则分支与场景", G4:"数值叠加与复算"};
const ruleCheckStatus = { pass: "通过", issue: "有问题", pending: "待检查", stale: "待复查", not_applicable: "不适用" };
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
  let displayed, fingerprint, activeInputs, controller, chosen;
  const awaiting = new Set();
  const key = () => "local01.evidenceSource." + displayed.projectId + (api.cacheScope || "");
  const choose = value => {
    chosen = picker.value = value;
    globalThis.sessionStorage?.setItem(key(), value);
  };
  panel.pillarReview = (job, list) => renderEvidenceReview(document, panel, job, list, api, openRequest, isCurrent, load);
  panel.repeatMechanics = async task => {
    const request = openRequest();
    const { source_id, version_id, event_id, attempt } = task.new_extraction;
    const job = panel.evidence?.save_evidence?.jobs.find(j => j.kind === "mechanics" && j.event_id === event_id);
    if (!request || !isCurrent(request) || request.projectId !== task.project_id || !job ||
        job.task_id !== task.task_id || job.source_id !== source_id || job.version_id !== version_id ||
        job.attempt !== attempt || picker.value !== source_id || job.state !== "unknown") {
      throw new Error("请核对当前版本的机制任务。");
    }
    const receipt = await api("/api/projects/execution/retry-evidence", {
      name: request.name, project_id: request.projectId, source_id, version_id, event_id, attempt,
      task_id: task.task_id, operation_id: task.operation_id, generation: task.run.generation, confirm_new_extraction: true,
    });
    if (receipt.project_id !== request.projectId || receipt.event_id !== event_id ||
        typeof receipt.recovered !== "boolean") throw new Error("回执不匹配。");
    if (isCurrent(request)) await load({force:true});
    return receipt.recovered;
  };
  panel.retryEvidence = async job => {
    const request = openRequest();
    if (!request || !isCurrent(request) || !panel.evidence?.save_evidence.jobs.includes(job) ||
        job.source_id !== picker.value || !(job.retry || job.can_recheck)) throw new Error("重新核对所选版本。");
    const { source_id, version_id, event_id, attempt } = job;
    if (job.can_recheck) {
      const {task_id, operation_id, generation} = job;
      const checked = await api("/api/projects/execution/retry-evidence", {
        name: request.name, project_id: request.projectId, source_id, version_id, event_id, attempt,
        task_id, operation_id, generation, confirm_recheck:true,
      });
      if (checked.project_id !== request.projectId || checked.task?.task_id !== task_id ||
          checked.task.status !== "completed") throw new Error("原结果核验未确认。");
      if (isCurrent(request)) await load({ force:true });
      return;
    }
    const receipt = await api("/api/projects/execution/retry-evidence", {
      name: request.name, project_id: request.projectId, source_id, version_id, event_id, attempt,
    });
    if (receipt.project_id !== request.projectId || receipt.event_id !== event_id) throw new Error("回执不匹配。");
    if (isCurrent(request)) await load({ force:true });
  };
  function summary(view, pendingSource, failure = "") {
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
    return { name: request.name, project_id: request.projectId,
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
    const revision = Math.max(request.projectRevision, selectedProject().revision);
    const key = JSON.stringify([request.projectId, revision, parameters.source_id, activeInputs]);
    const changed = key !== fingerprint;
    if (!force && !refresh && !changed) return;
    if (changed) {
      fingerprint = key;
      controller = { turn: 0, pending: false, view: undefined };
      output.replaceChildren();
      status("正在读取核验记录");
      summary(undefined, options.get(picker.value));
    }
    const loading = controller;
    if (!force && (loading.pending || request.checkingGdd)) return;
    const turn = ++loading.turn;
    loading.pending = true;
    const selected = () => isCurrent(request) && loading === controller &&
      picker.value === (parameters.source_id ?? "");
    const current = () => selected() && turn === loading.turn;
    try {
      const result = await api("/api/projects/execution/gdd-checks", parameters);
      if (!current()) return;
      if (!matches(request, parameters, result) || result.project_revision < revision) {
        throw new Error("所选修订与核验记录不匹配。");
      }
      const view = JSON.stringify(result);
      if (loading.view === view) return;
      loading.view = view;
      status();
      summary(result);
      renderRuleChecks(document, output, result, async ref => {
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
    if (request !== displayed) {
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
    const all = request.mechanicsInputs || project.design_inputs || [];
    const active = new Set(currentGddSources(all).map(item => item.id));
    const signature = JSON.stringify(all.map(item => [item.id, active.has(item.id)]));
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
      } else if (added.length === 1) {
        choose(added[0]);
      } else if (chosen && options.has(chosen)) {
        picker.value = chosen;
      } else if (active.has(previous)) {
        picker.value = previous;
      } else if (active.size) {
        picker.value = [...options.keys()].find(id => active.has(id));
      }
    }
    submit.disabled = Boolean(request.checkingGdd) || (options.size > 0 && !active.has(picker.value));
    load();
  }

  // AD-8. Reveal the requested current design without submitting the check form.
  panel.selectSource = id => {
    const request = openRequest();
    if (!request || request !== displayed || !isCurrent(request) || request.checkingGdd || !options.get(id)?.current)
      return false;
    choose(id);
    update();
    return !panel.hidden && picker.value === id && options.get(id)?.current;
  };
  picker.addEventListener("change", () => { choose(picker.value); update(); });
  panel.addEventListener("toggle", () => {
    if (panel.open) load({ force: true });
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const request = openRequest();
    if (!request || !isCurrent(request) || submit.disabled) return;
    request.checkingGdd = true;
    update();
    const parameters = payload(request);
    const base = Math.max(request.projectRevision, selectedProject().revision);
    const key = "local01.ruleCheck." + request.projectId + "." + base + "." + parameters.source_id;
    const operation = sessionStorage.getItem(key) || crypto.randomUUID();
    try {
      sessionStorage.setItem(key, operation);
      const receipt = await api("/api/projects/execution/check-gdd", {
        ...parameters, base_revision: base, operation_id: operation,
      });
      if (!matches(request, parameters, receipt) || receipt.operation_id !== operation ||
          receipt.project_revision !== base) throw new Error("核验回执与所选 GDD 或操作不匹配。");
      sessionStorage.removeItem(key);
      if (isCurrent(request)) await load({ force: true });
    } catch (error) {
      if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(key);
      if (isCurrent(request)) status(error.message);
    } finally {
      request.checkingGdd = false;
      if (isCurrent(request)) update();
    }
  });
  return { update, refresh: () => load({ refresh: true }) };
}

function renderRuleChecks(document, output, view, readOriginal) {
  function node(tag, value) {
    const item = document.createElement(tag);
    item.textContent = value;
    return item;
  }

  function identifier(title, value) {
    const panel = document.createElement("details");
    panel.className = "ls-identifier";
    panel.append(node("summary", title), node("code", value));
    return panel;
  }

  function sourceContext(ref) {
    const context = document.createElement("details");
    context.dataset.checkOriginal = "";
    const body = document.createElement("div");
    context.append(node("summary", "查看原文 · " + ref.name + " · 第 " + ref.line + " 行"), body);
    let busy = false;
    let loaded = false;
    context.addEventListener("toggle", async () => {
      if (!context.open || busy || loaded) return;
      busy = true;
      body.textContent = "正在核对原文";
      try {
        const lines = await readOriginal(ref);
        if (lines === null) return;
        body.replaceChildren(...lines.map(line => {
          const row = node("pre", line.line + ": " + line.text);
          row.className = "source-text";
          row.dataset.originalLine = line.line;
          if (line.line === ref.line) row.setAttribute("aria-current", "location");
          return row;
        }));
        loaded = true;
      } catch (error) {
        body.textContent = error.message;
      } finally {
        busy = false;
      }
    });
    return context;
  }

  function table(report) {
    if (!report.table?.rows.length) return null;
    const panel = document.createElement("details");
    panel.append(node("summary", report.table.kind + " · 规则表原文"));
    const rows = document.createElement("ul");
    for (const row of report.table.rows) {
      const source = row.source;
      const item = node("li", source.name + " · 第 " + source.line + " 行");
      const quote = node("blockquote", source.excerpt);
      quote.className = "source-text";
      item.append(quote, sourceContext(source));
      rows.append(item);
    }
    panel.append(rows);
    return panel;
  }

  function layers(container, reports) {
    for (const [id, report] of Object.entries(reports)) {
      const detail = document.createElement("details");
      detail.dataset.layer = id;
      detail.dataset.status = report.status;
      const explanations = {
        G1: "检查设计正文、同项目附件及章节引用。",
        G2: "核对同一作用域和单位下的权威取值与引用。",
        G3: "按原稿顺序重放场景，核对实际命中和兜底。",
        G4: "使用已声明的数值和单位按原稿顺序复算。",
      };
      const reason = report.status === "not_applicable" ? report.reason :
        report.status === "stale" ? "依据已变更，需重新核验。" : explanations[id];
      detail.append(node("summary", (ruleStageNames[id] || id) + " · " + ruleCheckStatus[report.status]), node("p", reason));
      const applies = {applicable:"适用", excluded:"有依据地不适用", unknown:"适用性待核对"};
      const next = {pass:"保留核验依据", issue:"修订所示原文后再核验", pending:"补充规则或说明不适用的理由",
        not_applicable:"保留原文理由", stale:"按本版规则重新核验"};
      detail.append(node("p", applies[report.applicability] + " · 下一步 · " + next[report.status]));
      if (report.reason && report.reason !== reason) detail.append(node("p", report.reason));
      if (view.source && !report.table?.rows?.length && !report.findings.some(f => f.sources?.length)) {
        const gap = report.status === "pass" ? "整稿检查，无单独引文" : "暂无可定位的依据";
        detail.append(node("p", "核验范围 · " + view.source.filename + " · 原稿 v" + view.source.revision + " · " + gap));
      }
      const origin = report.evidence_origin;
      if (origin?.source) {
        detail.append(identifier("上次核验版本", "原稿 v" + origin.source.revision + " · 回执 " + origin.result_id));
      }
      const original = table(report);
      if (original) detail.append(original);
      const list = document.createElement("ul");
      for (const finding of report.findings) {
        const item = node("li", ruleCheckStatus[finding.status] + " · " + (ruleFindingTitle[finding.code] || finding.code) +
          (finding.target ? " · " + finding.target : ""));
        item.dataset.finding = finding.code;
        if (finding.evidence_origin?.result_id) {
          item.append(identifier("保留依据", finding.evidence_origin.result_id));
        }
        if (finding.scope) item.append(node("p", "作用域 " + finding.scope));
        if (finding.route) item.append(node("p", "流程 " + finding.route));
        if (finding.state) {
          const state = Object.entries(finding.state).map(([name, value]) => name + " = " + value);
          item.append(node("p", "初始状态 " + state.join(" · ")));
        }
        for (const step of finding.path || []) {
          const outcome = { match: "命中", false: "未命中", unknown: "条件缺项" }[step.status];
          item.append(node("p", step.branch + " · " + step.condition + " · " + outcome));
        }
        if (finding.coverage) item.append(node("p", "覆盖分支 " + finding.coverage.join(" · ")));
        if (finding.matched) {
          const outcome = (finding.fallback ? "兜底命中 " : "首条命中 ") + finding.matched;
          item.append(node("p", outcome + (finding.action ? " · 动作 " + finding.action : "")));
        }
        if (finding.expected_branch) item.append(node("p", "原稿预期 " + finding.expected_branch));
        for (const step of finding.steps || []) {
          const operations = { replace: "替换", add: "加", subtract: "减", multiply: "倍率", min: "下限",
            max: "上限", floor: "向下取整", ceil: "向上取整", truncate: "截断", half_up: "四舍五入",
            half_even: "银行家舍入", clamp: "上下限", exact: "保持精确增量" };
          item.append(node("p", step.before + " → " + operations[step.operation] + " " + step.operand +
            " " + step.operand_unit + " → " + step.after + (step.branch ? " · " + step.branch : "")));
        }
        if (finding.computed !== undefined) {
          item.append(node("p", "复算 " + finding.computed + " " + finding.unit + " · 原稿 " + finding.claim +
            " " + finding.unit + " · 差值 " + finding.difference));
        }
        if (finding.expected !== undefined) {
          const actual = finding.actual === undefined ? "" :
            " · 引用 " + finding.actual + " " + finding.consumer_unit;
          item.append(node("p", "权威 " + finding.expected + " " + finding.unit + actual));
        }
        for (const ref of finding.sources || []) {
          const quote = node("blockquote", ref.excerpt);
          quote.className = "source-text";
          item.append(quote, sourceContext(ref));
        }
        list.append(item);
      }
      if (list.childElementCount) detail.append(list);
      container.append(detail);
    }
  }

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
}
