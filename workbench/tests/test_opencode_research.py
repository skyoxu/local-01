"""Check OpenCode public-source evidence against its authorized scope (AD-4, ADR-0031)."""

from contextlib import nullcontext
from http.client import RemoteDisconnected
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from workbench.design_flow import DESIGN_FLOW_ROLE
from workbench.execution_intent import _ROLE
from workbench.gds_research import RESEARCH_UNAVAILABLE, validate_stage_sources
from workbench.native import NativeOutcome
from workbench.opencode_native import NativeHTTPError, _SCOPE_CONFIG, _available, _await_result, _ready_scope, run_opencode
from workbench.opencode_research_login import LoginWindow, require_login_task
from workbench.opencode_shared_auth import DATABASE, STORE_ENV, profile
from workbench.paths import ProjectError
from workbench import opencode_research as research


class OpenCodeResearchTests(unittest.TestCase):
    def setUp(self):
        # ADR-0039: exercise historical unqualified bindings independently of this machine's preferences.
        self.enterContext(patch("workbench.opencode_api.resolve",return_value=(None,research.CHATGPT_MODEL)))
        self.enterContext(patch("workbench.opencode_api.catalog",return_value={"mode":"subscription"}))
        self.workflow = SimpleNamespace(
            initial_prompt="Public tide puzzle",
            steps=("domain-steps/step-02-domain-analysis.md",),
            project_context="Do not send project material.",
        )
        self.url = "https://example.com/source?q=%40anchor"

    def test_acknowledged_midnight_rollover_requires_exact_notice_and_prompt(self):
        # ADR-0034. Same native turn shape on live reads and original receipt reconciliation.
        from datetime import datetime
        from hashlib import sha256
        from workbench.opencode_native import _parse_messages
        from workbench.opencode_receipts import Acknowledged
        ack = Acknowledged("q", sha256(b"continue").hexdigest())
        meta = {"notice": "instructions", "instructionSources": ["core/date"], "instructionDelta": {"core/date": "a"*64}}
        notice = {"id": "d", "type": "system", "description": "Instructions updated: core/date", "metadata": meta,
                  "text": "Today's date is now: Tue Dec 15 2026", "time": {"created": int(datetime(2026, 12, 15, 2).timestamp()*1000)}}
        user = {"id": "q", "type": "user", "text": "continue"}
        answer = {"id": "a", "type": "assistant", "finish": "stop", "content": [{"type": "text", "text": "Answer"}]}
        idle = {"id": "i", "type": "idle", "outcome": "succeeded"}
        old = {"id": "old"}
        def parse(rows):
            return _parse_messages(rows, "original", {"old"}, ack)
        self.assertEqual(parse([idle, answer, user, notice, old])["text"], "Answer")
        for extra in ({"text": "Other"}, {"sessionID": "foreign"}, {"id": "a"}, {"metadata": {}},
                      {"type": "user"}, {"metadata": {**meta, "instructionSources": ["core/date", "other"]}}):
            with self.assertRaises(NativeOutcome):
                parse([idle, answer, user, {**notice, **extra}, old])
        for rows in ([idle, answer, notice, user, old], [idle, answer, user, notice],
                     [idle, answer, user, notice, {**notice, "id": "other"}, old],
                     [idle, answer, {**user, "text": "changed"}, notice, old]):
            with self.assertRaises(NativeOutcome):
                parse(rows)

    def test_workspace_status_only_reports_native_oauth_state(self):
        login = LoginWindow(SimpleNamespace(id="home"))
        module = "workbench.opencode_research_login."
        with (
            patch(module + "_installed_executable", return_value=nullcontext("opencode")),
            patch(module + "profile", return_value=nullcontext(Path("fixture"))),
            patch(module + "instance_directory"), patch(module + "_login_lock", return_value=nullcontext()),
            patch(module + "_environment", return_value={}), patch(module + "subprocess.run") as run,
        ):
            run.return_value.stdout = json.dumps([{"id": "openai", "connections": [
                {"method": "oauth", "type": "credential", "label": "private"}
            ]}])
            self.assertEqual(login.status(), {"workspace_id": "home", "status": "connected"})
            self.assertEqual(run.call_args.args[0][:3], ["opencode", "auth", "list"])
            run.return_value.stdout = "[]"
            self.assertEqual(login.status()["status"], "disconnected")
            run.return_value.stdout = "invalid"
            self.assertEqual(login.status()["status"], "unknown")
            login.running = SimpleNamespace(poll=lambda: None)
            self.assertEqual(login.status()["status"], "pending")
            self.assertEqual(run.call_count, 3)

    def test_scoped_registry_and_result_provenance(self):
        scope = research.search_scope(_SCOPE_CONFIG)
        self.assertEqual(scope["permissions"], _SCOPE_CONFIG["permissions"])
        self.assertEqual(scope["policies"][:-1], _SCOPE_CONFIG["policies"])
        self.assertEqual(scope["policies"][-1], {"action": "websearch.use", "resource": "tinyfish", "effect": "allow"})
        api = Mock()
        api.request.side_effect = [[{"id": "tinyfish"}], {"providerID": "tinyfish", "results": [
            {"url": "http://example.com/plain"},
            {"url": self.url, "title": "Public evidence", "content": "A description."},
            {"url": self.url, "title": "Duplicate"},
        ]}]
        results = research.collect_public_sources(api, self.workflow, Event(), NativeHTTPError, before_search=Mock())
        self.assertEqual(results, [{"url": self.url, "title": "Public evidence", "excerpt": "A description."}])
        self.assertEqual(api.request.call_args_list, [
            call("GET", "/api/websearch/provider"),
            call("POST", "/api/websearch", {"providerID": "tinyfish",
                                           "query": "Public tide puzzle game industry and market analysis"}, timeout=30),
        ])
        validate_stage_sources(f"[Verified]({self.url})", [row["url"] for row in results])
        with self.assertRaises(ValueError):
            validate_stage_sources("[Invented](https://example.com/other)", [row["url"] for row in results])

    def test_search_rejects_wrong_provider_and_empty_evidence(self):
        for response in ({"providerID": "exa", "results": [{"url": self.url}]},
                         {"providerID": "tinyfish", "results": []}):
            with self.subTest(response=response):
                api = Mock()
                api.request.side_effect = [[{"id": "tinyfish"}], response]
                with self.assertRaises(NativeOutcome) as failure:
                    research.collect_public_sources(api, self.workflow, Event(), NativeHTTPError, before_search=Mock())
                self.assertEqual(failure.exception.diagnostic, RESEARCH_UNAVAILABLE)

    def test_search_http_refusal_is_distinct_from_uncertain_delivery(self):
        for code in (403, 429, 408, 500, 502, 503, 504):
            api, boundary = Mock(), Mock()
            api.request.side_effect = [[{"id": "tinyfish"}], NativeHTTPError(code)]
            with self.subTest(code=code), self.assertRaises(NativeOutcome) as failure:
                research.collect_public_sources(api, self.workflow, Event(), NativeHTTPError, before_search=boundary)
            boundary.assert_called_once_with(running=True)
            self.assertEqual(api.request.call_count, 2)
            expected = ("retryable", RESEARCH_UNAVAILABLE) if code in (403, 429) else ("paused", "outcome_unknown")
            self.assertEqual((failure.exception.status, failure.exception.diagnostic), expected)

    def test_search_disconnect_keeps_public_research_retryable(self):
        api = Mock()
        api.request.side_effect = RemoteDisconnected()
        with self.assertRaises(NativeOutcome) as failure:
            research.collect_public_sources(api, self.workflow, Event(), NativeHTTPError, before_search=Mock())
        self.assertEqual((failure.exception.status, failure.exception.diagnostic), ("retryable", RESEARCH_UNAVAILABLE))

    def test_stopping_during_provider_discovery_prevents_the_search(self):
        stop = Event()
        api = Mock()

        def provider(*args):
            stop.set()
            return [{"id": "tinyfish"}]

        api.request.side_effect = provider
        with self.assertRaises(NativeOutcome) as failure:
            research.collect_public_sources(api, self.workflow, stop, NativeHTTPError, before_search=Mock())
        self.assertEqual(failure.exception.status, "paused")
        api.request.assert_called_once_with("GET", "/api/websearch/provider")

    def test_private_urls_cannot_enter_the_evidence(self):
        api = Mock()
        api.request.side_effect = [[{"id": "tinyfish"}], {"providerID": "tinyfish", "results": [
            {"url": "https://127.1/index"}, {"url": "https://10.0.1.9/"}, {"url": "https://[::1]/"},
            {"url": "https://localhost.local/"}, {"url": "https://workstation/"},
        ]}]
        with self.assertRaises(NativeOutcome) as failure:
            research.collect_public_sources(api, self.workflow, Event(), NativeHTTPError, before_search=Mock())
        self.assertEqual(failure.exception.diagnostic, RESEARCH_UNAVAILABLE)

    def test_verified_reply_must_belong_to_the_selected_chatgpt_model(self):
        reply = {"type": "assistant", "finish": "stop", "model": {**research.CHATGPT_MODEL, "variant": "default"}}
        research.verify_chatgpt_response([reply])
        with self.assertRaises(NativeOutcome):
            research.verify_chatgpt_response([{**reply, "model": {"providerID": "opencode", "id": "free"}}])

    def test_native_openai_oauth_binds_the_requested_model(self):
        model = {**research.CHATGPT_MODEL, "status": "active", "enabled": True}
        api = Mock()
        api.request.side_effect = [{}, {"id": "openai", "connections": [
            {"type": "credential", "method": "oauth"}]}, [model], None,
            {"id": "session", "model": {**research.CHATGPT_MODEL, "variant": "default"}}]
        research.select_chatgpt(api, "session", Event(), _available, NativeHTTPError, research=True)
        api.request.assert_any_call("POST", "/api/session/session/model", {"model": research.CHATGPT_MODEL})
        self.assertNotIn(call("GET", "/api/model/default"), api.request.call_args_list)

    def test_existing_binding_conflict_cannot_be_repaired_by_model_selection(self):
        model = {**research.CHATGPT_MODEL, "status": "active", "enabled": True}
        for binding, reason in (
            ({"id": "other", "model": model}, "session_mismatch"),
            ({"id": "saved"}, "opencode_model_mismatch"),
            ({"id": "saved", "model": {**model, "variant": "changed"}}, "opencode_model_mismatch"),
            ({"id": "saved", "model": {**model, "providerID": "another"}}, "opencode_model_mismatch"),
        ):
            api = Mock()
            api.request.side_effect = [{}, {"id": "openai", "connections": [
                {"type": "credential", "method": "oauth"}]}, [model], binding]
            stop = Mock()
            stop.wait.return_value = False
            with self.subTest(binding=binding), self.assertRaises(NativeOutcome) as rejected:
                research.select_chatgpt(api, "saved", stop, _available, NativeHTTPError, research=True, existing=True)
            self.assertEqual(rejected.exception.diagnostic, reason)
            self.assertTrue(all(args[0] == "GET" for args, _ in api.request.call_args_list))

    def test_missing_oauth_cannot_select_a_model(self):
        api = Mock()
        api.request.side_effect = [{}, {"id": "openai", "connections": [{"type": "credential", "method": "key"}]}]
        with patch.object(research, "monotonic", side_effect=[1, 2, 99]):
            with self.assertRaises(NativeOutcome) as failure:
                research.select_chatgpt(api, "session", Event(), _available, NativeHTTPError, research=True)
        self.assertEqual(failure.exception.diagnostic, research.LOGIN_REQUIRED)
        self.assertEqual(api.request.call_args_list, [call("GET", "/api/location"), call("GET", "/api/integration/openai")])

    def test_logged_in_with_no_active_model_has_a_distinct_diagnostic(self):
        api = Mock()
        api.request.side_effect = [{}, {"id": "openai", "connections": [{"type": "credential", "method": "oauth"}]}, []]
        with patch.object(research, "monotonic", side_effect=[1, 2, 99]):
            with self.assertRaises(NativeOutcome) as failure:
                research.select_chatgpt(api, "session", Event(), _available, NativeHTTPError, research=True)
        self.assertEqual(failure.exception.diagnostic, research.MODEL_UNAVAILABLE)

    def test_ordinary_chat_waits_for_native_policy_before_accepting_the_empty_catalog(self):
        api = Mock()
        stop = Mock()
        stop.wait.return_value = False
        policy = [{"id": "opencode.config.policy"}]
        api.request.side_effect = [[], policy, [{"id": "unexpected"}], policy, []]

        self.assertIsNone(_ready_scope(api, None, stop))
        self.assertEqual(api.request.call_args_list, [
            call("GET", "/api/plugin"),
            call("GET", "/api/plugin"), call("GET", "/api/skill"),
            call("GET", "/api/plugin"), call("GET", "/api/skill"),
        ])
        self.assertEqual(stop.wait.call_count, 2)

    def test_ordinary_chat_does_not_pass_if_native_policy_never_starts(self):
        api = Mock()
        api.request.return_value = []
        with patch("workbench.opencode_native.monotonic", side_effect=[0, 4]):
            with self.assertRaises(NativeOutcome) as failure:
                _ready_scope(api, None, Event())
        self.assertEqual(failure.exception.diagnostic, "executor_scope_unverified")
        api.request.assert_called_once_with("GET", "/api/plugin")

    def test_ordinary_chat_selects_oauth_and_preserves_the_native_session(self):
        work = SimpleNamespace(workflow=None, task={"role": "project-chat", "session_id": "owned"},
                               stop=Event(), transition=Mock(), before_send=Mock(), check_stop=Mock(),
                               model_prompt="A synthetic idea.", output_schema=None)
        oauth = {"id": "openai", "connections": [{"type": "credential", "method": "oauth"}]}
        model = {**research.CHATGPT_MODEL, "status": "active", "enabled": True}
        api = Mock()
        native_reply = {"type": "assistant", "finish": "stop", "model": research.CHATGPT_MODEL}
        api.request.side_effect = [{}, oauth, [model], {"id": "owned", "model": research.CHATGPT_MODEL},
                                   [{"id": "opencode.config.policy"}], [],
                                   {"id": "queued-message", "sessionID": "owned"}]
        with patch("workbench.opencode_native._server", return_value=nullcontext(api)), patch(
            "workbench.opencode_native._native_session", return_value="owned",
        ) as session, patch("workbench.opencode_native._messages", return_value=[]), patch(
            "workbench.opencode_native._await_result", return_value={"text": "Reply", "messages": [native_reply]},
        ) as result, patch("workbench.opencode_receipts.prepare"), patch("workbench.opencode_native.opencode_receipts.record", return_value="queued-message") as record:
            reply = run_opencode(work, Path("fixture"))
        self.assertEqual(reply["text"], "Reply")
        record.assert_called_once_with(work, "queued-message", set(), None)
        self.assertNotIn(call("POST", "/api/session/owned/model", {"model": research.CHATGPT_MODEL}),
                         api.request.call_args_list)
        session.assert_called_once_with(api, Path("fixture"), "owned")
        work.before_send.assert_called_once_with(running=True)
        result.assert_called_once_with(api, work, "owned", set(), "queued-message")
        api.request.assert_any_call("POST", "/api/session/owned/prompt", {"text": "A synthetic idea.", "resume": True})
        self.assertFalse(any("websearch" in args[1] or args[1] == "/api/model/default" for args, _ in api.request.call_args_list))

    def test_design_routing_and_child_pin_chatgpt_and_verify_each_reply(self):
        directory = Path("fixture")
        skill = directory / "gds-create-game-brief" / "SKILL.md"
        oauth = {"id": "openai", "connections": [{"type": "credential", "method": "oauth"}]}
        model = {**research.CHATGPT_MODEL, "status": "active", "enabled": True}
        reply = {"type": "assistant", "finish": "stop", "model": research.CHATGPT_MODEL}
        schema = {"type": "object", "properties": {"decision": {"enum": ["retain", "clarify"]}}}
        workflow = SimpleNamespace(workflow=SimpleNamespace(id=skill.parent.name))
        for role, requested_workflow, selected in (
            (DESIGN_FLOW_ROLE, None, None),
            (_ROLE, workflow, skill),
            ("mechanics", None, None),
        ):
            with self.subTest(role=role):
                work = SimpleNamespace(workflow=requested_workflow, task={"role": role, "session_id": "saved"},
                                       stop=Event(), transition=Mock(), before_send=Mock(), check_stop=Mock(),
                                       model_prompt="A synthetic design task.", output_schema=schema)
                api = Mock()
                api.request.side_effect = [{}, oauth, [model], {"id": "saved", "model": research.CHATGPT_MODEL},
                                           {"id": "queued-message", "sessionID": "saved"}]
                with patch("workbench.opencode_native._selected_skill", return_value=selected), patch(
                    "workbench.opencode_native._server", return_value=nullcontext(api),
                ) as server, patch("workbench.opencode_native._native_session", return_value="saved"), patch(
                    "workbench.opencode_native._ready_scope",
                ) as scope, patch("workbench.opencode_native._messages", return_value=[{"id": "earlier"}]), patch(
                    "workbench.opencode_native._await_result", return_value={"text": "Controlled result", "messages": [reply]},
                ) as result, patch("workbench.opencode_receipts.prepare"), patch("workbench.opencode_native.opencode_receipts.record", return_value="queued-message"):
                    scope.return_value = None
                    self.assertEqual(run_opencode(work, directory)["text"], "Controlled result")
                server.assert_called_once_with(work, directory, selected)
                work.transition.assert_called_once_with("session_ready", session_id="saved")
                self.assertNotIn(call("POST", "/api/session/saved/model", {"model": research.CHATGPT_MODEL}),
                                 api.request.call_args_list)
                method, route, payload = api.request.call_args.args
                expected = "A synthetic design task." if selected is None else "@gds-create-game-brief\nA synthetic design task."
                self.assertEqual((method, route), ("POST", "/api/session/saved/prompt"))
                self.assertTrue(payload["text"].startswith(expected))
                self.assertEqual(json.loads(payload["text"].rsplit("\n", 1)[1]), schema)
                self.assertIs(payload["resume"], True)
                if selected is not None:
                    self.assertEqual(payload["skills"], [{"id": skill.parent.name, "name": skill.parent.name}])
                result.assert_called_once_with(api, work, "saved", {"earlier"}, "queued-message")
                self.assertNotIn(call("GET", "/api/model/default"), api.request.call_args_list)

    def test_non_research_openai_login_failures_do_not_send_the_prompt(self):
        work = SimpleNamespace(workflow=None, task={"role": DESIGN_FLOW_ROLE, "session_id": "saved"},
                               stop=Event(), transition=Mock(), before_send=Mock(), check_stop=Mock())
        api = Mock()
        api.request.side_effect = [{}, {"id": "openai", "connections": []}]
        with patch("workbench.opencode_native._server", return_value=nullcontext(api)), patch(
            "workbench.opencode_native._native_session", return_value="saved",
        ), patch.object(research, "monotonic", side_effect=[1, 2, 99]):
            with self.assertRaises(NativeOutcome) as failure:
                run_opencode(work, Path("fixture"))
        self.assertEqual((failure.exception.status, failure.exception.diagnostic), ("paused", research.CHAT_LOGIN_REQUIRED))
        self.assertEqual(api.request.call_args_list, [call("GET", "/api/location"), call("GET", "/api/integration/openai")])
        work.before_send.assert_not_called()

    def test_shared_auth_environment_keeps_native_task_storage_and_policies_separate(self):
        from workbench.opencode_native import _environment

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            first, second = root / "first", root / "second"
            first.mkdir()
            second.mkdir()
            workspace_id = "a" * 64
            with profile(root, workspace_id) as shared, profile(root, "b" * 64) as foreign:
                chat = _environment(first, "local-fixture", None, shared)
                research = _environment(second, "local-fixture", None, shared)
                other_workspace = _environment(second, "local-fixture", None, foreign)
                self.assertEqual(chat[STORE_ENV], str(shared / DATABASE))
                self.assertEqual(research[STORE_ENV], chat[STORE_ENV])
                self.assertNotEqual(foreign, shared)
                self.assertNotEqual(chat[STORE_ENV], other_workspace[STORE_ENV])
                for name in ("USERPROFILE", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME"):
                    self.assertNotEqual(chat[name], research[name])
            with self.assertRaises(NativeOutcome):
                with profile(root, "../escape"):
                    self.fail("An invalid workspace ID opened a credential path")

    def test_ordinary_chat_sign_in_is_bound_to_a_verified_unsent_operation(self):
        task = {"executor": "opencode", "role": "project-chat", "status": "paused",
                "diagnostic": research.CHAT_LOGIN_REQUIRED, "run": {"dispatch_state": "not_sent"}}
        require_login_task(task, chat=True)
        for changed in ({"executor": "codex"}, {"role": "design"}, {"run": {"dispatch_state": "uncertain"}}):
            with self.assertRaises(ProjectError):
                require_login_task({**task, **changed}, chat=True)
        with self.assertRaises(ProjectError):
            require_login_task(task)

    def test_native_stop_reply_is_tied_to_the_queued_message(self):
        completed = {"id": "idle", "type": "idle", "outcome": "succeeded"}
        different_user = {"id": "another-message", "type": "user"}
        work = SimpleNamespace(stop=Event())
        with patch("workbench.opencode_native._messages", return_value=[completed, different_user]):
            with self.assertRaises(NativeOutcome) as failure:
                _await_result(Mock(), work, "session", set(), "queued-message")
        self.assertEqual((failure.exception.status, failure.exception.diagnostic), ("paused", "outcome_unknown"))

    def test_native_content_filter_has_its_own_stored_diagnostic(self):
        idle = {"id": "idle", "type": "idle", "outcome": "failed", "error": {"type": "provider.content-filter"}}
        user = {"id": "queued-message", "type": "user"}
        with patch("workbench.opencode_native._messages", return_value=[idle, user]):
            with self.assertRaises(NativeOutcome) as failure:
                _await_result(Mock(), SimpleNamespace(stop=Event()), "session", set(), user["id"])
        self.assertEqual(failure.exception.diagnostic, "provider_content_filtered")

    def test_login_window_checks_exact_attempt_and_reuses_the_workbench_path(self):
        task_id = "b" * 32
        task = {"task_id": task_id, "operation_id": "research", "status": "retryable",
                "diagnostic": research.LOGIN_REQUIRED, "executor": "opencode", "gds": {"workflow_id": "gds-domain-research"}}
        store = SimpleNamespace(workspace_id="workspace", project_id="project", name="Fixture $ project",
                                read=Mock(return_value={"task": task}))
        body = {"name": store.name, "project_id": store.project_id, "task_id": task_id,
                "operation_id": task["operation_id"]}
        with patch("workbench.opencode_research_login.subprocess.Popen") as launch:
            launch.return_value.poll.return_value = None
            window = LoginWindow(SimpleNamespace(id=store.workspace_id, path=Path("fixture-workspace")))
            with self.assertRaises(ProjectError):
                window.launch(store, {**body, "operation_id": "stale"})
            launch.assert_not_called()
            result = window.launch(store, body)
            self.assertEqual(result["status"], "login_window_started")
            self.assertEqual(result["workspace_id"], store.workspace_id)
            self.assertEqual(launch.call_args.args[0][-3:],
                             ["--workspace", "fixture-workspace", "opencode-login"])
            with self.assertRaises(ProjectError):
                window.launch(store, body)
            launch.assert_called_once()
            with self.assertRaises(ProjectError) as duplicate:
                window.open_workspace()
            self.assertEqual(duplicate.exception.code, "opencode_login_active")
