"use strict";

// Preserve an uncertain request so a later view can recover the same receipt (AD-3, AD-5).
function matchHandoffDecision(receipt, packet, kind) {
  const { body, target, workspaceId } = packet;
  const fields = ["project_id", "operation_id", "review_id", "base_revision", "source_id", "source_revision", "reason"];
  if (receipt?.decision !== kind || receipt.workspace_id !== workspaceId ||
      fields.some(key => receipt[key] !== body[key]) ||
      typeof receipt.person !== "string" || !receipt.person.trim() || !Number.isFinite(Date.parse(receipt.recorded_utc))) {
    return false;
  }
  if (kind === "return") return matchHandoffTarget(receipt.item, target);
  const correctTarget = target ? matchHandoffTarget(receipt.target, target) :
    receipt.target?.kind === "portfolio" && /^[a-f0-9]{64}$/.test(packet.portfolioTargetId) &&
    receipt.target.item_id === packet.portfolioTargetId;
  return correctTarget && receipt.item?.kind === "observation" && /^[a-f0-9]{64}$/.test(receipt.item.item_id) &&
    receipt.item.label === body.observation && receipt.owner === body.owner &&
    receipt.next_verification === body.next_verification;
}

function matchHandoffTarget(actual, target) {
  if (!actual || !target || ["item_id", "kind", "label"].some(key => actual[key] !== target[key])) return false;
  const location = ["name", "line", "column", "start", "end", "excerpt"];
  return !target.passage || (actual.passage && location.every(key => actual.passage[key] === target.passage[key]));
}

function handoffDecisionTargetLabel(item) {
  const kinds = { gdd: "GDD", attachment: "附件", mechanic: "机制", pillars: "支柱", rule: "核验",
    direction: "视觉或交互", passage: "原文段落" };
  if (item.passage) return kinds.passage + " · " + item.label + " · 字符 " +
    item.passage.start + "–" + item.passage.end + " · " + item.passage.excerpt.slice(0, 64);
  return (kinds[item.kind] || item.kind) + " · " + item.label;
}

function bindHandoffDecision(document, api, getScope, refresh, kind) {
  const deferring = kind === "defer";
  const missingTarget = "missing-target";
  const verb = deferring ? "延期" : "退回";
  const byId = id => document.getElementById("handoff-" + kind + "-" + id.replaceAll("_", "-"));
  const form = byId("form");
  const picker = byId("item");
  const excerpt = byId("excerpt");
  const retry = byId("retry");
  const pendingDetail = byId("pending");
  const status = byId("note");
  const labels = deferring
    ? { observation: "观察", owner: "负责人", next_verification: "下一次验证", reason: "理由" }
    : { reason: "理由" };
  const input = Object.fromEntries(Object.keys(labels).map(field => [field, byId(field)]));
  const drafts = new Map();
  const inFlight = new Set();
  let displayedKey;
  let displayedView;

  const keyFor = active => "local01.handoff.pending." + kind + "." + active.workspaceId + "." + active.projectId;
  const fieldsFrom = record => Object.fromEntries(Object.keys(input).map(field => [field, record[field]]));
  const eligible = view => deferring
    ? (view?.review_items ?? []).filter(item => view.defer_targets?.includes(item.item_id))
    : view?.review_items ?? [];

  function note(text = "") {
    status.textContent = text;
    status.hidden = !text;
  }

  function pendingFor(active) {
    if (!active) return null;
    try {
      const packet = JSON.parse(readHandoffStorage(keyFor(active)));
      if (packet?.workspaceId === active.workspaceId && packet.body?.project_id === active.projectId &&
          typeof packet.body?.operation_id === "string" && packet.body.name === active.name) return packet;
    } catch {
      // Malformed tab state has no verified request to resend.
    }
    return null;
  }

  function showExcerpt(target) {
    const passage = target?.passage;
    excerpt.replaceChildren(...(passage ? [handoffCitation(document, passage)] : []));
    excerpt.hidden = !passage;
  }

  function update() {
    const active = getScope();
    const key = active && keyFor(active);
    const view = active?.view;
    const pending = pendingFor(active);
    if (key !== displayedKey) note();
    const targets = eligible(view);
    form.hidden = !view?.review_id || (!deferring && !targets.length) || Boolean(pending);
    retry.hidden = !pending;
    retry.disabled = inFlight.has(key);
    pendingDetail.hidden = !pending;
    pendingDetail.textContent = pending ? [
      "待核对 · GDD v" + pending.body.source_revision,
      pending.target ? handoffDecisionTargetLabel(pending.target) : "独立非核心观察",
      ...Object.entries(labels).map(([field, label]) => label + " · " + pending.body[field]),
      "操作 " + pending.body.operation_id,
    ].join("\n") : "";
    if (key !== displayedKey || view !== displayedView) {
      const draft = drafts.get(key);
      const itemId = draft?.source_id === view?.source?.id && targets.some(item => item.item_id === draft?.item_id)
        ? draft.item_id : null;
      const choices = targets.map(item => [item.item_id, handoffDecisionTargetLabel(item)]);
      const missing = deferring && view?.review_id && draft?.item_id && (draft.needsTarget || !itemId);
      if (missing) {
        draft.needsTarget = true;
        choices.unshift([missingTarget, "原关联材料已失效 · " + (draft.item_label || draft.item_id)]);
      }
      setHandoffOptions(document, picker, choices, missing ? missingTarget : itemId,
        deferring ? "独立非核心观察" : "选择确切审阅项");
      showExcerpt(missing ? null : targets.find(item => item.item_id === itemId));
      for (const [field, control] of Object.entries(input)) control.value = draft?.[field] ?? "";
    }
    displayedKey = key;
    displayedView = view;
  }

  function saveDraft() {
    const active = getScope();
    if (!active?.view || form.hidden) return;
    const key = keyFor(active);
    const item = eligible(active.view).find(target => target.item_id === picker.value);
    const selection = deferring && picker.value === missingTarget ? drafts.get(key) : {
      item_id: picker.value, item_label: item && handoffDecisionTargetLabel(item),
      source_id: active.view.source.id, review_id: active.view.review_id,
    };
    const draft = { ...selection,
      ...Object.fromEntries(Object.entries(input).map(([field, control]) => [field, control.value])) };
    drafts.set(key, draft);
    showExcerpt(item);
    return draft;
  }

  function validText(value) {
    return value.trim() && !/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]/u.test(value) &&
      new TextEncoder().encode(value).length <= 4096;
  }

  function clearPending(active, packet) {
    if (pendingFor(active)?.body.operation_id === packet.body.operation_id) clearHandoffStorage(keyFor(active));
  }

  function matchingRecordedDecision(view, packet) {
    const fields = ["project_id", "source_id", "source_revision", "reason", "owner", "next_verification"];
    const body = packet.body;
    return view.decisions.find(receipt => {
      if (receipt.decision !== kind || receipt.workspace_id !== packet.workspaceId ||
          fields.some(field => receipt[field] !== body[field])) return false;
      if (!deferring) return matchHandoffTarget(receipt.item, packet.target);
      const targetId = packet.target?.item_id ?? packet.portfolioTargetId;
      return receipt.item.label === body.observation && receipt.target.item_id === targetId;
    });
  }

  async function bindEarlierPortfolioTarget(active, packet) {
    const fields = ["name", "project_id", "source_id", "source_revision", ...Object.keys(blankHandoffSelection())];
    const lookup = Object.fromEntries(fields.map(field => [field, packet.body[field]]));
    const review = await api("/api/projects/handoff/review", lookup);
    if (!matchHandoffReview(review, lookup, packet.workspaceId, packet.body.base_revision) ||
        !/^[a-f0-9]{64}$/.test(review.defer_portfolio_target_id)) {
      throw new Error("原审阅组合的独立观察目标无法核对。");
    }
    if (pendingFor(active)?.body.operation_id !== packet.body.operation_id) {
      throw new Error("待核对请求已变化，请刷新审阅。");
    }
    packet.portfolioTargetId = review.defer_portfolio_target_id;
    writeHandoffStorage(keyFor(active), JSON.stringify(packet));
  }

  function matchesDraft(draft, body) {
    return draft?.review_id === body.review_id && draft.source_id === body.source_id &&
      (draft.item_id || undefined) === body.item_id && Object.keys(input).every(field => draft[field] === body[field]);
  }

  async function send(active, packet) {
    const key = keyFor(active);
    if (inFlight.has(key)) return;
    inFlight.add(key);
    update();
    note("正在核对" + verb + "回执");
    const onScreen = () => {
      const current = getScope();
      return current?.workspaceId === active.workspaceId && current.projectId === active.projectId;
    };
    let refreshSelection = false;
    try {
      if (deferring && !packet.target && !packet.portfolioTargetId) {
        try {
          await bindEarlierPortfolioTarget(active, packet);
        } catch {
          if (onScreen()) note("原延期结果仍待核对，无法确认其独立观察目标。");
          return;
        }
      }
      const receipt = await api("/api/projects/handoff/" + kind, packet.body);
      if (!matchHandoffDecision(receipt, packet, kind)) throw new Error("回执与原请求不匹配。");
      clearPending(active, packet);
      if (matchesDraft(drafts.get(key), packet.body)) {
        drafts.delete(key);
        if (onScreen()) {
          for (const control of Object.values(input)) control.value = "";
          picker.value = "";
          showExcerpt(null);
        }
      }
      if (onScreen()) note(verb + "已记录 · " + receipt.person + " · 编辑 v" + receipt.base_revision + " · " + receipt.recorded_utc);
      refreshSelection = true;
    } catch (error) {
      const conflicts = ["review_changed", "operation_conflict", "review_item_mismatch", "review_item_not_deferrable"];
      if (conflicts.includes(error.code)) {
        clearPending(active, packet);
        if (!drafts.has(key)) drafts.set(key, { item_id: packet.body.item_id,
          item_label: packet.target && handoffDecisionTargetLabel(packet.target), source_id: packet.body.source_id,
          review_id: packet.body.review_id, ...fieldsFrom(packet.body) });
        if (onScreen()) {
          note(error.message + " 请核对当前组合后重新提交。");
          refreshSelection = true;
        }
      } else if (onScreen()) {
        note(verb + "结果待核对。可重试原请求。 " + error.message);
      }
    } finally {
      inFlight.delete(key);
      if (onScreen()) update();
    }
    if (refreshSelection && onScreen()) await refresh();
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const active = getScope();
    const view = active?.view;
    if (!view?.review_id) return;
    if (pendingFor(active)) {
      update();
      return;
    }
    if (form.hidden) return;
    const draft = saveDraft();
    if (deferring && picker.value === missingTarget) {
      note("原关联材料已失效。请选择新的关联材料，或明确选择独立非核心观察。");
      return;
    }
    const target = eligible(view).find(item => item.item_id === draft.item_id) ?? null;
    if ((!target && (!deferring || draft.item_id)) || !Object.keys(input).every(field => validText(draft[field]))) {
      note(deferring ? "请填写观察、负责人、下一次验证和理由，每项最多 4 KiB。"
        : "请选择审阅项并填写非空理由，最多 4 KiB。");
      return;
    }
    const key = keyFor(active);
    const body = { ...view.combination.selection, name: active.name, project_id: active.projectId,
      source_id: view.source.id, source_revision: view.source.revision,
      review_id: view.review_id, base_revision: view.project_revision, operation_id: crypto.randomUUID(),
      ...(target ? { item_id: target.item_id } : {}), ...fieldsFrom(draft) };
    const packet = { body, target, workspaceId: active.workspaceId,
      ...(deferring && !target ? { portfolioTargetId: view.defer_portfolio_target_id } : {}) };
    if (deferring && !target && !/^[a-f0-9]{64}$/.test(packet.portfolioTargetId)) {
      note("无法核对当前组合的独立观察目标，请刷新审阅。");
      return;
    }
    const recorded = matchingRecordedDecision(view, packet);
    if (recorded) {
      note("已有相同记录 · " + recorded.person + " · " + recorded.recorded_utc);
      return;
    }
    try {
      writeHandoffStorage(key, JSON.stringify(packet));
    } catch {
      note("无法保留操作标识。请恢复本机标签页存储后再提交。");
      return;
    }
    return send(active, packet);
  });
  retry.addEventListener("click", () => {
    const active = getScope();
    const packet = pendingFor(active);
    if (packet) return send(active, packet);
  });
  picker.addEventListener("change", saveDraft);
  for (const control of Object.values(input)) control.addEventListener("input", saveDraft);
  return { update };
}
