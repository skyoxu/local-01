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
  nodes.push(handoffDetail(document, "G1–G4 核验证据", ...(evidence.receipt ? [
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
