"""Workspace discovery and per-project transactions (ADR-0011, AD-1)."""

from __future__ import annotations

from contextlib import ExitStack, closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import stat
from uuid import UUID, uuid4, uuid5

from . import interviews, mechanics_revisions, project_options, save_evidence
from .gds_sources import capture_recovered, list_design_inputs
from .intake import MAX_INPUT_BYTES, IntakeSubmission, decode_design_text, list_sources, store_source
from .project_creation import CreationRace, initial_database
from .paths import ProjectError, attributes, pin_directory, pin_project_file, plain_file, validate_name, workspace_path

DATABASE = ".local01.sqlite3"
_REMOVED_FROM_WORKBENCH = ".local01-removed"
_GDD_FILES = ("gdd.md", "gdd.txt")
EXECUTORS = ("opencode", "codex")
DEFAULT_EXECUTOR = EXECUTORS[0]
_DEFAULT_OPTIONS = {"research": "undecided", "narrative": "undecided", "interview_enabled": False}


@contextmanager
def _io_errors(path: Path):
    try:
        yield
    except (OSError, sqlite3.Error, ValueError) as error:
        error_path = getattr(error, "filename", None)
        raise ProjectError(
            "project_io", "Could not access project data. Check the path and permissions, then retry.",
            Path(error_path) if error_path else path,
        ) from error


class ProjectIndex:
    """Access projects under one selected local Windows directory."""
    def __init__(self, workspace: os.PathLike[str] | str, workspace_id: str | None = None):
        self.workspace = workspace_path(workspace)
        self.workspace_id = workspace_id

    @contextmanager
    def _root(self, *, create: bool = False):
        with ExitStack() as stack, _io_errors(self.workspace):
            root = self.workspace
            # Anchor each existing component before inspecting the component below it.
            for path in (*reversed(root.parents), root):
                if attributes(path) is None:
                    if path.parent == path:
                        raise ProjectError("invalid_workspace", "The workspace drive is unavailable.", path)
                    if path == root and create:
                        from .operation_access import check_write
                        check_write()
                        path.mkdir(exist_ok=True)
                    elif create:
                        raise ProjectError("invalid_workspace", "Create the workspace parent and retry.", path)
                    else:
                        yield canonical.joinpath(*root.relative_to(path.parent).parts), False
                        return
                canonical = stack.enter_context(pin_directory(path))
            yield canonical, True

    def canonical_workspace(self) -> Path:
        """Return the canonical identity even when the selected root is absent."""
        with self._root() as (root, _):
            return root

    def scan(self, *, visible_only: bool = False) -> list[dict]:
        with self._root() as (root, exists):
            if not exists:
                return []
            projects = []
            with os.scandir(root) as children:
                for child in children:
                    path = Path(child.path)
                    try:
                        validate_name(child.name)
                        info = attributes(path)
                    except ProjectError as error:
                        if error.code in {"invalid_name", "unsafe_path"}:
                            continue
                        raise
                    if info is not None and stat.S_ISDIR(info.st_mode):
                        directory_id = None
                        try:
                            with _io_errors(path), pin_directory(path) as project:
                                if visible_only:
                                    if self._removed_from_workbench(project):
                                        continue
                                    directory_id = self._directory_id(project)
                                summary = self._summary(project)
                        except ProjectError as error:
                            summary = {
                                "name": child.name, "status": "unavailable", "design_source": None,
                                "actions": ["rescan"], "error": {"code": error.code, "message": "Project data unavailable." if visible_only else str(error)},
                            }
                        if directory_id is not None:
                            summary["directory_id"] = directory_id
                        projects.append(summary)
            return sorted(projects, key=lambda project: (project["name"].casefold(), project["name"]))

    def create(self, name: str, *, skip_research: bool = False, start_research: bool = False,
               visible_only: bool = False) -> dict:
        if skip_research and start_research:
            raise ProjectError("invalid_option", "Choose whether to start or skip research.")
        research_action = "start" if start_research else "skip" if skip_research else None
        return self._select(name, create=True, research_action=research_action, visible_only=visible_only)

    def open(self, name: str, *, expected_id: str | None = None, visible_only: bool = False) -> dict:
        return self._select(name, create=False, expected_id=expected_id, visible_only=visible_only)

    def remove_from_workbench(self, name: str, directory_id: str) -> dict:
        """Hide the selected directory from browser discovery without changing its project data."""
        with self._project(name) as (project, _):
            if self._directory_id(project) != directory_id:
                raise ProjectError("project_changed", "The project directory changed. Rescan and select it again.")
            marker = project / _REMOVED_FROM_WORKBENCH
            from .operation_access import check_write
            check_write()
            try:
                marker.touch(exist_ok=False)
            except FileExistsError:
                if not self._removed_from_workbench(project):
                    raise
        return {"status": "removed"}

    @staticmethod
    def _removed_from_workbench(project: Path) -> bool:
        return plain_file(project / _REMOVED_FROM_WORKBENCH, single_link=True)

    @staticmethod
    def _directory_id(project: Path) -> str:
        info = project.stat()
        return f"{info.st_dev:x}:{info.st_ino:x}"

    @contextmanager
    def project_transaction(self, name: str, project_id: str, *, include_path=False):
        """Pin an initialized project and check the caller's observed identity inside its transaction."""
        with self._project_state(name) as (connection, row, project):
            if self._identity(project, row["id"]) != project_id:
                raise ProjectError("project_changed", "Reopen the project before changing its state.")
            yield (connection, row, project) if include_path else (connection, row)

    @contextmanager
    def project_observation(self, name: str, project_id: str | None = None):
        """Look up an initialized project in a read-only transaction without opening or initializing it."""
        with self._project_state(name, read_only=True) as (connection, row, project):
            identity = self._identity(project, row["id"])
            if project_id is not None and identity != project_id:
                raise ProjectError("project_changed", "Select the project again before reviewing its design.")
            yield connection, row, project, identity

    @contextmanager
    def _project_state(self, name: str, *, read_only=False):
        uninitialized = ("Initialize the project before reviewing its design." if read_only
                         else "Initialize the project before changing its state.")
        with self._project(name) as (project, _):
            database = project / DATABASE
            if not plain_file(database, single_link=True):
                raise ProjectError("project_uninitialized", uninitialized)
            with self._transaction(database, read_only=read_only) as connection:
                table = not read_only or connection.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='project'",
                ).fetchone()
                row = table and connection.execute("SELECT * FROM project WHERE singleton=1").fetchone()
                if row is None:
                    raise ProjectError("project_uninitialized", uninitialized)
                yield connection, row, project

    def set_executor(self, name: str, project_id: str, executor: str) -> dict:
        if executor not in EXECUTORS:
            raise ProjectError("invalid_executor", "Choose OpenCode or Codex.")
        with self.project_transaction(name, project_id) as (connection, row):
            options = json.loads(row["options"])
            if options.get("executor") != executor:
                options["executor"] = executor
                connection.execute("UPDATE project SET options=? WHERE singleton=1", (json.dumps(options),))
        return {"project_id": project_id, "executor": executor}

    def submit_intake(self, name: str, project_id: str, submission: IntakeSubmission,
                      *, include_design_inputs: bool = False) -> dict:
        if submission.thread_id is not None:
            from .working_versions import revise_txt
            return revise_txt(self, name, project_id, submission)
        with self._project(name) as (project, _):
            database = project / DATABASE
            if not plain_file(database, single_link=True):
                raise ProjectError("project_uninitialized", "Initialize the project before submitting input.")
            with self._transaction(database) as connection:
                row = connection.execute(
                    "SELECT id, revision, design_source FROM project WHERE singleton=1"
                ).fetchone()
                if row is None:
                    raise ProjectError("project_uninitialized", "Initialize the project before submitting input.")
                if self._identity(project, row["id"]) != project_id:
                    raise ProjectError("project_changed", "Reopen the project before submitting input.")
                revision = row["revision"]
                if not int(row["design_source"] is not None) <= submission.base_revision <= revision:
                    raise ProjectError("invalid_revision", "Open the project and check its available revisions.")
                capture_recovered(connection, project, row["design_source"], revision)
                scope = (self.workspace_id, project_id)
                previous = None

                def validate_edit():
                    from .artifact_lineage import edit_manifest

                    nonlocal previous
                    if any(item.get("thread_id") and item["id"] == submission.edit_source_id
                           for item in list_design_inputs(connection, project_id, self.workspace_id)):
                        raise ProjectError("gdd_edit_source_mismatch", "Name the owning conversation.")
                    previous = mechanics_revisions.predecessor(connection, scope, submission.base_revision,
                                                              submission.edit_source_id)
                    return edit_manifest(connection, scope, previous)

                validate = validate_edit if submission.edit_source_id is not None else None
                source = store_source(connection, revision, submission, validate=validate)
                if (previous is not None and source["disposition"] == "current"
                        and source["base_revision"] == revision and source["revision"] == revision + 1):
                    from .rule_checks import reconcile_edit

                    mechanics_revisions.reconcile(connection, scope, previous, source["revision"])
                    # The service carries lineage from its single post-commit assessment.
                    from .operation_access import participation
                    if not getattr(self, "on_publication", None) or not participation():
                        reconcile_edit(connection, scope, project, previous, source["revision"])
                save_evidence.intake(connection, scope, source, revision)
                result = {"status": source["disposition"], "project_id": project_id,
                          "revision": source["revision"], "source": source}
                if include_design_inputs:
                    result["design_inputs"] = list_design_inputs(connection, project_id, self.workspace_id)
                    result["design_inputs_complete"] = True
        return result

    def _select(self, name: str, *, create: bool, expected_id: str | None = None,
                research_action: str | None = None, visible_only: bool = False) -> dict:
        # A competing directory and its database can each win once.
        for attempt in range(3):
            try:
                return self._select_once(name, create, expected_id, research_action, visible_only)
            except CreationRace:
                if attempt == 2:
                    raise ProjectError("project_changed", "Rescan the project before opening it.") from None

    def _select_once(self, name, create, expected_id, research_action, visible_only):
        with self._project(name, create=create) as (project, created):
            if not created and visible_only and self._removed_from_workbench(project):
                raise ProjectError("project_removed", "This project was removed from the workbench.")
            summary = {"status": "new", "design_source": None} if created else self._summary(project)
            status = summary["status"]
            if status == "needs_initialization" and not create and expected_id is None:
                return {"status": status, "project": summary}
            initialized, detail = self._load_or_initialize(
                project, summary["design_source"], expected_id, research_action=research_action, missing=created,
            )
            if initialized and status == "recoverable":
                outcome = "recovered"
            elif initialized and create:
                outcome = "created" if created else "initialized"
            else:
                outcome = "exists" if create else "opened"
            if detail["design_source"] is not None:
                detail["design_preview"] = self._design_preview(project, detail["design_source"])
            return {"status": outcome, "project": detail}

    @staticmethod
    def _design_preview(project: Path, source: str) -> dict:
        if source not in _GDD_FILES:
            return {"status": "unavailable"}
        try:
            with pin_project_file(project / source) as pinned, pinned.open("rb") as stream:
                original = stream.read(MAX_INPUT_BYTES + 1)
            if len(original) > MAX_INPUT_BYTES:
                return {"status": "too_large"}
            text, encoding = decode_design_text(original)
        except (OSError, ProjectError, UnicodeError):
            return {"status": "unavailable"}
        return {"status": "ready", "text": text, "encoding": encoding}

    @contextmanager
    def _project(self, name: str, *, create: bool = False):
        validate_name(name)
        with self._root(create=create) as (root, exists):
            if not exists:
                raise ProjectError("unknown_project", "The project does not exist.", self.workspace / name)
            path = root / name
            with _io_errors(path):
                if attributes(path) is None:
                    if create:
                        # Only the root is pinned. Do not inspect this path until publication.
                        yield path, True
                        return
                    raise ProjectError("unknown_project", "The project does not exist.", path)
                with pin_directory(path) as project:
                    yield project, False

    @staticmethod
    def _summary(project: Path) -> dict:
        source = next((name for name in _GDD_FILES if plain_file(project / name, single_link=True)), None)
        state = ProjectIndex._committed_state(project / DATABASE)
        if state is True:
            status = "ready"
        elif state is False or source:
            status = "recoverable"
        else:
            status = "needs_initialization"
        actions = {"needs_initialization": ["initialize"], "recoverable": ["open"], "ready": ["open"]}
        return {
            "name": project.name, "status": status,
            "design_source": source, "actions": actions[status],
        }

    @staticmethod
    def _committed_state(database: Path) -> bool | None:
        if not plain_file(database, single_link=True):
            return None
        sidecars = {
            suffix: plain_file(database.with_name(database.name + suffix), single_link=True)
            for suffix in ("-journal", "-wal", "-shm")
        }
        if sidecars["-journal"] or database.stat().st_size == 0:
            return False
        with _io_errors(database), pin_project_file(database) as pinned:
            # Immutable read-only access avoids journal recovery or file creation during a scan.
            with closing(sqlite3.connect(pinned.as_uri() + "?mode=ro&immutable=1", uri=True)) as connection:
                table = connection.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='project'"
                ).fetchone()
                return bool(table and connection.execute("SELECT 1 FROM project WHERE singleton=1").fetchone())

    @contextmanager
    def _transaction(self, database: Path, *, read_only=False):
        for suffix in ("-journal", "-wal", "-shm"):
            plain_file(database.with_name(database.name + suffix), single_link=True)
        with pin_project_file(database) as pinned:
            uri = pinned.as_uri() + ("?mode=ro" if read_only else "?mode=rw")
            isolation_level = None if read_only else "IMMEDIATE"
            with closing(sqlite3.connect(uri, uri=True, timeout=5, isolation_level=isolation_level)) as connection:
                connection.row_factory = sqlite3.Row
                with save_evidence.publications(self, database.parent.name), connection:
                    connection.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
                    yield connection
                    if not read_only:
                        # ADR-0035. A signed grant can expire or be revoked during a transaction.
                        from .operation_access import before_sql_commit
                        before_sql_commit()

    @staticmethod
    def _identity(project: Path, seed: str) -> str:
        # A copied database carries the same seed. Scope its identity to its canonical directory.
        return str(uuid5(UUID(seed), os.path.normcase(project)))

    def _load_or_initialize(self, project: Path, source: str | None, expected_id: str | None,
                            *, research_action: str | None, missing: bool) -> tuple[bool, dict]:
        database = project / DATABASE
        changed = "The saved project is no longer at this location. Open the project you want to use."
        existing = not missing and plain_file(database, single_link=True)
        if not existing and expected_id is not None:
            raise ProjectError("project_changed", changed)
        transaction = self._transaction(database) if existing else initial_database(database, missing, self._transaction)
        with transaction as connection:
            if expected_id is not None:
                table = connection.execute(
                    "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='project'"
                ).fetchone()
                record = table and connection.execute("SELECT id FROM project WHERE singleton=1").fetchone()
                if record is None or ProjectIndex._identity(project, record["id"]) != expected_id:
                    raise ProjectError("project_changed", changed)
            connection.execute(
                """CREATE TABLE IF NOT EXISTS project (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    id TEXT NOT NULL UNIQUE,
                    revision INTEGER NOT NULL CHECK (revision >= 0),
                    design_source TEXT,
                    created_utc TEXT NOT NULL,
                    options TEXT NOT NULL,
                    messages TEXT NOT NULL
                )"""
            )
            initialized = connection.execute(
                "INSERT OR IGNORE INTO project VALUES (1, ?, ?, ?, ?, ?, ?)",
                (str(uuid4()), int(source is not None), source,
                 datetime.now(timezone.utc).isoformat(), json.dumps(_DEFAULT_OPTIONS), "[]"),
            ).rowcount == 1
            row = connection.execute("SELECT * FROM project WHERE singleton=1").fetchone()
            project_id = ProjectIndex._identity(project, row["id"])
            scope = (self.workspace_id, project_id)
            if initialized and research_action is not None:
                project_options.decide(connection, row, scope, "research", research_action, uuid4().hex, 0)
                row = connection.execute("SELECT * FROM project WHERE singleton=1").fetchone()
            option_state = project_options.view(connection, row, scope)
            capture_recovered(connection, project, row["design_source"], row["revision"])
            design_inputs = list_design_inputs(connection, project_id, self.workspace_id)
            interview = interviews.latest(connection, (self.workspace_id or "", project_id))
            options = {"executor": DEFAULT_EXECUTOR, **json.loads(row["options"])}
            if interview is not None:
                options["interview_enabled"] = interview["status"] in interviews.OPEN
            sources = list_sources(connection)
        return initialized, {
            "id": project_id, "name": project.name, "status": "ready",
            "revision": row["revision"], "design_source": row["design_source"], "created_utc": row["created_utc"],
            "options": options,
            "option_state": option_state, "messages": json.loads(row["messages"]), "actions": ["open"],
            "sources": sources, "design_inputs": design_inputs, "design_inputs_complete": True,
        }
