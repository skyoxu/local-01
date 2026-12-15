"""Explicitly repeat an interrupted pre-prompt public search (AD-8, ADR-0033)."""

from contextlib import ExitStack
import json
from pathlib import Path
import sqlite3

from . import execution_choice, execution_results, execution_runs, gds_execution_state, gds_stage_sequence
from ._private_state import task_directory
from .gds_research import RESEARCH_ID
from .opencode_research import PROVIDER
from .paths import ProjectError, attributes


def allowed(store, connection, project, row):
    if (row["status"] != "paused" or row["diagnostic"] != "outcome_unknown"
            or row["executor"] != "opencode" or row["role"] != "design-child" or not row["session_id"]
            or row["base_revision"] != project["revision"]):
        return False
    try:
        run = execution_runs.read(connection, store.scope, row)
        if (not run or not run["uncertain"] or execution_runs.blocked(run)
                or execution_runs.observe_process(run) != "ended"):
            return False
        workflow = gds_execution_state.read(connection, store.scope, row["task_id"])
        if not workflow or workflow["workflow_id"] != RESEARCH_ID:
            return False
        execution_choice.require_current(connection, store.scope, project, row, RESEARCH_ID)
        checkpoint = json.loads(workflow["checkpoint"])
        phase = gds_stage_sequence.current_step(RESEARCH_ID, checkpoint)
        if (phase != checkpoint["step"] or not checkpoint.get("confirmed_topic")
                or not checkpoint.get("approved_sections") or not run["prompt"]
                or checkpoint.get("pending_reply") != run["prompt"]
                or checkpoint.get("revision_feedback") or checkpoint.get("reviewed_document")):
            return False

        # OpenCode durably prepares the intent before sending any model request.
        # A search may have run. Neither a prompt nor a result may be outstanding.
        identity = (*store.scope, row["task_id"], row["operation_id"], run["generation"])
        for table in ("opencode_intent", "opencode_ack", "executor_result_write", "executor_result_review"):
            if connection.execute(
                f"""SELECT 1 FROM {table} WHERE workspace_id=? AND project_id=? AND task_id=?
                    AND operation_id=? AND generation=?""", identity,
            ).fetchone():
                return False
        directory = store.private_root / "tasks" / row["task_id"]
        if Path(row["directory"]) != directory:
            return False
        key = execution_results.artifact_key(row["operation_id"], run["generation"])
        with ExitStack() as locked:
            pinned = locked.enter_context(task_directory(store.private_root, directory, create=False))
            if attributes(pinned / (key + ".result.json")) is not None:
                return False
            original = execution_results._read_bytes(pinned / (key + ".input.txt"), 8192, locked)
            marker = execution_results._read_bytes(pinned / (key + ".research-query.json"), 512, locked)
            return (original == run["prompt"].encode("utf-8") and marker is not None and len(marker) <= 512
                    and json.loads(marker) == {"provider": PROVIDER, "phase": phase.rsplit("/", 1)[-1],
                                               "dispatch": "intent_recorded", "guard": "before_send"})
    except (ProjectError, OSError, ValueError, TypeError, KeyError, IndexError, sqlite3.Error):
        return False
