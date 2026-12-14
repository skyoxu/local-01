"""Create execution and feature tables inside the scoped transaction (AD-1, AD-3)."""

from . import gds_execution_state as gds_state
from . import execution_choice, execution_results, execution_runs, mechanics_state, pillars_decisions, pillars_state
from . import opencode_receipts, session_replacement


def initialize(connection) -> None:
    gds_state.initialize(connection)
    execution_choice.initialize(connection)
    execution_runs.initialize(connection)
    execution_results.initialize(connection)
    opencode_receipts.initialize(connection)
    session_replacement.initialize(connection)
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_task (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, task_id TEXT NOT NULL,
           role TEXT NOT NULL, base_revision INTEGER NOT NULL, executor TEXT NOT NULL, directory TEXT NOT NULL,
           status TEXT NOT NULL, diagnostic TEXT, session_id TEXT, operation_id TEXT NOT NULL,
           updated_utc TEXT NOT NULL, worker_id TEXT NOT NULL,
           PRIMARY KEY (workspace_id, project_id, task_id))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_attempt (
           workspace_id TEXT NOT NULL, project_id TEXT NOT NULL, operation_id TEXT NOT NULL,
           task_id TEXT NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY (workspace_id, project_id, operation_id))"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_event (
           cursor INTEGER PRIMARY KEY AUTOINCREMENT, workspace_id TEXT NOT NULL,
           project_id TEXT NOT NULL, task_id TEXT NOT NULL, task TEXT NOT NULL)"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS executor_parent_result (
           sequence INTEGER PRIMARY KEY AUTOINCREMENT, workspace_id TEXT NOT NULL, project_id TEXT NOT NULL,
           task_id TEXT NOT NULL, result_id TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)"""
    )
    connection.execute(
        """CREATE INDEX IF NOT EXISTS executor_event_scope ON executor_event (workspace_id, project_id, cursor)"""
    )
    connection.execute(
        """CREATE INDEX IF NOT EXISTS executor_event_task ON executor_event (workspace_id, project_id, task_id, cursor)"""
    )
    mechanics_state.initialize(connection)
    pillars_state.initialize(connection)
    pillars_decisions.initialize(connection)
