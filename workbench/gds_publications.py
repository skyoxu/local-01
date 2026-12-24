"""Check immutable publication groups and their prior source chain (AD-6, ADR-0031, ADR-0035)."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import re

from . import design_drafts, artifact_lineage, artifact_names, brief_progress, brief_sources, gds_execution_state, gds_validation
from .design_projection import _object, _result_id, gds_evidence_result, gds_evidence_sources
from .execution_intent import _ROLE, _json
from .gdd_progress import FACILITATION
from .gds_research import citation_texts
from .gds_sources import DesignInput, _fixed_input, _present, _source_id, brief_reference
from .gds_workflow import GDD_ID, GDS_ADAPTER, PRD_ID, RESEARCH_ID, REPORT, WorkflowRequest, _ARTIFACTS
from .paths import ProjectError


_TABLES = ("executor_task", "executor_attempt", "executor_gds", "executor_parent_result", "executor_gds_candidate")


def ux_proof(executor, native):
    proof = {"codex": "codex_native_rollout", "opencode": "opencode_native_message"}.get(executor)
    if (proof and isinstance(native, dict) and native.get("entry_point") == GDS_ADAPTER
            and native.get("workflow") == "gds-ux" and native.get("executor") == executor
            and native.get("proof") == proof and isinstance(native.get("skill_sha256"), str)
            and re.fullmatch(r"[a-f0-9]{64}", native["skill_sha256"])):
        return proof
    return None


def utc_stamp(value):
    saved = datetime.fromisoformat(value)
    if saved.tzinfo is None:
        raise ValueError("Missing publication timezone.")
    return saved.astimezone(timezone.utc).strftime("%Y%m%d-%H%M%S")


def timestamped(name, saved):
    stem, extension = name.rsplit(".", 1)
    return f"{stem}-{utc_stamp(saved)}.{extension}"


def _generation_current(db, scope, task_id):
    """Compare in the publication transaction, before this result enters catalog replay."""
    from . import artifact_catalog, guide_inputs, project_chat_context
    owner = artifact_names.initial_task(artifact_names.replacement_parents(db, scope), task_id)
    context = project_chat_context.read(db, scope, owner)
    if context is None:
        return True  # Standalone generation has no chat context.
    thread = artifact_catalog._origins(db, scope).get(owner)
    expected = context.get("accepted_heads")
    return bool(thread and guide_inputs._heads(db, scope, thread) == expected)


def publish(db, scope, task_id, projection):
    """Keep the task receipt, group and every member in the caller's single write transaction."""
    staged = "candidate_refs" in projection and "source_contract" in projection
    if staged:
        projection = {**projection, "lineage_version": 2}
        generates = any(ref["name"] in ("brief.md", "gdd.md") for ref in projection["candidate_refs"])
        if generates and projection["current_revision"] and not _generation_current(db, scope, task_id):
            # Preserve the late native receipt, without adopting it or dispatching evidence.
            projection["current_revision"] = False
    identity = projection["result_id"]
    db.execute(
        """INSERT INTO executor_parent_result (workspace_id, project_id, task_id, result_id, payload)
           VALUES (?, ?, ?, ?, ?)""", (*scope, task_id, identity, _json(projection)),
    )
    if not staged:
        return
    for task, result, _, design in verified_groups(db, scope, staging=identity):
        if task["result_id"] == identity and result is not None:
            artifact_lineage.save_manifest(db, scope, result)
            artifact_lineage.check_manifest(db, scope, result, result["lineage"])
            if design:
                from .save_evidence import register
                register(db, scope, result["lineage"]["gdd_version_id"], design[0], task["base_revision"],
                         design[1], task["source_id"])
            return
    # Retain a late, unverified task in its original audit only. It cannot supply a catalog entry.
    if projection["current_revision"]:
        raise ProjectError("artifact_unavailable", "The staged publication group could not be verified.")


def published_group_ids(db, scope):
    """Inventory scoped publications before inner joins can hide a missing part of a group."""
    groups = set()
    if _present(db, "artifact_group"):
        groups.update(row[0] for row in db.execute(
            "SELECT result_id FROM artifact_group WHERE workspace_id=? AND project_id=?", scope,
        ))
    if _present(db, "executor_parent_result"):
        # Pre-manifest publications have a receipt naming candidate versions. A staged file alone is invisible.
        rows = db.execute(
            """SELECT result_id FROM executor_parent_result WHERE workspace_id=? AND project_id=?
               AND CASE WHEN json_valid(payload) THEN
                   json_extract(payload, '$.result_id')=result_id
                   AND json_type(payload, '$.candidate_refs')='array'
                   AND EXISTS (
                       SELECT 1 FROM json_each(payload, '$.candidate_refs') AS member
                       WHERE CASE WHEN member.type='object' THEN
                           json_type(member.value, '$.id')='text'
                           AND json_type(member.value, '$.name')='text'
                           AND json_type(member.value, '$.sha256')='text'
                       END
                   )
               END""", scope,
        )
        groups.update(row[0] for row in rows)
    return groups


def _tasks(db, scope):
    return db.execute(
        """SELECT task.workspace_id, task.project_id, task.task_id, task.operation_id, task.executor,
                  task.base_revision, task.updated_utc, workflow.workflow_id, workflow.mode,
                  workflow.source_id, result.payload, result.result_id
           FROM executor_task AS task
           JOIN executor_gds AS workflow USING (workspace_id, project_id, task_id)
           JOIN executor_attempt USING (workspace_id, project_id, task_id, operation_id)
           JOIN executor_parent_result AS result USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND task.role=? AND task.status='completed'
             AND length(task.session_id)>0
           ORDER BY result.sequence""", (*scope, _ROLE),
    )


def _verify_source(db, scope, task, result, generated):
    selected = result.get("selected_source")
    if task["source_id"] is None:
        if selected is not None:
            raise ValueError("Unexpected source.")
        return [], []
    key = task["base_revision"], task["source_id"]
    if key in generated:
        documents, members = generated[key]
    else:
        documents = _fixed_input(db, scope[1], *key)
        if not documents:
            raise ValueError("Missing or unpublished design input.")
        members = [artifact_lineage.fixed_member(task["source_id"], doc) for doc in documents]
    evidence = gds_evidence_sources({**dict(task), "gds": {"source_id": task["source_id"]}}, documents, None)
    # ad1c839 stored only the exact fixed-input name and digest. Such groups remain review-only.
    legacy = "source_contract" not in result
    if legacy and key in generated:
        raise ValueError("The legacy contract had no generated input references.")
    fields = ("name", "sha256") if legacy else ("source_id", "name", "sha256")
    files = [{field: item[field] for field in fields} for item in evidence]
    if selected != {"id": task["source_id"], "files": files}:
        raise ValueError("Unverified source.")
    refs = [{**member, "source_id": ref.get("source_id")} for member, ref in zip(members, files, strict=True)]
    return refs, evidence


def _creator_sources(db, scope, task, staging, needs_answer):
    if task["mode"] == "validate" or task["workflow_id"] == PRD_ID:
        return []
    saved = gds_execution_state.read(db, scope, task["task_id"])
    point = json.loads(saved["checkpoint"], object_pairs_hook=_object)
    if not isinstance(point, dict) or not isinstance(saved["initial_prompt"], str):
        raise ValueError("Missing creator evidence.")
    replies, answer = [], None
    if needs_answer and point.get("working_mode") == "facilitative":
        replies = point.get("design_replies", [])
        if (task["mode"] != "interactive" or not isinstance(replies, list)
                or any(not isinstance(r, dict) or not isinstance(r.get("text"), str) or r.get("step") not in FACILITATION
                       or not isinstance(r.get("checkpoint_id"), str) or not r["checkpoint_id"] for r in replies)):
            raise ValueError("Invalid facilitation answers.")
    elif needs_answer:
        answer = gds_execution_state.completed_reply(db, scope, task, point, saved["attempt_no"], staging=staging)
    owner = {**dict(task), "gds": {"source_id": task["source_id"]}}
    return gds_evidence_sources(owner, (), saved["initial_prompt"], answer, replies=replies)


def _check_locations(db, scope, task, result, evidence, rows, staging):
    if task["workflow_id"] == RESEARCH_ID:
        # ADR-0040. The immutable artifact digest is verified separately from optional references.
        result["citations"] = citation_texts(result.get("citations"))
        if result.get("records"):
            raise ValueError("Research cannot publish design records.")
    elif result.get("citations", []) != []:
        raise ValueError("Unexpected research citations.")
    if "source_contract" not in result:
        return
    if task["mode"] == "validate":
        gds_validation.check_saved_findings(rows[0]["markdown"], evidence, result["validation_findings"])
    elif "validation_findings" in result:
        raise ValueError("Unexpected validation report.")
    if not result["records"]:
        return
    needs_answer = any(loc["kind"] == "creator_answer" for row in result["records"] for loc in row["sources"])
    evidence = [*evidence, *_creator_sources(db, scope, task, staging, needs_answer)]
    # Reuse the native parser for classifications, duplicates, exact offsets and source restrictions.
    records = []
    for record in result["records"]:
        refs = [{"source_id": loc["source_id"], "line": loc["line"], "quote": loc["excerpt"]}
                for loc in record["sources"]]
        fields = {key: record[key] for key in ("topic", "finding", "decision")}
        records.append({**fields, "source_refs": refs})
    verified = gds_evidence_result(task, evidence, records)
    if _json(verified["records"]) != _json(result["records"]):
        raise ValueError("The saved design records differ from the original evidence.")


def _verify_brief(db, scope, task, published, staging):
    from .artifact_revisions import extend

    state = gds_execution_state.read(db, scope, task["task_id"])
    point = json.loads(state["checkpoint"], object_pairs_hook=_object)
    pinned = point.get("gdd_brief")
    gds_execution_state.verify_dispatch(db, scope, state, point, historical=not staging)
    if pinned is None and not staging:
        return []
    item = published.get(pinned["version_id"]) if pinned else None
    if not item and pinned:
        revisions, _ = extend(db, scope, dict(published), 0)
        item = revisions.get(pinned["version_id"])
    if not item or item["native_name"] != "brief.md" or brief_reference(item) != pinned:
        raise ValueError("The selected brief no longer matches its publication.")
    return [pinned]


def _verify_group(db, scope, task, generated, label, staging, brief_inputs, published):
    result = json.loads(task["payload"], object_pairs_hook=_object)
    workflow = task["workflow_id"]
    WorkflowRequest.parse(workflow, task["mode"], task["source_id"])
    if workflow == "gds-ux" and "invocation" in result and not ux_proof(task["executor"], result["invocation"]):
        raise ValueError("Inconsistent UX invocation proof.")
    expected = (REPORT,) if task["mode"] == "validate" else _ARTIFACTS[workflow]
    if (not isinstance(result, dict) or result.get("result_id") != task["result_id"]
            or task["result_id"] != _result_id(task) or type(result.get("base_revision")) is not int
            or result["base_revision"] != task["base_revision"] or type(result.get("current_revision")) is not bool
            or ("source_contract" in result and (type(result["source_contract"]) is not int
                                                 or result["source_contract"] != 1))):
        raise ValueError("Unverified publication.")
    if "source_contract" in result:
        records = result.get("records")
        step = result.get("workflow_step")
        if (not isinstance(step, str) or not step.strip() or not isinstance(records, list)
                or type(result.get("record_count")) is not int or result["record_count"] != len(records)
                or len(records) > 8 or any(not isinstance(record, dict) or not record.get("sources") for record in records)):
            raise ValueError("Incomplete GDS publication receipt.")
    utc_stamp(task["updated_utc"])
    if task["source_id"] and (task["base_revision"], task["source_id"]) not in generated:
        from .gds_sources import manual_drafts
        for identity, item, docs, refs in manual_drafts(db, scope, published):
            generated[item["base_revision"], identity] = docs, refs
    sources, evidence = _verify_source(db, scope, task, result, generated)
    rows = db.execute(
        """SELECT candidate_id, artifact_name, sha256, markdown FROM executor_gds_candidate
           WHERE workspace_id=? AND project_id=? AND task_id=? AND operation_id=? AND base_revision=?
           ORDER BY rowid""",
        (*scope, task["task_id"], task["operation_id"], task["base_revision"]),
    ).fetchall()
    # Before 59097c9 the original narrative had a different mandatory name.
    if (workflow == "gds-create-narrative" and "source_contract" not in result
            and len(rows) == 1 and rows[0]["artifact_name"] == "narrative.md"):
        expected = ("narrative.md",)
    refs = []
    for row in rows:
        name, version, text = row["artifact_name"], row["candidate_id"], row["markdown"]
        if (name not in expected or version != gds_execution_state.candidate_identity(
                scope, task["task_id"], task["operation_id"], name)
                or not isinstance(text, str) or not text.strip() or "\0" in text
                or sha256(text.encode("utf-8")).hexdigest() != row["sha256"]):
            raise ValueError("Unverified original.")
        refs.append({"id": version, "name": name, "sha256": row["sha256"]})
    if (sorted(ref["name"] for ref in refs) != sorted(expected)
            or sorted(result["candidate_refs"], key=lambda ref: ref["name"]) != sorted(refs, key=lambda ref: ref["name"])):
        raise ValueError("The publication group and references disagree.")
    _check_locations(db, scope, task, result, evidence, rows, task["result_id"] == staging)
    members = []
    for ref in refs:
        name, version = ref["name"], ref["id"]
        filename = label if label and name == artifact_names.primary_file(task) else timestamped(name, task["updated_utc"])
        members.append({"artifact_id": sha256(f"original/{version}".encode()).hexdigest(), "version_id": version,
                        "filename": filename, "native_name": name, "sha256": ref["sha256"], "group_id": task["result_id"]})
    root = next((item["version_id"] for item in members if item["native_name"] == "gdd.md"),
                sources[0]["version_id"] if sources else None)
    if workflow == GDD_ID and task["mode"] != "validate":
        sources.extend(_verify_brief(db, scope, task, published, task["result_id"] == staging))
    if workflow in design_drafts.BRANCHES:
        design_drafts.verify(db, scope, task, sources, evidence, members, task["result_id"] == staging, published)
    if task["mode"] == "guided":
        sources = brief_sources.verify(db, scope, task, result, rows[0]["markdown"], brief_inputs)
    lineage = artifact_lineage.manifest(scope, task, members, sources, root)
    if task["result_id"] != staging:
        artifact_lineage.check_manifest(db, scope, result, lineage)
    return {**result, "lineage": lineage}, rows


def verified_result_ids(db, scope):
    """Return only current-at-publication identities. Each consumer also enforces its own eligibility."""
    return {(task["task_id"], result["result_id"]) for task, result, _, _ in verified_groups(db, scope)
            if result and result["current_revision"] and result.get("source_contract") == 1}


def verified_groups(db, scope, *, gdd_only=False, staging=None, originals=None):
    """Resolve dependencies once in publication order. Late and legacy records stay history only."""
    if scope[0] is None or not all(_present(db, table) for table in _TABLES):
        return
    generated, brief_inputs, published = {}, {}, {} if originals is None else originals
    from .artifact_catalog import _group, _origins
    threads = _origins(db, scope)
    labels = artifact_names.primary_labels(db, scope)
    parents = artifact_names.replacement_parents(db, scope)
    for task in _tasks(db, scope):
        try:
            label = labels.get(artifact_names.initial_task(parents, task["task_id"]))
            result, rows = _verify_group(db, scope, task, generated, label, staging, brief_inputs, published)
            if (task["workflow_id"] in (RESEARCH_ID, brief_progress.ID)
                    and result["current_revision"] and result.get("source_contract") == 1):
                brief_inputs[task["task_id"], task["workflow_id"]], = result["lineage"]["members"]
                if task["workflow_id"] == brief_progress.ID:
                    owner = artifact_names.initial_task(parents, task["task_id"])
                    item, = _group(db, scope, task, {"revision": task["base_revision"]},
                                   threads.get(owner), None, result, rows)
                    published[item["version_id"]] = item
            if (task["workflow_id"] == GDD_ID and task["mode"] != "validate"
                    and result["current_revision"] and result.get("source_contract") == 1):
                ordered = sorted(rows, key=lambda row: row["artifact_name"] != "gdd.md")
                source = _source_id(scope[1], "generated", ordered[0]["candidate_id"])
                documents = tuple(DesignInput(row["artifact_name"], row["markdown"].encode("utf-8"),
                                              "utf-8", row["markdown"]) for row in ordered)
                members = sorted(result["lineage"]["members"], key=lambda item: item["native_name"] != "gdd.md")
                owner = artifact_names.initial_task(parents, task["task_id"])
                group = _group(db, scope, task, {"revision": task["base_revision"]}, threads.get(owner), None, result, rows)
                original = next(item for item in group if item["native_name"] == "gdd.md")
                published[original["version_id"]] = original
                generated[task["base_revision"], source] = documents, members
                yield task, result, rows, (source, documents)
            elif not gdd_only:
                yield task, result, rows, None
        except (ProjectError, ValueError, KeyError, TypeError, RecursionError, OverflowError):
            if not gdd_only:
                yield task, None, (), None
