"""Verify task scoping and recovery without asserting synthetic model success (AD-3, AD-4)."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench.codex_native import Transcript, _MARKER, _verify_prompt_scope, run_codex
from workbench.design_projection import project_result
from workbench.execution import EVENTS_ROUTE, PARENT_RESULT_ROUTE, RESUME_ROUTE, RUN_ROUTE, ExecutionIntent, ExecutionStore
from workbench.execution_runtime import ExecutionRuntime, NativeTask
from workbench.execution_answers import ROUTE as ANSWER_ROUTE
from workbench.intake import IntakeContent, IntakeSubmission
from workbench.native import NativeOutcome
from workbench.opencode_native import _await_result, _check_scope
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


REPOSITORY = Path(__file__).resolve().parents[2]


def _result_text(**updates):
    record = {"topic": "resource", "finding": "choice", "decision": "decide", "source_lines": [1]}
    return json.dumps({"records": [{**record, **updates}]})


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=REPOSITORY / "logs", prefix="local01-tasks-")))
        self.index = ProjectIndex(self.root / "projects")
        self.harbor = self.index.create("Harbor")["project"]
        self.clock = self.index.create("Clock")["project"]
        self.workspace_id = uuid4().hex
        self.private = self.root / "private"
        self.private.mkdir()

    def store(self, project, worker="worker"):
        return ExecutionStore(self.index, project["name"], project["id"], self.workspace_id, self.private, worker)

    @staticmethod
    def scope(project):
        return {"name": project["name"], "project_id": project["id"]}

    def body(self, project, operation="request-one", prompt="Design a fictional tide clock."):
        return {**self.scope(project), "operation_id": operation, "base_revision": project["revision"],
                "prompt": prompt}

    def register(self, store, body):
        return store.register(ExecutionIntent.from_payload(body, resume=False))

    def test_project_event_replay_and_operation_conflict(self):
        harbor = self.store(self.harbor)
        clock = self.store(self.clock)
        body = self.body(self.harbor)
        with ThreadPoolExecutor(4) as workers:
            receipts = list(workers.map(lambda _: self.register(harbor, body), range(6)))
        self.assertEqual(sum(created for _, created in receipts), 1)
        task = receipts[0][0]
        self.assertTrue(all(receipt == task for receipt, _ in receipts))
        self.index.set_executor("Harbor", self.harbor["id"], "codex")
        self.assertEqual(self.register(harbor, body), (task, False))
        with self.assertRaisesRegex(ProjectError, "already belongs"):
            self.register(harbor, {**body, "prompt": "Different fictional task."})
        separate, _ = self.register(clock, self.body(self.clock))
        self.assertNotEqual(separate["task_id"], task["task_id"])
        initial = harbor.read({**self.scope(self.harbor), "cursor": 0})
        self.assertEqual([event["task"] for event in initial["events"]], [task])
        harbor.transition(task, "starting")
        next_page = harbor.read({**self.scope(self.harbor), "cursor": initial["cursor"]})
        self.assertEqual([event["task"]["status"] for event in next_page["events"]], ["starting"])
        self.assertEqual(harbor.read({**self.scope(self.harbor), "cursor": next_page["cursor"]})["events"], [])
        with self.assertRaisesRegex(ProjectError, "belongs to this project"):
            clock.read({**self.scope(self.clock), "cursor": 0, "task_id": task["task_id"]})
        self.assertNotIn(body["prompt"], str(next_page))

    def test_native_reply_updates_before_completion_and_stays_outside_durable_events(self):
        first = Event()
        finish = Event()

        def adapter(work, _):
            work.transition("session_ready", session_id="preview-session")
            work.before_send(running=True)
            work.reply_delta("first-" + "preview")
            first.set()
            self.assertTrue(finish.wait(5))
            work.reply_delta("-second")
            return {"text": _result_text()}

        runtime = ExecutionRuntime(SimpleNamespace(id=self.workspace_id, record=self.private / "service.json"),
                                   "preview-worker", {"opencode": adapter})
        self.addCleanup(runtime.close)
        self.addCleanup(finish.set)
        request = self.body(self.harbor)
        task = runtime.dispatch(RUN_ROUTE, self.index, request)
        self.assertTrue(first.wait(5))
        owner = self.scope(self.harbor)
        preview = runtime.dispatch(ANSWER_ROUTE, self.index, owner)
        identity = {"task_id": task["task_id"], "operation_id": request["operation_id"], "generation": 0}
        self.assertEqual(preview, {"workspace_id": self.workspace_id, "project_id": owner["project_id"],
                                   "answers": [{**identity, "text": "first-preview"}]})
        status = runtime.dispatch(EVENTS_ROUTE, self.index, {**owner, "operation_id": request["operation_id"]})
        self.assertEqual(status["task"]["status"], "running")
        self.assertNotIn("first-preview", json.dumps(status))
        self.assertEqual(runtime.dispatch(ANSWER_ROUTE, self.index, self.scope(self.clock))["answers"], [])
        with self.assertRaises(ProjectError):
            runtime.dispatch(ANSWER_ROUTE, self.index, {**owner, "project_id": self.clock["id"]})
        self.assertEqual(runtime.dispatch(RUN_ROUTE, self.index, request)["task_id"], task["task_id"])
        finish.set()
        runtime.close()
        done = runtime.dispatch(ANSWER_ROUTE, self.index, owner)
        self.assertEqual(done["answers"], [{**identity, "text": _result_text()}])
        parent = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, {**owner, "task_id": task["task_id"]})
        self.assertNotIn("first-preview", json.dumps(parent))

    def test_only_exact_task_ownership_resumes(self):
        harbor = self.store(self.harbor)
        task, _ = self.register(harbor, self.body(self.harbor))
        task = harbor.transition(task, "completed", session_id="session-one")
        fields = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        resume = {**self.scope(self.harbor), **{field: task[field] for field in fields},
                  "operation_id": "resume-one", "prompt": "Continue the fictional tide clock."}
        for field in fields:
            with self.subTest(field=field), self.assertRaises(ProjectError):
                harbor.register(ExecutionIntent.from_payload({**resume, field: "a" * 32}, resume=True))
        wrong_project = self.scope(self.clock)
        with self.assertRaises(ProjectError):
            self.store(self.clock).register(ExecutionIntent.from_payload({**resume, **wrong_project}, resume=True))
        resumed, registered = harbor.register(ExecutionIntent.from_payload(resume, resume=True))
        self.assertTrue(registered)
        self.assertEqual(resumed["status"], "queued")
        self.assertEqual(tuple(resumed[field] for field in fields), tuple(task[field] for field in fields))

    def test_old_operation_replays_its_own_outcome_after_resume(self):
        harbor = self.store(self.harbor)
        original = self.body(self.harbor)
        task, _ = self.register(harbor, original)
        earlier = harbor.transition(task, "unavailable", "provider_free_limit", session_id="session-one")
        fields = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        body = {**self.scope(self.harbor), **{field: earlier[field] for field in fields},
                "operation_id": "resume-one", "prompt": "Continue the fictional tide clock."}
        intent = ExecutionIntent.from_payload(body, resume=True)
        resumed, registered = harbor.register(intent)
        self.assertTrue(registered)
        latest = harbor.transition(resumed, "invalid_result", "invalid_design_result")
        event_request = {**self.scope(self.harbor), "cursor": 0, "task_id": task["task_id"]}
        before = harbor.read(event_request)
        self.assertEqual(self.register(harbor, original), (earlier, False))
        self.assertEqual(harbor.register(intent), (latest, False))
        self.assertEqual(harbor.read(event_request), before)

    def test_stale_worker_is_paused_and_cannot_replay(self):
        original = self.store(self.harbor)
        first, _ = self.register(original, self.body(self.harbor))
        original.transition(first, "running", session_id="session-unknown")
        replacement = self.store(self.harbor, worker="new-service")
        report = replacement.read({**self.scope(self.harbor), "cursor": 0, "task_id": first["task_id"]})
        task = report["task"]
        self.assertEqual((task["status"], task["diagnostic"]), ("paused", "outcome_unknown"))
        self.assertEqual(self.register(replacement, self.body(self.harbor)), (task, False))
        resume = {**self.scope(self.harbor), "operation_id": "new-operation", "prompt": "Check fictional task.",
                  **{k: task[k] for k in ("workspace_id", "task_id", "role", "executor", "directory", "session_id")}}
        with self.assertRaisesRegex(ProjectError, "prior outcome"):
            replacement.register(ExecutionIntent.from_payload(resume, resume=True))

    def test_dispatch_persists_first_and_never_falls_back_on_transport_loss(self):
        entered = Event()
        release = Event()
        observed = []

        def transport_loss(work, directory):
            task = work.store.read({**self.scope(self.harbor), "cursor": 0, "task_id": work.task["task_id"]})["task"]
            materials = tuple(path.read_text(encoding="utf-8") for path in directory.iterdir())
            observed.append((task["status"], work.prompt, directory, materials))
            work.transition("session_ready", session_id="known-native-id")
            entered.set()
            self.assertTrue(release.wait(3))
            raise NativeOutcome("paused", "outcome_unknown")

        def unexpected(*_):
            observed.append("fallback")

        class Workspace:
            id = self.workspace_id
            record = self.private / "service.json"

        runtime = ExecutionRuntime(Workspace(), "worker", {"opencode": transport_loss, "codex": unexpected})
        self.addCleanup(runtime.close)
        harbor = self.body(self.harbor, prompt="Explicit single-task input.")
        try:
            receipt = runtime.dispatch(RUN_ROUTE, self.index, harbor)
            self.assertTrue(entered.wait(3))
            events = runtime.dispatch(EVENTS_ROUTE, self.index, {**self.scope(self.clock), "cursor": 0})
            self.assertEqual(events["events"], [])
            replay = runtime.dispatch(RUN_ROUTE, self.index, harbor)
            self.assertEqual(replay["task_id"], receipt["task_id"])
        finally:
            release.set()
        runtime.close()
        self.assertEqual(observed, [("starting", harbor["prompt"], Path(receipt["directory"]), (harbor["prompt"],))])
        read = {**self.scope(self.harbor), "cursor": 0, "task_id": receipt["task_id"]}
        task = runtime.dispatch(EVENTS_ROUTE, self.index, read)["task"]
        self.assertEqual((task["status"], task["diagnostic"], task["executor"]),
                         ("paused", "outcome_unknown", "opencode"))


    def test_codex_resume_exit_without_receipt_preserves_thread_and_blocks_repeat(self):
        store = self.store(self.harbor)
        self.index.set_executor("Harbor", self.harbor["id"], "codex")
        task, _ = self.register(store, self.body(self.harbor))
        Path(task["directory"]).mkdir(parents=True)
        thread_id = str(uuid4())
        task = store.transition(task, "completed", session_id=thread_id)
        ownership = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        body = {**self.scope(self.harbor), **{field: task[field] for field in ownership},
                "operation_id": "codex-lost-receipt", "prompt": "Continue the fictional tide clock."}
        resumed, _ = store.register(ExecutionIntent.from_payload(body, resume=True))

        class Workspace:
            id = self.workspace_id
            record = self.private / "service.json"

        runtime = ExecutionRuntime(Workspace(), "worker", {"codex": run_codex})
        self.addCleanup(runtime.close)
        requests = []

        def native_request(method, fields, **_):
            requests.append((method, fields))
            if method == "turn/start":
                raise OSError("The exact turn receipt was lost.")
            return {"thread": {"id": thread_id}, "cwd": task["directory"], "sandbox": {"type": "readOnly"}}

        process = SimpleNamespace(pid=None)
        with (patch("workbench.codex_native._preflight", return_value=[]),
              patch("workbench.codex_reply.codex_app_server") as app_server,
              patch("workbench.codex_native.verify_saved_thread")):
            app_server.return_value.__enter__.return_value = (native_request, None, process)
            runtime._execute(NativeTask(store, resumed, body["prompt"], runtime.stop))
            replay = runtime.dispatch(RESUME_ROUTE, self.index, body)
            with self.assertRaisesRegex(ProjectError, "prior outcome"):
                runtime.dispatch(RESUME_ROUTE, self.index, {**body, "operation_id": "repeat"})
        self.assertEqual((replay["status"], replay["diagnostic"], replay["session_id"]),
                         ("paused", "outcome_unknown", thread_id))
        self.assertEqual([method for method, _ in requests], ["thread/resume", "turn/start"])
        self.assertTrue(all(fields["threadId"] == thread_id for _, fields in requests))

    def test_parent_schema_uses_source_offsets_and_rejects_raw_repetition(self):
        work, _ = self.register(self.store(self.harbor), self.body(self.harbor))
        source = "Rules: reserve three tokens.\r\nReview the refund trigger."
        result = project_result(work, source, _result_text(source_lines=[2]))
        ref = result["records"][0]["sources"][0]
        self.assertEqual((ref["start"], ref["end"]), (30, len(source)))
        self.assertEqual(ref["sha256"], sha256(source.encode()).hexdigest())
        self.assertNotIn(source.splitlines()[1], json.dumps(result))
        sentinel = "RAW_TOOL_RESULT_41F9"
        for broken in (
            _result_text(topic=sentinel),
            _result_text(comment="The tool said " + sentinel),
            _result_text(source_lines=[3]),
            _result_text(source_lines=[True]),
            _result_text(source_lines=[1, 1]),
            _result_text().replace('"topic":', '"topic": "resource", "topic":'),
            'This is the raw tool result: ' + sentinel,
        ):
            with self.subTest(broken=broken), self.assertRaises(NativeOutcome) as rejected:
                project_result(work, source, broken)
            self.assertEqual(rejected.exception.diagnostic, "invalid_design_result")

    def test_private_tool_sentinel_never_reaches_parent_payload_or_history(self):
        sentinel = "RAW_TOOL_RESULT_41F9"
        store = self.store(self.harbor)

        class Workspace:
            id = self.workspace_id
            record = self.private / "service.json"

        def candidate(work, directory):
            work.transition("session_ready", session_id="native-fixture-session")
            work.transition("running")
            text = _result_text() if work.task["operation_id"] == "valid" else _result_text(topic="quote:" + sentinel)
            return {"text": text, "raw": "Tool returned " + sentinel}

        runtime = ExecutionRuntime(Workspace(), "worker", {"opencode": candidate})
        self.addCleanup(runtime.close)
        original = self.body(self.harbor, operation="valid", prompt="A fictional harbor uses wind tokens.")
        task, _ = self.register(store, original)
        runtime._execute(NativeTask(store, task, original["prompt"], runtime.stop))
        history_request = {**self.scope(self.harbor), "task_id": task["task_id"]}
        first = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, history_request)
        self.assertEqual(first["status"], "completed")
        self.assertEqual(first["history"][0]["record_count"], 1)
        self.assertTrue(first["history"][0]["current_revision"])
        self.assertNotIn(sentinel, json.dumps(first))
        self.assertNotIn("directory", first)

        saved = store.read({**history_request, "cursor": 0})["task"]
        fields = ("workspace_id", "task_id", "role", "executor", "directory", "session_id")
        followup = {**self.scope(self.harbor), **{field: saved[field] for field in fields},
                    "operation_id": "invalid", "prompt": "Revisit the fictional wind tokens."}
        task, _ = store.register(ExecutionIntent.from_payload(followup, resume=True))
        runtime._execute(NativeTask(store, task, followup["prompt"], runtime.stop))
        second = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, history_request)
        self.assertEqual(second["status"], "invalid_result")
        self.assertEqual(second["history"], first["history"])
        self.assertNotIn(sentinel, json.dumps(second))
        raw = " ".join(path.read_text(encoding="utf-8") for path in self.private.rglob("*.result.json"))
        self.assertIn(sentinel, raw)

        self.index.submit_intake("Harbor", self.harbor["id"], IntakeSubmission(
            "edit", 0, IntakeContent.chat("Change the fictional wind token rule."),
        ))
        stale = runtime.dispatch(PARENT_RESULT_ROUTE, self.index, history_request)
        self.assertFalse(stale["history"][0]["current_revision"])


class NativeProtocolTests(unittest.TestCase):
    def test_native_scope_rejects_any_advertised_skill(self):
        policy = [{"id": "opencode.config.policy"}]
        def catalog(skills):
            return SimpleNamespace(request=lambda _method, route: policy if route == "/api/plugin" else skills)
        _check_scope(catalog([]))
        for candidate in (None, {}, [{"id": "gds-gdd", "name": "game design"}]):
            with self.subTest(candidate=candidate), self.assertRaises(NativeOutcome) as rejected:
                _check_scope(catalog(candidate))
            self.assertEqual(rejected.exception.diagnostic, "executor_scope_unverified")

    def test_malformed_native_assistant_content_pauses_without_partial_completion(self):
        for content in (
            None, "bad-content", {"type": "text", "text": "bad container"},
            [{"type": "text", "text": "valid first part"}, 42],
            [{"type": "text", "text": 42}], [{"text": "missing type"}],
        ):
            with self.subTest(content=content):
                messages = [
                    {"id": "queued", "type": "user"},
                    {"id": "idle", "type": "idle", "outcome": "succeeded"},
                    {"id": "assistant", "type": "assistant", "finish": "stop", "content": content},
                    {"id": "old", "type": "assistant", "finish": "stop",
                     "content": [{"type": "text", "text": "old result"}]},
                ]
                api = SimpleNamespace(request=lambda method, *_: messages if method == "GET" else None)
                with self.assertRaises(NativeOutcome) as rejected:
                    _await_result(api, SimpleNamespace(stop=Event()), "session", {"old"}, "queued")
                self.assertEqual((rejected.exception.status, rejected.exception.diagnostic),
                                 ("paused", "executor_contract_unverified"))

    def test_newest_native_free_limit_cannot_reuse_an_old_success(self):
        messages = [
            {"id": "queued", "type": "user"},
            {"id": "new-idle", "type": "idle", "outcome": "failed", "error": {"type": "provider.free-limit"}},
            {"id": "old-idle", "type": "idle", "outcome": "succeeded"},
        ]
        api = SimpleNamespace(request=lambda method, *_: messages if method == "GET" else None)
        with self.assertRaises(NativeOutcome) as refused:
            _await_result(api, SimpleNamespace(stop=Event()), "session", {"old-idle"}, "queued")
        self.assertEqual((refused.exception.status, refused.exception.diagnostic),
                         ("unavailable", "provider_free_limit"))


class CodexScopeTests(unittest.TestCase):
    def test_real_prompt_shape_rejects_unexpected_tool_or_user_content(self):
        root = Path("C:/Example/TaskFolder")

        def user(text):
            return {"type": "message", "role": "user", "content": [{"text": text}]}

        shape = (
            f"<environment_context><cwd>{root}</cwd><shell>powershell</shell>"
            "<current_date>2026-12-09</current_date><timezone>Etc/UTC</timezone>"
            f"<filesystem><workspace_roots><root>{root}</root></workspace_roots>"
            '<permission_profile type="managed"><file_system type="restricted">'
            '<entry access="read"><special>:root</special></entry></file_system></permission_profile>'
            "</filesystem></environment_context>"
        )
        context = user(shape)
        _verify_prompt_scope([context, user(_MARKER)], root)
        for ambient in ({"type": "additional_tools", "tools": [{"name": "unknown"}]},
                        user("Unrelated project history")):
            with self.assertRaises(NativeOutcome):
                _verify_prompt_scope([context, ambient, user(_MARKER)], root)
        for injected in (
            shape.replace("</environment_context>", "<ambient>Other task</ambient></environment_context>"),
            shape.replace("</filesystem>", "<history>Other task</history></filesystem>"),
            shape.replace("<shell>", "<shell extra='Other task'>"),
            shape.replace("</cwd>", "</cwd><cwd>Other task</cwd>"),
            shape.replace("</cwd>", "</cwd>Other task"),
        ):
            with self.subTest(injected=injected), self.assertRaises(NativeOutcome):
                _verify_prompt_scope([user(injected), user(_MARKER)], root)

    def test_raw_codex_tool_event_is_excluded_before_completion(self):
        transcript = Transcript()
        event = {"type": "item.completed", "item": {"type": "mcp_tool_call", "text": "RAW_TOOL_RESULT_41F9"}}
        with self.assertRaises(NativeOutcome) as blocked:
            transcript.consume(None, json.dumps(event))
        self.assertEqual(blocked.exception.diagnostic, "codex_scope_unverified")
        self.assertIsNone(transcript.text)
