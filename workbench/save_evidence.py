"""Scoped GDD save events and immutable input keys (AD-6/8/10, ADR-0031/32/35)."""

from contextlib import contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json

from . import gds_sources
from .paths import ProjectError


# Bump the affected contract on a change to its parser, semantics or grounding rules.
LAYER_RULES = {"G1": "structure-1", "G2": "dbt-1", "G3": "rt-2", "G4": "led-1"}
PREVIOUS_PILLAR_RULES = {"mechanics": "effective-facts-2", "citations": "spine-3"}
PILLAR_RULES = {**PREVIOUS_PILLAR_RULES, "citations": "spine-4"}
PREVIOUS_MECHANICS_RULES = {"extraction": "complete-gdd-1", "anchors": "exact-3"}
CADENCE_RULES = {**PREVIOUS_MECHANICS_RULES, "feedback": "cited-loop-1"}
TRIGGER_RULES = {**CADENCE_RULES, "shared_triggers": "distinct-results-1"}
HAN_RULES = {**TRIGGER_RULES, "identifiers": "han-1"}
ADVISORY_RULES = {**HAN_RULES, "quantity_conflicts": "advisory-1"}
EXCERPT_RULES = {**ADVISORY_RULES, "explicit": "verified-excerpts-1"}
FRAGMENT_RULES = {**EXCERPT_RULES, "fragments": "scoped-1"}
BLOCK_RULES = {**FRAGMENT_RULES, "revision_blocks": "structural-1"}
MECHANICS_RULES = BLOCK_RULES.copy()
_outbox = ContextVar("evidence_outbox", default=None)


def digest(value):
    from .execution_intent import _json
    return sha256(_json(value).encode("utf-8")).hexdigest()


def compatible_mechanics(contract):
    # ADR-0046. Previously accepted claims satisfy the relaxed rules without rewriting their pins.
    return contract == rules("mechanics") or (
        MECHANICS_RULES == BLOCK_RULES and
        contract in (digest(CADENCE_RULES), digest(TRIGGER_RULES), digest(HAN_RULES), digest(ADVISORY_RULES),
                     digest(EXCERPT_RULES),digest(FRAGMENT_RULES)))


def readable_rules(job):
    # ADR-0044. New dispatches require current rules. Old sealed reviews retain their exact payload.
    if job["kind"] == "mechanics" and job["state"] == "completed":
        return compatible_mechanics(job["rule_hash"])
    return job["rule_hash"] == rules(job["kind"]) or (
        job["kind"] == "pillars" and job["state"] == "completed" and
        job["rule_hash"] == digest(PREVIOUS_PILLAR_RULES))


def rules(kind):
    return digest({"layers": LAYER_RULES, "mechanics": MECHANICS_RULES, "pillars": PILLAR_RULES}[kind])


def layer_rules():
    # LED may consume a DBT authority. Its contract includes both parsers.
    return {**LAYER_RULES, "G4": LAYER_RULES["G4"] + "/" + LAYER_RULES["G2"]}


def inputs(documents):
    return digest([(d.name, d.sha256) for d in documents])


@contextmanager
def publications(index, name):
    """Deliver only the notifications collected by this committed SQL transaction."""
    pending = []
    token = _outbox.set(pending)
    try:
        yield
    finally:
        _outbox.reset(token)
    notify = getattr(index, "on_publication", None)
    if notify:
        for entry in pending:
            notify(index, name, *entry)


def _initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS save_evidence (
        workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, event_id TEXT NOT NULL,
        version_id TEXT NOT NULL, source_id TEXT NOT NULL, source_revision INTEGER NOT NULL,
        parent_source TEXT, kind TEXT NOT NULL, input_hash TEXT NOT NULL, rule_hash TEXT NOT NULL,
        executor TEXT NOT NULL, epoch TEXT, subject TEXT,
        state TEXT NOT NULL DEFAULT 'pending', diagnostic TEXT, attempt INTEGER NOT NULL DEFAULT 0,
        operation_id TEXT, task_id TEXT, result_id TEXT, dispatches INTEGER NOT NULL DEFAULT 0,
        last_sent INTEGER NOT NULL DEFAULT 0, last_generation INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(workspace_id,project_id,event_id),
        UNIQUE(workspace_id,project_id,version_id,kind,input_hash,rule_hash))""")


def rows(db, scope, source=None):
    if not gds_sources._present(db, "save_evidence"):
        return []
    sql = "SELECT * FROM save_evidence WHERE workspace_id=? AND project_id=?"
    args = scope
    if source is not None:
        sql += " AND source_id=?"
        args = (*scope, source)
    return [dict(r) for r in db.execute(sql + " ORDER BY rowid", args)]


def register(db, scope, version, source, revision, documents, parent=None):
    from . import operation_access
    fingerprint = inputs(documents)
    events = []
    for kind in ("layers", "mechanics"):
        enqueue(db, scope, version, source, revision, kind, fingerprint, parent, events=events)
    pending = _outbox.get()
    if pending is not None:
        if len(events)==2 and operation_access.browser_action():
            # Keep both durable receipts. Notify once, after commit, in dependency order.
            pending.append((*events[0], (source, events[1][1])))
        else:
            pending.extend(events)


def enqueue(db, scope, version, source, revision, kind, fingerprint, parent=None, *, executor=None, events=None):
    from . import operation_access
    from .projects import DEFAULT_EXECUTOR

    _initialize(db)
    opts = db.execute("SELECT options FROM project WHERE singleton=1").fetchone()[0]
    executor = executor or json.loads(opts).get("executor", DEFAULT_EXECUTOR)
    access = operation_access.participation()
    if access:
        access.check(write=True)
        if access.rounds.workspace_id != scope[0]:
            raise ProjectError("project_changed", "The publication belongs to another workspace.")
    contract = rules(kind)
    event = digest([*scope, version, kind, fingerprint, contract])
    values = (*scope, event, version, source, revision, parent, kind, fingerprint, contract)
    inserted = db.execute("""INSERT INTO save_evidence (
        workspace_id,project_id,event_id,version_id,source_id,source_revision,parent_source,
        kind,input_hash,rule_hash,executor,epoch,subject) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(workspace_id,project_id,event_id) DO NOTHING""",
        (*values, "local" if kind == "layers" else executor,
         access.epoch if access else None, access.subject if access else None))
    observed = db.execute("""SELECT workspace_id,project_id,event_id,version_id,source_id,
        source_revision,parent_source,kind,input_hash,rule_hash FROM save_evidence
        WHERE workspace_id=? AND project_id=? AND event_id=?""", (*scope, event)).fetchone()
    if not observed or tuple(observed) != values:
        raise ProjectError("evidence_unavailable", "Could not verify the saved assessment request.")
    destination = events if events is not None else _outbox.get()
    if inserted.rowcount and destination is not None:
        destination.append((scope[1], event))
    return event


def manual(db, scope, draft, text):
    if draft["native_name"] == "gdd.md":
        version = draft["version_id"]
        source = gds_sources._source_id(scope[1], "generated", version)
        parent = gds_sources._source_id(scope[1], "generated", draft["parent"]["version_id"])
        document = gds_sources.DesignInput("gdd.md", text.encode("utf-8"), "utf-8", text)
        register(db, scope, version, source, draft["base_revision"], [document], parent)


def intake(db, scope, source, base):
    from .artifact_lineage import fixed_member

    if (scope[0] and source["kind"] == "txt" and source["disposition"] == "current"
            and source["revision"] == base + 1 and source["base_revision"] == base):
        key = gds_sources._source_id(scope[1], "intake", source["id"])
        docs = gds_sources.select_design_input(db, scope[1], base + 1, key, scope[0])
        register(db, scope, fixed_member(key, docs[0])["version_id"], key,
                 base + 1, docs, source.get("edit_source_id"))
