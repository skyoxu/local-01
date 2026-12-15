"""Controlled authenticated entrances to one temporary desktop. ADR-0035."""

from concurrent.futures import ThreadPoolExecutor
import json
from threading import Barrier
import unittest
from unittest.mock import patch

from workbench import handoff_confirm, invited, operation_rounds, shared_tests
from workbench.browser import IDENTITY_ROUTE, TICKET_ROUTE
from workbench.instance import HEALTH_ROUTE, PROJECTS_ROUTE
from workbench.invited_tests import GatewayFixture
from workbench.paths import ProjectError
from workbench.tests.test_handoff_prepare import ReviewRequests


class OperatorAccessTests(GatewayFixture, unittest.TestCase):
    prepare = shared_tests.SharedTests.prepare

    def cli(self, method, path, body=None, *, denied=None):
        if not denied:
            return self.desktop.instance.request(method, path, body)
        with self.assertRaises(ProjectError) as failure:
            self.desktop.instance.request(method, path, body)
        self.assertEqual(failure.exception.code, denied)

    def test_private_cache_id_tracks_workspace_subject_without_granting_access(self):
        from workbench import operation_access
        from dataclasses import replace

        def partition(access):
            token = operation_access._current.set(access)
            try:
                return operation_access.status()
            finally:
                operation_access._current.reset(token)

        rounds = self.desktop.rounds
        a = rounds.enter(rounds.epoch)
        tag = partition(a)["storage_id"]
        self.assertRegex(tag, "^[a-f0-9]{64}$")
        self.assertNotIn(tag, (a.subject, a.epoch))
        self.assertNotIn("storage_id", partition(replace(a, subject="e"*64)))
        a.end()
        b = rounds.enter(rounds.epoch, "e"*64)
        self.assertNotEqual(tag, partition(b)["storage_id"])
        b.end()
        self.assertEqual(tag, partition(rounds.enter(rounds.epoch))["storage_id"])

    def test_first_entry_and_release(self):
        remote = self.browser()
        self.cli("GET", HEALTH_ROUTE)
        self.assertIsNone(self.desktop.rounds.operator)
        self.assertEqual(json.loads(self.request(operation_rounds.STATUS, **remote))["role"], "operator")
        first = self.desktop.rounds.operator
        self.assertNotIn(first, (None, operation_rounds.LOCAL))
        self.assertEqual(self.cli("GET", operation_rounds.STATUS)["role"], "operator")
        self.assertEqual(self.cli("POST", PROJECTS_ROUTE, {"name": "Local"})["status"], "created")
        self.assertEqual(self.desktop.rounds.operator, first)
        self.request(operation_rounds.END, body={"action": "end"}, **remote)
        reply = self.request(IDENTITY_ROUTE, 401, **remote)
        self.assertEqual(json.loads(reply)["error"]["code"], "round_ended")
        self.assertEqual(self.cli("GET", operation_rounds.STATUS)["role"], "operator")
        self.assertIsNone(self.desktop.rounds.operator)
        self.assertEqual(json.loads(self.request(operation_rounds.STATUS, **self.browser()))["role"], "operator")
        self.assertEqual(self.desktop.rounds.operator, first)

    def test_silent_remote_timeout_requires_new_pairing_and_keeps_local_editor(self):
        status = operation_rounds.STATUS
        rounds = self.desktop.rounds
        with patch("workbench.operation_rounds.monotonic", return_value=1000) as clock:
            editor = self.browser()
            self.assertEqual(json.loads(self.request(status, **editor))["role"], "operator")
            self.token = self.signed(sub="second")
            viewer = self.browser()
            self.assertEqual(json.loads(self.request(status, **viewer))["role"], "observer")
            clock.return_value += 180
            self.desktop.service_actions()
            self.assertIsNone(rounds.operator)
            self.assertEqual(self.cli("GET", status)["role"], "operator")
            self.assertEqual(json.loads(self.request(status, **viewer))["role"], "observer")
            self.assertIsNone(rounds.operator)
            fresh = self.browser()
            self.assertEqual(json.loads(self.request(status, **fresh))["role"], "operator")
            self.request(PROJECTS_ROUTE, 403, {"name": "Denied"}, **viewer)
            self.token = self.signed()
            self.assertEqual(json.loads(self.request(status, 401, **editor))["error"]["code"], "round_ended")
            self.assertEqual(self.desktop.project_index().scan(), [])

    def test_competing_entrances(self):
        remote = self.browser()
        start = Barrier(2)

        def enter(invited_user):
            start.wait(timeout=3)
            if invited_user:
                return json.loads(self.request(operation_rounds.STATUS, **remote))["role"]
            return self.cli("GET", operation_rounds.STATUS)["role"]

        with ThreadPoolExecutor(2) as threads:
            roles = list(threads.map(enter, [False, True]))
        self.assertEqual(roles, ["operator", "operator"])
        self.assertNotIn(self.desktop.rounds.operator, (None, operation_rounds.LOCAL))
        self.assertNotIn("local", json.loads(self.request(operation_rounds.STATUS, **remote)))
        self.assertEqual(self.desktop.project_index().scan(), [])

    def test_self_asserted_signer_rejected_all_entrances(self):
        remote = self.browser()
        body = {"confirmed": True, "creator": "owner"}
        with patch.object(handoff_confirm, "_current_review") as review:
            error = json.loads(self.request(handoff_confirm.ROUTE, 400, body, **remote))
            self.assertEqual(error["error"]["code"], "invalid_request")
            self.cli("POST", handoff_confirm.ROUTE, body, denied="owner_unverified")
            self.request(operation_rounds.END, body={"action": "end"}, **remote)
            self.cli("POST", handoff_confirm.ROUTE, body, denied="owner_unverified")
            review.assert_not_called()

    def test_missing_forwarding_or_legacy_pairing_fails_closed(self):
        self.cli("POST", TICKET_ROUTE, denied="invalid_request")
        self.cli("POST", TICKET_ROUTE, {}, denied="access_expired")
        remote = self.browser()
        original = invited.exchange

        def drop(instance, method, path, headers, body=None):
            headers.pop(invited.PROOF, None)
            return original(instance, method, path, headers, body)

        with patch.object(invited, "exchange", drop):
            for path, body in ((PROJECTS_ROUTE, None), (PROJECTS_ROUTE, {"name": "Denied"})):
                error = json.loads(self.request(path, 401, body, **remote))
                self.assertEqual(error["error"]["code"], "access_expired")
                self.assertNotIn("projects", error)
        self.assertIsNone(self.desktop.rounds.operator)
        self.assertEqual(self.desktop.project_index().scan(), [])

    def test_observer_reads_sent_messages_without_drafts_mutation_or_recovery(self):
        from hashlib import sha256
        from threading import Event
        from workbench import artifact_catalog, execution, project_chat
        from workbench.instance import OPEN_ROUTE
        from workbench.projects import DATABASE
        from workbench.tests.artifact_catalog_edge import until

        waiting, complete = Event(), Event()
        calls = []

        def adapter(work, directory):
            work.transition("session_ready", session_id="not-public")
            work.before_send(running=True)
            calls.append(work.prompt)
            work.reply_delta("private streaming text")
            waiting.set()
            complete.wait(5)
            return {"text": "Published answer"}

        self.desktop.execution.adapters["opencode"] = adapter
        created = self.cli("POST", PROJECTS_ROUTE, {"name": "Boat"})["project"]
        scope = dict(name="Boat", project_id=created["id"])
        self.desktop.rounds.enter(self.desktop.rounds.epoch, "a"*64)
        remote = self.browser()
        root = json.loads(self.request(PROJECTS_ROUTE, **remote))["root_id"]
        database = self.workspace.path / "gdd-projects" / "Boat" / DATABASE
        empty = database.read_bytes()
        selection = dict(**scope, root_id=root)
        self.request(OPEN_ROUTE, body=selection, **remote)
        for route in (execution.EVENTS_ROUTE, project_chat.HISTORY_ROUTE, artifact_catalog.LIST_ROUTE):
            self.request(route, body=scope, **remote)
        self.assertEqual(empty, database.read_bytes())
        bare = database.parent.parent / "Bare"
        bare.mkdir()
        (bare / "gdd.md").write_text("# Unopened", encoding="utf-8")
        self.request(OPEN_ROUTE, 400, dict(name="Bare", project_id=None, root_id=root), **remote)
        self.assertFalse((bare / DATABASE).exists())
        self.cli("POST", project_chat.SEND_ROUTE, dict(**scope, operation_id="once", thread_id=None,
                                                        main=True, text="Published question", base_revision=0))
        try:
            self.assertTrue(waiting.wait(3))
            before = sha256(database.read_bytes()).hexdigest()
            with patch.object(execution.ExecutionStore, "_reconcile", side_effect=AssertionError("reconcile")):
                history = self.request(project_chat.HISTORY_ROUTE, body=scope, **remote)
                self.assertIn(b"Published question", history)
                self.assertNotIn(b"private streaming text", history)
                self.assertNotIn(b"not-public", history)
                progress = self.request(execution.EVENTS_ROUTE, body=scope, **remote)
                self.assertIn(b"running", progress)
                self.assertNotIn(b"session_id", progress)
                self.assertEqual(before, sha256(database.read_bytes()).hexdigest())
        finally:
            complete.set()
        until(lambda: b"Published answer" in self.request(project_chat.HISTORY_ROUTE, body=scope, **remote))
        self.assertEqual(calls, ["Published question"])
        self.request(project_chat.HISTORY_ROUTE, 409, dict(scope, thread_id="f" * 32, project_id="other"), **remote)

    def test_standalone_child_in_read_only_progress(self):
        from workbench.execution import EVENTS_ROUTE
        from workbench.projects import DATABASE
        from workbench.tests.operation_edge import seed_standalone

        index = self.desktop.project_index()
        project = index.create("Independent")["project"]
        other = index.create("Other")["project"]
        scope = dict(name=project["name"], project_id=project["id"])
        calls = []
        parent, attachment = seed_standalone(self.desktop, scope, calls)
        database = index.workspace / scope["name"] / DATABASE
        before = database.read_bytes()
        self.desktop.rounds.enter(self.desktop.rounds.epoch, "a"*64)
        remote = self.browser()
        result = json.loads(self.request(EVENTS_ROUTE, body=scope, **remote))
        activities = [item for item in result["tasks"] if "activity" in item]
        self.assertCountEqual([item["activity"]["workflow_id"] for item in activities],
                              ["gds-create-game-brief", "gds-gdd"])
        task, = [item for item in activities if item["activity"]["workflow_id"] == "gds-gdd"]
        self.assertEqual(task["activity"]["question"], "Choose a mode.")
        message, = task["discussion"]
        self.assertEqual((message["text"], message["reply"]), ("Standalone discussion", "Standalone reply"))
        self.assertEqual(message["attachment"], {"filename": "separate.txt", "byte_count": 13})
        for private in ("private-", "Hidden sample", "Private bootstrap", "independent-message",
                        attachment["content_base64"], parent, "session_id", "directory", "operation_id"):
            self.assertNotIn(private, str(result))
        self.assertEqual(database.read_bytes(), before)
        self.request(EVENTS_ROUTE, 409, dict(scope, project_id=other["id"]), **remote)
        index.remove_from_workbench(scope["name"], index._directory_id(database.parent))
        denied = self.request(EVENTS_ROUTE, 404, scope, **remote)
        self.assertEqual(json.loads(denied)["error"]["code"], "project_removed")
        self.assertEqual(calls, ["independent", "independent-chat"])

    def test_all_non_observation_routes_rejected_without_side_effects(self):
        from workbench import observations, service
        from workbench.projects import DATABASE

        project = self.cli("POST", PROJECTS_ROUTE, {"name": "Guard"})["project"]
        database = self.workspace.path / "gdd-projects" / "Guard" / DATABASE
        original = database.read_bytes()
        self.desktop.rounds.enter(self.desktop.rounds.epoch, "a"*64)
        remote = self.browser()
        self.assertEqual(json.loads(self.request(operation_rounds.STATUS, **remote))["role"], "observer")
        reads = {("GET", path) for path in (PROJECTS_ROUTE, IDENTITY_ROUTE, operation_rounds.STATUS)}
        reads.update(("POST", path) for path in observations.ROUTES)
        from workbench import delivery_owner, handoff_export
        reads.update(("POST", path) for path in delivery_owner.ROUTES | {handoff_export.ROUTE})
        rejected = []
        with patch.object(self.desktop.execution, "dispatch") as dispatch, patch.object(
                self.desktop.execution.login, "status") as probe:
            for method, path in sorted(service._BROWSER_ROUTES - reads):
                with self.subTest(route=path):
                    body = {"project_id": project["id"], "name": "Guard", "role": "operator"} if method == "POST" else None
                    if (method, path) not in self.gateway.routes:
                        self.request(path, 404, body, **remote)
                    else:
                        response = self.request(path, 403, body, **remote)
                        self.assertEqual(json.loads(response)["error"]["code"], "observer_only")
                    rejected.append(path)
            dispatch.assert_not_called()
            probe.assert_not_called()
        self.assertEqual(len(rejected), len(service._BROWSER_ROUTES - reads))
        self.assertEqual(database.read_bytes(), original)

    def test_local_login_command_does_not_displace_remote_operator(self):
        from types import SimpleNamespace
        from workbench import execution_cli, opencode_research_login as login

        remote = self.browser()
        self.request(IDENTITY_ROUTE, **remote)
        with patch.object(login, "open_workspace_login") as workspace, patch.object(login, "open_login") as task:
            first = self.desktop.rounds.operator
            self.assertNotIn(first, (None, operation_rounds.LOCAL))
            for path in (login.ROUTE, login.CHAT_ROUTE, login.WORKSPACE_ROUTE):
                self.assertNotIn(("POST", path), self.gateway.routes)
            execution_cli.run_execution_command(self.desktop.instance, SimpleNamespace(command=login.WORKSPACE_COMMAND), {})
            workspace.assert_called_once()
            task.assert_not_called()
            self.assertEqual(self.desktop.rounds.operator, first)
            command = workspace.call_args.args[0]
            self.assertEqual((command.workspace_id, command.epoch), (self.workspace.id, self.desktop.rounds.epoch))

    def test_creation_losing_access_never_publishes_or_changes_existing_projects(self):
        from workbench import operation_access
        from workbench.projects import DATABASE

        index = self.desktop.project_index()
        prior = index.create("Existing")["project"]
        root = index.workspace
        (root / "Empty").mkdir()
        (root / "Legacy").mkdir()
        (root / "Legacy" / "gdd.md").write_bytes(b"Preserve")
        (root / "Interrupted").mkdir()
        (root / "Interrupted" / DATABASE).touch()
        before = index.scan(visible_only=True)

        def files():
            return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

        originals = files()
        remote = self.browser()
        binding = json.loads(self.request(PROJECTS_ROUTE, **remote))["root_id"]
        with patch.object(operation_access, "before_sql_commit",
                          side_effect=ProjectError("access_expired", "Revoked before publication.")):
            for name in ("Absent", "Empty", "Legacy", "Existing", "Interrupted"):
                with self.subTest(name=name):
                    body = dict(name=name, root_id=binding, project_id=None, skip_research=True)
                    reply = self.request(PROJECTS_ROUTE, 401, body, **remote)
                    self.assertEqual(json.loads(reply)["error"]["code"], "access_expired")
                    self.assertEqual(index.scan(visible_only=True), before)
                    self.assertEqual(files(), originals)
        self.assertEqual(index.open("Existing")["project"]["id"], prior["id"])
        self.assertEqual(index.create("Absent")["status"], "created")
        self.assertEqual(index.create("Empty")["status"], "initialized")
        self.assertEqual(index.open("Legacy")["status"], "recovered")

    def test_revocation_after_staging_blocks_first_visible_change(self):
        from workbench import operation_access

        remote = self.browser()
        root = json.loads(self.request(PROJECTS_ROUTE, **remote))["root_id"]
        original = operation_access.before_sql_commit

        def withdraw():
            original()
            self.gateway.sharing.close()

        body = dict(name="NeverVisible", root_id=root, project_id=None)
        with patch.object(operation_access, "before_sql_commit", side_effect=withdraw):
            response = self.request(PROJECTS_ROUTE, 401, body, **remote)
        self.assertEqual(json.loads(response)["error"]["code"], "access_expired")
        self.assertEqual(list(self.desktop.project_index().workspace.iterdir()), [])

    def test_same_name_winner_survives_late_publication(self):
        from workbench import operation_access

        index = self.desktop.project_index()
        results = []

        def compete():
            with patch.object(operation_access, "before_sql_commit", return_value=None):
                results.append(index.create("Same", skip_research=True)["project"])

        with patch.object(operation_access, "before_sql_commit", side_effect=lambda: None if results else compete()):
            late = index.create("same", start_research=True)
        self.assertEqual(late["status"], "exists")
        self.assertEqual(late["project"], results[0])
        self.assertEqual(index.open("Same")["project"], results[0])

    def test_gateway_closure_inside_transaction_rolls_back_before_commit(self):
        from workbench import navigation, service
        from workbench.projects import DATABASE

        created = self.cli("POST", PROJECTS_ROUTE, {"name": "Clock"})["project"]
        self.cli("POST", operation_rounds.END, {"action": "end"})
        remote = self.browser()
        root = json.loads(self.request(PROJECTS_ROUTE, **remote))["root_id"]
        database = self.workspace.path / "gdd-projects" / "Clock" / DATABASE
        before = database.read_bytes()
        transaction = service.ProjectIndex.project_transaction
        from contextlib import contextmanager

        @contextmanager
        def withdraw(index, *args, **kwargs):
            with transaction(index, *args, **kwargs) as state:
                yield state
                self.gateway.sharing.close()

        body = dict(name="Clock", project_id=created["id"], root_id=root, action="rename",
                    thread_id=None, value="Forbidden")
        with patch.object(service.ProjectIndex, "project_transaction", withdraw):
            response = self.request(navigation.ROUTE, 401, body, **remote)
            self.assertEqual(json.loads(response)["error"]["code"], "access_expired")
        self.assertEqual(database.read_bytes(), before)
        reserved = self.desktop.rounds.operator
        self.assertNotIn(reserved, (None, operation_rounds.LOCAL))
        self.assertEqual(self.cli("GET", operation_rounds.STATUS)["role"], "operator")
        self.assertEqual(self.desktop.rounds.operator, reserved)


class PreparedDenials(ReviewRequests, unittest.TestCase):
    def test_legacy_route_cannot_create_a_new_h1_for_any_participant(self):
        from workbench.tests.delivery_gateway import session
        from workbench.projects import DATABASE

        from workbench.tests.historical_handoff import preparation
        review, _ = self.seen_review()
        prepared = preparation(self.index, self.prepare_body(review))
        self.assertEqual(prepared["status"], "prepared")
        self.instance.request("POST", operation_rounds.END, {"action": "end"})
        database = self.project / DATABASE
        baseline = database.read_bytes()
        remote, guest = session(self)
        owner_token = remote.token
        remote.token = remote.signed(email=guest, sub="tester")
        tester = remote.browser()
        self.assertEqual(json.loads(remote.request(operation_rounds.STATUS, **tester))["role"], "operator")
        body = dict(name=self.opened["name"], project_id=self.opened["id"],
                    preparation_id=prepared["preparation_id"], review_id=prepared["review_id"],
                    base_revision=prepared["project_revision"], operation_id="forbidden", confirmed=True)
        reply = remote.request(handoff_confirm.ROUTE, 400, body, **tester)
        self.assertEqual(json.loads(reply)["error"]["code"], "delivery_preflight_required")
        remote.token = owner_token
        owner = remote.browser()
        self.assertEqual(json.loads(remote.request(operation_rounds.STATUS, **owner))["role"], "observer")
        reply = remote.request(handoff_confirm.ROUTE, 403, body, **owner)
        self.assertEqual(json.loads(reply)["error"]["code"], "observer_only")
        for release in (False, True):
            if release:
                remote.token = remote.signed(email=guest, sub="tester")
                remote.request(operation_rounds.END, body={"action": "end"}, **tester)
            status, reply = self.send(handoff_confirm.ROUTE, json.dumps(body), headers=self.pair())
            self.assertEqual((status, json.loads(reply)["error"]["code"]), (400, "delivery_preflight_required"))
            with self.assertRaises(ProjectError) as failure:
                self.instance.request("POST", handoff_confirm.ROUTE, body)
            self.assertEqual(failure.exception.code, "owner_unverified")
        self.assertEqual(database.read_bytes(), baseline)
        self.assertFalse(self.table_exists("handoff_confirmation"))
