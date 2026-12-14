"""Claim a single public check under the original design turn. AD-7/8/9, ADR-0031/35."""

from contextlib import contextmanager
from hashlib import sha256
import re

from . import chat_inputs, execution_results, execution_runs, material_fetch, materials, operation_access
from .design_flow import DESIGN_FLOW_ROLE
from .execution_intent import _json
from .material_intent import PublicCheck, verification
from .native import NativeOutcome
from .paths import ProjectError


def _grant(store, turn, context):
    access = operation_access.participation()
    if not access or access.rounds.workspace_id != store.workspace_id or not verification(turn["text"]):
        raise ProjectError("material_denied", "A current design question and operator are required.")
    access.check(write=True)
    intent = PublicCheck.build(turn, turn["text"], context)
    data = (*store.scope, access.subject, access.epoch, turn["thread_id"], turn["source_id"],
            turn["base_revision"], turn["operation_id"], turn["task_id"], turn["text"], intent.urls, intent.retain)
    return sha256(_json(data).encode("utf-8")).hexdigest()


def authorize(db, store, turn, context):
    db.execute("""CREATE TABLE IF NOT EXISTS material_grant (
                  workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
                  operation_id TEXT NOT NULL, proof TEXT NOT NULL, claimed INTEGER,
                  PRIMARY KEY (workspace_id, project_id, task_id, operation_id))""")
    db.execute("INSERT INTO material_grant VALUES (?, ?, ?, ?, ?, NULL)",
               (*store.scope, turn["task_id"], turn["operation_id"], _grant(store, turn, context)))


@contextmanager
def _boundary(work, *, claim=False):
    from .project_chat import _turn

    store = work.store
    with work.dispatch_permission(), store.index.project_transaction(
            store.name, store.project_id, include_path=True) as (db, project, path):
        work.check_stop()
        row = store._owned_attempt(db, work.task)
        run = execution_runs.read(db, store.scope, row)
        execution_results.permit_publication(db, store.scope, row, run, recovered=work.recovered)
        if (row["role"] != DESIGN_FLOW_ROLE or row["session_id"] is None or not run["uncertain"]
                or row["status"] != ("paused" if work.recovered else "running")
                or any(row[key] != work.task[key] for key in execution_results._OWNER)
                or store.index._removed_from_workbench(path) or run["prompt"] != work.prompt):
            raise NativeOutcome("paused", "outcome_unknown")
        if not work.recovered:
            turn = _turn(db, store.scope, row["operation_id"])
            context = chat_inputs.require(db, store, project, row, work.prompt, require_digest=True)
            if (row["base_revision"] != project["revision"] or turn is None or turn["kind"] != "design"
                    or turn["task_id"] != row["task_id"] or turn["base_revision"] != project["revision"]
                    or not (context or {}).get("guide", {}).get("verify_public")
                    or PublicCheck.build(row, work.prompt, context) != work.design_flow):
                raise NativeOutcome("paused", "chat_context_changed")
            params = (*store.scope, row["task_id"], row["operation_id"], _grant(store, turn, context))
            condition = "workspace_id=? AND project_id=? AND task_id=? AND operation_id=? AND proof=?"
            if claim:
                changed = db.execute("UPDATE material_grant SET claimed=? WHERE " + condition + " AND claimed IS NULL",
                                     (run["generation"], *params))
                if changed.rowcount != 1:
                    raise NativeOutcome("paused", "outcome_unknown")
            elif not db.execute("SELECT 1 FROM material_grant WHERE " + condition + " AND claimed=?",
                                (*params, run["generation"])).fetchone():
                raise NativeOutcome("paused", "outcome_unknown")
        operation_access.check_write()
        yield db, row, run, path


def _retrieve(work, proposal):
    url, retain, focus = proposal

    def check():
        with _boundary(work):
            pass

    # Never hold a transaction or a reservation during DNS, connection, TLS or transfer.
    try:
        _, _, filename = material_fetch.target(url, not retain)
        if not retain:
            article = material_fetch.fetch(url, read=True, before_request=check)
            # HTML preview separates adjacent inline nodes. Preserve sentence boundaries.
            text = re.sub(r"(?<![.!?。！？])\n", " ", article["text"])
        else:
            name, data = material_fetch.fetch(url, read=False, before_request=check)
            if name != filename:
                material_fetch.fail()
            if material_fetch.filename(name) not in (".txt", ".md"):
                return {"outcome": "binary", "source": url}, (name, data)
            text = material_fetch.text_data(data)
    except ProjectError as error:
        if error.code not in ("material_url", "material_redirect", "material_type", "invalid_name",
                              "material_size", "material_fetch"):
            raise
        status = "failed" if error.code == "material_fetch" else "refused"
        return {"outcome": status, "reason": error.code}, None

    match = re.search(re.escape(focus), text, flags=re.I)
    if not match:
        return {"outcome": "unverified", "source": url}, None
    # Only a bounded quotation is conversation evidence. Never feed it into an executor.
    start = max(text.rfind("\n", 0, match.start()) + 1, match.start() - 90)
    excerpt = text[start:start + 360].split("\n", 1)[0].strip()
    receipt = {"outcome": "saved" if retain else "read", "source": url, "excerpt": excerpt}
    return receipt, (name, data) if retain else None


def finish(work, text):
    store = work.store
    copy = None
    if work.recovered:
        # A recovered native proposal is not a receipt for a transfer or permission to repeat one.
        receipt = {"outcome": "unknown"}
    else:
        with execution_results.inspect(store, work.task) as staged:
            if (staged.difference or not isinstance(staged.payload, dict)
                    or staged.payload.get("text") != text or staged.prompt != work.prompt):
                raise NativeOutcome("paused", "outcome_unknown")
        with _boundary(work, claim=True):
            proposal = work.design_flow.proposal(text, work.prompt)
        if proposal is None:
            receipt = {"outcome": "refused", "reason": "no_authorized_source"}
        else:
            receipt, copy = _retrieve(work, proposal)
    with _boundary(work) as (db, row, run, path):
        if copy:
            try:
                receipt.update(materials._save(path, *copy))
            except (OSError, ProjectError):
                # An interrupted exclusive write can leave bytes. Never report a confirmed save.
                receipt = {"outcome": "unknown"}
        execution_results.publish(db, store.scope, row, run)
        store._complete(db, row["task_id"], {
            "result_id": sha256(("material/" + row["task_id"]).encode("ascii")).hexdigest(),
            "base_revision": row["base_revision"], "current_revision": True,
            "record_count": 0, "records": [], "material": receipt,
        })
