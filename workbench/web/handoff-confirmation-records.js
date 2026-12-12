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
