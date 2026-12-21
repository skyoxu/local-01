"use strict";

// Render the observed portfolio as text. The original material is never interpreted as HTML.
function handoffText(document, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
}

function handoffDetail(document, title, ...contents) {
  const node = document.createElement("details");
  node.append(handoffText(document, "summary", title), ...contents);
  return node;
}

function handoffPre(document, text) {
  const node = handoffText(document, "pre", text);
  node.className = "source-text";
  return node;
}

function handoffRecord(document, data) {
  return handoffPre(document, JSON.stringify(data, null, 2));
}

function handoffCitation(document, ref) {
  const quote = handoffText(document, "blockquote", ref.excerpt);
  quote.className = "source-text";
  const node = document.createElement("div");
  const focus = ref.line ? " · 第 " + ref.line + " 行" : "";
  const offset = Number.isInteger(ref.start) ? " · 字符 " + ref.start + "–" + ref.end : "";
  node.append(handoffText(document, "small", ref.name + focus + offset), quote);
  return node;
}

function handoffMechanics(document, extraction) {
  const { mechanisms, quantities, dispositions } = extraction;
  const quantityLabels = new Map(quantities.map(item => [item.id, item.label]));
  const result = handoffDetail(document, "已选机制与范围 · " + mechanisms.length,
    handoffText(document, "p", "提取结果 " + extraction.result_id));
  const kinds = { trigger: "触发", condition: "条件", result: "结果", constraint: "约束", scope: "范围" };
  for (const mechanic of mechanisms) {
    const scope = mechanic.scope;
    const material = handoffDetail(document, mechanic.title + " · " + mechanic.id,
      handoffText(document, "p", "范围 · " + (scope.label || scope.kind)));
    if (scope.line) material.append(handoffText(document, "p", "规则表第 " + scope.line + " 行"));
    for (const ref of scope.citations) material.append(handoffCitation(document, ref));
    for (const [heading, facts] of [["当前事实", mechanic.facts], ["待复查事实", mechanic.pending_facts],
      ["前置依赖", mechanic.prerequisites]]) {
      if (!facts.length) continue;
      const entries = document.createElement("ul");
      for (const fact of facts) {
        const kind = kinds[fact.kind] || fact.kind || fact.id;
        const item = handoffText(document, "li", kind + " · " + fact.id + " · " + (fact.detail || fact.evidence_status));
        if (fact.depends_on?.length) {
          item.append(handoffText(document, "p", "依赖事实 · " + fact.depends_on.join("、")));
        }
        if (fact.quantity_id) {
          const label = quantityLabels.get(fact.quantity_id);
          item.append(handoffText(document, "p", "关联数量 · " + (label ? label + " (" + fact.quantity_id + ")" : fact.quantity_id)));
        }
        if (fact.review_reason) item.append(handoffText(document, "p", fact.review_reason));
        for (const ref of [...(fact.sources ?? []), ...(fact.review_sources ?? [])]) item.append(handoffCitation(document, ref));
        entries.append(item);
      }
      material.append(handoffDetail(document, heading, entries));
    }
    for (const ref of [...mechanic.review_lines, ...mechanic.pending_spans]) material.append(handoffCitation(document, ref));
    result.append(material);
  }
  if (quantities.length) result.append(handoffDetail(document, "关联数量", handoffRecord(document, quantities)));
  if (dispositions.length) result.append(handoffDetail(document, "机制决定记录", handoffRecord(document, dispositions)));
  return result;
}

function handoffComparison(document, comparison) {
  const baseline = comparison.baseline;
  if (!baseline) return handoffText(document, "p", "此项目尚无 H1 可比较。");
  const headings = { selection_required: "请选择原稿后比较", unchanged: "与最近 H1 一致", changed: "与最近 H1 的差异" };
  const panel = handoffDetail(document, headings[comparison.status],
    handoffText(document, "p", "H1 · 编辑 v" + baseline.project_revision + " · 原稿 v" +
      baseline.source_revision + " · " + baseline.creator + " · " + baseline.confirmed_utc),
    handoffText(document, "small", "确认记录 " + baseline.confirmation_id));
  for (const item of comparison.documents) {
    const label = !item.before ? "新增材料" : !item.after ? "移除材料" : "材料变化";
    panel.append(handoffDetail(document, label + " · " + item.name,
      handoffText(document, "p", "H1 · " + (item.before?.sha256 ?? "无") + " → 当前 · " + (item.after?.sha256 ?? "无")),
      handoffRecord(document, item)));
  }
  for (const item of comparison.locator_rebinds) {
    panel.append(handoffDetail(document, "定位更新（内容相同） · " + item.name, handoffRecord(document, item)));
  }
  const sections = { project_revision: "当前修订", source: "GDD 来源", rule_evidence: "分层证据", selection: "组合选择",
    mechanics: "机制", pillars: "支柱", direction: "视觉与交互", readiness: "审阅资格", decisions: "退回与延期记录" };
  for (const [key, change] of Object.entries(comparison.sections)) {
    panel.append(handoffDetail(document, sections[key] || key, handoffText(document, "h5", "最近 H1"),
      handoffRecord(document, change.before), handoffText(document, "h5", "当前"), handoffRecord(document, change.after)));
  }
  return panel;
}

function renderHandoffConfirmationChanges(document, output, details, original) {
  output.replaceChildren();
  if (!details || typeof details !== "object") return;
  if (details.previous_review_id !== undefined &&
      (details.previous_review_id !== original.review_id || details.preparation_id !== original.preparation_id)) return;

  const labels = {
    source_selection_required: "原稿已不可选，请在当前项目中重新选择。",
    evidence_selection_required: "原选证据已不可用。以下仅比较仍可核对的原稿与材料，请自行重新选择证据。",
    accepted_successor_preview: "以下仅预览已接收的后续原稿。请自行选择。",
    current_selection: "原所见审阅与当前组合的差异",
  };
  const lines = [];
  if (labels[details.comparison_status]) lines.push(handoffText(document, "p", labels[details.comparison_status]));
  if (details.preview_source) lines.push(handoffText(document, "p", details.preview_source.filename +
    " · 原稿 v" + details.preview_source.revision));
  if (details.previous_confirmation_id !== undefined) {
    lines.push(handoffText(document, "p", "H1 基线 · " + (details.previous_confirmation_id ?? "无") +
      " → " + (details.current_confirmation?.confirmation_id ?? "无")));
  }
  for (const change of details.changes?.documents ?? []) {
    lines.push(handoffDetail(document, "材料差异 · " + change.name, handoffRecord(document, change)));
  }
  for (const change of details.changes?.locator_rebinds ?? []) {
    lines.push(handoffDetail(document, "定位变化 · " + change.name, handoffRecord(document, change)));
  }
  for (const [key, change] of Object.entries(details.changes?.sections ?? {})) {
    lines.push(handoffDetail(document, "组合差异 · " + key, handoffRecord(document, change)));
  }
  if (details.blockers?.length) {
    lines.push(handoffDetail(document, "当前阻断", handoffRecord(document, details.blockers)));
  }
  if (Object.keys(details.unavailable ?? {}).length) {
    lines.push(handoffDetail(document, "已不可用的原选择", handoffRecord(document, details.unavailable)));
  }
  if (details.source_choices?.length) {
    const choices = details.source_choices.map(item => item.filename + " · 原稿 v" + item.revision);
    lines.push(handoffDetail(document, "当前可选原稿", handoffText(document, "p", choices.join("、"))));
  }
  if (details.evidence_choices && Object.values(details.evidence_choices).some(choices => choices.length)) {
    lines.push(handoffDetail(document, "当前可选证据", handoffRecord(document, details.evidence_choices)));
  }
  output.append(...lines);
}

function handoffRuleContext(documents, ref) {
  const original = documents.find(item => item.document_id === ref.source_id && item.sha256 === ref.sha256);
  if (typeof original?.text !== "string") return [];
  const chars = Array.from(original.text);
  if (chars.slice(ref.start, ref.end).join("") !== ref.excerpt) throw new Error("出处与审阅原件不匹配。");
  const lines = original.text.split(/\r\n|[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]/u);
  if (!lines.at(-1)) lines.pop();
  const first = Math.max(0, ref.line - 3);
  return lines.slice(first, ref.line + 2).map((text, index) => ({ text, line: first + index + 1 }));
}

function renderHandoffReview(document, output, view) {
  const { combination, comparison, documents } = view;
  const status = combination.ready_for_review ? "符合待人审资格" : "尚未具备待人审资格";
  const heading = handoffText(document, "h4", status);
  heading.dataset.reviewEligibility = combination.ready_for_review ? "ready" : "blocked";
  const blockers = document.createElement("ul");
  for (const item of combination.blockers) {
    const target = view.review_items.find(candidate => candidate.item_id === item.item_id);
    const detail = [item.layer, item.mechanic_id, item.fact_id, item.aspect, item.finding_id, target?.label,
      ruleCheckStatus[item.status] || item.status, item.reason].filter(Boolean);
    const li = handoffText(document, "li", detail.join(" · "));
    li.dataset.reviewBlocker = item.code;
    blockers.append(li);
  }
  const nodes = [heading, blockers, handoffComparison(document, comparison)];
  if (!view.source) {
    output.replaceChildren(...nodes);
    return;
  }
  nodes.splice(1, 0, handoffText(document, "p", view.project_name + " · 编辑 v" + view.project_revision +
    " · 原稿 v" + view.source.revision), handoffText(document, "small", "审阅 " + view.review_id));

  const originals = handoffDetail(document, "原稿与同项目材料 · " + documents.length);
  for (const item of documents) {
    const meta = handoffText(document, "p", item.encoding + " · " + item.size_bytes + " bytes · SHA-256 " + item.sha256);
    const source = handoffDetail(document, item.name, meta, typeof item.text === "string" ?
      handoffPre(document, item.text) : handoffText(document, "p", "二进制材料，可按项目内路径查看。"));
    source.dataset.reviewDocument = item.document_id;
    originals.append(source);
  }
  nodes.push(originals);
  if (combination.mechanics) nodes.push(handoffMechanics(document, combination.mechanics));
  if (combination.pillars) {
    const list = document.createElement("ul");
    const pillar = combination.pillars;
    list.append(...renderPillarResult(document, { ...pillar, pillar_review: pillar.evaluation, current_revision: true },
      null, { readOnly: true }));
    nodes.push(handoffDetail(document, "支柱证据与创作者决定", list));
  }
  const direction = handoffDetail(document, "视觉与交互证据");
  for (const [key, title] of [["visual", "视觉"], ["interaction", "交互反馈"]]) {
    const gdd = combination.direction.gdd[key];
    const ux = combination.direction.ux?.artifacts.find(item => item.category === key);
    const section = handoffDetail(document, title);
    if (!gdd.length && !ux) section.append(handoffText(document, "p", "此组合缺少对应证据。"));
    for (const ref of gdd) section.append(handoffCitation(document, ref));
    if (ux) {
      section.append(handoffText(document, "p", "UX 补充 · " + ux.name));
      for (const ref of ux.excerpts) section.append(handoffCitation(document, ref));
    }
    direction.append(section);
  }
  nodes.push(direction);
  const checks = document.createElement("div");
  const evidence = view.rule_evidence;
  renderRuleChecks(document, checks, { ...evidence, source: view.source, project_revision: view.project_revision },
    ref => handoffRuleContext(documents, ref));
  nodes.push(handoffDetail(document, "GDD各阶段核验证据", ...(evidence.receipt ? [
    handoffText(document, "p", "核验回执 · " + evidence.receipt.result_id),
  ] : []), checks));
  if (view.decisions.length) {
    const history = handoffDetail(document, "退回与延期记录 · " + view.decisions.length);
    for (const receipt of view.decisions) {
      const label = receipt.decision === "return" ? "退回" : "延期";
      const item = handoffDetail(document, label + " · " + receipt.item.label,
        handoffText(document, "p", receipt.person + " · " + receipt.recorded_utc + " · 编辑 v" + receipt.base_revision),
        handoffText(document, "p", receipt.reason));
      if (receipt.decision === "defer") {
        const target = receipt.target.kind === "portfolio" ? "独立非核心观察" : receipt.target.label;
        item.append(handoffText(document, "p", "范围 · " + target), handoffText(document, "p", "负责人 · " + receipt.owner),
          handoffText(document, "p", "下一次验证 · " + receipt.next_verification));
      }
      if (receipt.item.passage) item.append(handoffCitation(document, receipt.item.passage));
      item.append(handoffRecord(document, receipt));
      history.append(item);
    }
    nodes.push(history);
  }
  output.replaceChildren(...nodes);
}

// ADR-0032. Both live checks and the handoff snapshot render the same layers and original text.
function ruleLayerRenderer(document, view, readOriginal) {
  const node = (tag, value) => handoffText(document, tag, value);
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
      const numeric = f => f.status === "issue" && f.sources?.length &&
        ((id === "G2" && f.code === "dbt_value_conflict") || (id === "G4" && f.code === "led_result_mismatch"));
      const advisory = report.status === "issue" && report.applicability === "applicable" &&
        report.findings.some(numeric) && report.findings.every(f => f.status === "pass" || numeric(f));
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
      const title = ruleStageNames[id] || id, outcome = advisory ? "数值提醒" : ruleCheckStatus[report.status];
      const summary = node("summary", title + " · " + outcome);
      if (container.hasAttribute?.("data-stage-details")) {
        summary.replaceChildren(node("span", id), node("span", title), node("b", outcome));
        if (advisory) summary.dataset.advisory = "true";
      }
      detail.append(summary, node("p", reason));
      const applies = {applicable:"适用", excluded:"有依据地不适用", unknown:"适用性待核对"};
      const next = {pass:"保留核验依据", issue:"修订所示原文后再核验", pending:"补充规则或说明不适用的理由",
        not_applicable:"保留原文理由", stale:"按本版规则重新核验"};
      detail.append(node("p", applies[report.applicability] + " · 下一步 · " + (advisory ? "保留差异供试玩参考，不阻塞交付预审" : next[report.status])));
      const missing = {G2:"请在数值表里写明数值来源、使用位置、取值和单位。",
        G3:"请在规则表里写明初始状态、触发条件、分支顺序和预期结果。",
        G4:"请在计算表里写明起始值、叠加顺序、取整方式和预期结果。"};
      if (report.status === "pending" && report.applicability === "unknown" && missing[id] && view.history?.length &&
          !report.findings.length && !report.table?.rows?.length)
        detail.append(node("p", "这版原稿中未识别到可核对的规则表。" + missing[id] + "如果不适用，请在原稿中注明具体原因。"));
      else if (report.reason && report.reason !== reason) detail.append(node("p", report.reason));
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
        const item = node("li", (numeric(finding) ? "数值提醒" : ruleCheckStatus[finding.status]) + " · " + (ruleFindingTitle[finding.code] || finding.code) +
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

  return layers;
}
