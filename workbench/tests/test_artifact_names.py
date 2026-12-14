"""Exercise name reservations and private display labels (AD-6, ADR-0031, ADR-0035)."""

from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event

from workbench import artifact_names, artifact_revisions, project_chat, project_options
from workbench.execution import EVENTS_ROUTE
from workbench.tests.gds_publication_fixture import fixture_store, publish_brief
from workbench.gds_research import RESEARCH_UNAVAILABLE
from workbench.paths import ProjectError
from workbench.session_replacement import REPLACE_ROUTE
from workbench.tests.test_artifact_catalog import CatalogFixture, gds


class InitialFilenameTests(CatalogFixture):
    resume = gds.GDSExecutionTests.resume

    def send(self, operation, name, *, kind="design", project=None):
        return self.request(project_chat.SEND_ROUTE, project, thread_id=None, kind=kind, base_revision=0,
                            operation_id=operation, text="Tide clock", artifact_filename=name)["turn"]

    def test_named_design_is_stable_across_checkpoint_and_scoped_replay(self):
        calls = []

        def adapter(work, _):
            calls.append(work.prompt)
            work.transition("running", session_id="session-" + work.task["task_id"])
            if work.design_flow:
                return {"text": json.dumps({"project_id": self.harbor["id"], "base_revision": 0,
                                            "workflow_id": "gds-gdd", "mode": "interactive", "source_id": ""})}
            if work.workflow.attempt_no == 1:
                return gds.native_text("awaiting_answer", "discovery", question="Choose a mode.",
                                       choices=("Express", "Facilitative"))
            return gds.native_text("completed", "finalize", artifacts=("gdd.md", "epics.md", "decision-log.md"))

        self.api = self.runtime(adapter)
        publish_brief(fixture_store(self), 0)
        name = "Harbor concept.md"
        task = self.send("start", name)["task"]
        self.wait(self.api, task, "completed")
        turn = self.send("start", name)
        self.assertEqual(turn["artifact_filename"], name)
        child = self.wait(self.api, turn["activity"], "awaiting_answer")
        with self.assertRaises(ProjectError) as changed:
            self.send("start", "Other.md")
        self.assertEqual(changed.exception.code, "operation_conflict")
        resumed = self.resume(self.api, child, "resume", "Express")
        self.wait(self.api, resumed, "completed")
        self.api.close()
        self.start()
        files = {item["native_name"]: item for item in self.items() if item["workflow_id"] == "gds-gdd"}
        self.assertEqual(set(files), {"gdd.md", "epics.md", "decision-log.md"})
        self.assertEqual(files["gdd.md"]["filename"], name)
        self.assertEqual(files["gdd.md"]["operation_id"], "resume")
        for key, item in files.items():
            self.assertIn("# " + key, self.original(item)["markdown"])
            if key != "gdd.md":
                self.assertTrue(item["filename"].startswith(key[:-3] + "-"))
        self.assertEqual(self.send("start", name)["task"]["task_id"], task["task_id"])
        self.assertEqual(calls, ["Tide clock", "Tide clock", "Express"])
        self.assertEqual(self.calls, [])

    def test_replacement_keeps_initial_name_and_thread_on_the_exact_completed_child(self):
        def adapter(work, _):
            if work.task["operation_id"] == "gap":
                raise gds.NativeOutcome("missing_session", "opencode_history_missing")
            work.transition("running", session_id="session-" + work.task["task_id"])
            if work.design_flow:
                return {"text": json.dumps({"project_id": self.harbor["id"], "base_revision": 0,
                                            "workflow_id": "gds-gdd", "mode": "interactive", "source_id": ""})}
            if work.task["operation_id"] == "explicit":
                return gds.native_text("completed", "finalize", artifacts=("gdd.md", "epics.md", "decision-log.md"))
            return gds.native_text("awaiting_answer", "discovery", question="Choose a mode.",
                                   choices=("Express", "Facilitative"))

        self.api = self.runtime(adapter)
        publish_brief(fixture_store(self), 0)
        name = "Harbor concept.md"
        self.wait(self.api, self.send("start", name)["task"], "completed")
        turn = self.send("start", name)
        child = self.wait(self.api, turn["activity"], "awaiting_answer")
        missing = self.wait(self.api, self.resume(self.api, child, "gap", "Express"), "missing_session")
        replacement = self.request(REPLACE_ROUTE, task_id=missing["task_id"], operation_id="gap",
                                   session_id=missing["session_id"], replacement_id="explicit")
        self.wait(self.api, replacement, "completed")
        self.assertNotEqual(child["task_id"], replacement["task_id"])
        files = {item["native_name"]: item for item in self.items() if item["workflow_id"] == "gds-gdd"}
        self.assertEqual(set(files), {"gdd.md", "epics.md", "decision-log.md"})
        self.assertEqual(files["gdd.md"]["filename"], name)
        for item in files.values():
            self.assertEqual(item["task_id"], replacement["task_id"])
            self.assertEqual(self.original(item)["thread_id"], turn["thread_id"])
        self.change("UPDATE executor_history_gap SET replacement_id='unrelated'")
        self.assertTrue(all(item["thread_id"] is None and item["filename"] != name for item in self.items()))

    def test_occupied_or_invalid_display_name_never_dispatches(self):
        self.start()
        self.release("seed")
        item, = self.items()
        target = {key: item[key] for key in ("filename", "version_id", "sha256")}
        self.request(artifact_revisions.ROUTE, operation_id="draft", **target,
                     markdown="# Shore", new_filename="Shore.md")
        for number, name in enumerate(("brief.md", "GDD.md", "EPICS.md", "Domain-Research.md",
                                       item["filename"].upper(), "SHORE.md", "../escape.md", "aux.md", "bad.txt", "")):
            with self.subTest(filename=name), self.assertRaises(ProjectError) as rejection:
                self.send("try-" + str(number), name)
            self.assertEqual(rejection.exception.code, "artifact_name_conflict" if number < 6 else "invalid_name")
        with self.assertRaises(ProjectError):
            self.send("chat", "Chat.md", kind="chat")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.request(project_chat.HISTORY_ROUTE)["threads"], [])

    def test_in_flight_request_blocks_another_claim_and_manual_name_in_the_same_project(self):
        self.start()
        self.release("seed")
        item, = self.items()
        target = {key: item[key] for key in ("filename", "version_id", "sha256")}
        gate = Event()
        started = Event()
        calls = []

        def adapter(work, _):
            work.transition("running", session_id="session-" + work.task["task_id"])
            calls.append(work.task["project_id"])
            started.set()
            if not gate.wait(8):
                raise RuntimeError("Fixture timed out.")
            return {"text": "{}"}

        self.api.adapters["opencode"] = adapter
        self.addCleanup(gate.set)

        def submit(operation):
            try:
                return self.send(operation, operation + ".md")["task"]
            except ProjectError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, ["First", "FIRST"]))
        self.assertTrue(started.wait(5))
        self.assertEqual(results.count("artifact_name_conflict"), 1)
        with self.assertRaises(ProjectError) as conflict:
            self.request(artifact_revisions.ROUTE, operation_id="draft", **target,
                         markdown="# Shore", new_filename="first.md")
        self.assertEqual(conflict.exception.code, "artifact_name_conflict")
        self.assertEqual(calls, [self.harbor["id"]])
        other = self.send("First", "First.md", project=self.clock)
        self.assertEqual(other["task"]["project_id"], self.clock["id"])
        gate.set()

    def test_only_closed_unpublished_research_releases_the_claim_and_keeps_replay(self):
        def unavailable(work, _):
            raise gds.NativeOutcome("retryable", RESEARCH_UNAVAILABLE)

        self.api = self.runtime(unavailable)
        self.change("""UPDATE project SET options=json_set(options,'$.research','enabled')""")
        first = self.send("study", "Tides.md", kind="research")
        blocked = self.wait(self.api, first["task"], "retryable")
        with self.assertRaises(ProjectError) as active:
            self.send("new", "TIDES.md", kind="research")
        self.assertEqual(active.exception.code, "artifact_name_conflict")
        retry = self.resume(self.api, blocked, "retry", "Retry the pinned step.")
        self.wait(self.api, retry, "unavailable")
        new = self.send("new", "TIDES.md", kind="research")
        self.wait(self.api, new["task"], "retryable")
        self.assertNotEqual(first["task"]["task_id"], new["task"]["task_id"])
        replay = self.send("study", "Tides.md", kind="research")
        self.assertEqual(replay["artifact_filename"], "Tides.md")
        self.assertEqual(replay["task"]["task_id"], first["task"]["task_id"])
        with self.assertRaises(ProjectError) as changed:
            self.send("study", "Other.md", kind="research")
        self.assertEqual(changed.exception.code, "operation_conflict")
        with self.assertRaises(ProjectError) as claimed:
            self.send("third", "Tides.md", kind="research")
        self.assertEqual(claimed.exception.code, "artifact_name_conflict")

    def test_named_research_reserves_before_enabling_and_rolls_back_rejection(self):
        self.index.workspace_id = self.workspace.id
        calls = []

        def unavailable(work, _):
            calls.append(work.prompt)
            raise gds.NativeOutcome("retryable", RESEARCH_UNAVAILABLE)

        def skip(operation, generation):
            return project_options.request(self.index, {**self.scope(self.harbor), "scope": "research",
                                           "action": "skip", "operation_id": operation, "generation": generation})

        self.api = self.runtime(unavailable)
        self.change("""UPDATE project SET options=json_set(options,'$.research','enabled')""")
        initial = self.send("study", "Active.md", kind="research")
        self.wait(self.api, initial["task"], "retryable")
        skip("skip", 0)
        observed = {"choice": "skipped", "generation": 1}
        fields = dict(thread_id=initial["thread_id"], previous_operation="study", main=True, kind="research",
                      text="Public tide topic", base_revision=0, operation_id="restart", research_choice=observed)
        for name, overrides, code in (
                ("GDD.md", {}, "artifact_name_conflict"), ("ACTIVE.md", {}, "artifact_name_conflict"),
                ("New.md", {"research_choice": {**observed, "generation": 0}}, "option_changed"),
                ("New.md", {"previous_operation": "stale"}, "session_mismatch")):
            with self.subTest(name=name, error=code), self.assertRaises(ProjectError) as rejected:
                self.request(project_chat.SEND_ROUTE, **{**fields, **overrides}, artifact_filename=name)
            self.assertEqual(rejected.exception.code, code)
            state = self.request(EVENTS_ROUTE)["option_state"]
            self.assertEqual(state["choices"]["research"], observed)
            self.assertEqual(len(state["history"]), 1)
        self.assertEqual(calls, ["Tide clock"])
        accepted = self.request(project_chat.SEND_ROUTE, **fields, artifact_filename="New.md")["turn"]
        self.wait(self.api, accepted["task"], "retryable")
        state = self.request(EVENTS_ROUTE)["option_state"]
        self.assertEqual(state["choices"]["research"], {"choice": "enabled", "generation": 2})
        self.assertTrue(state["research_task"]["current"])
        self.assertEqual(state["history"][0]["action"], "restart")
        skip("later", 2)
        replay = self.request(project_chat.SEND_ROUTE, **fields, artifact_filename="New.md")["turn"]
        self.assertEqual(replay["task"]["task_id"], accepted["task"]["task_id"])
        self.assertEqual(self.request(EVENTS_ROUTE)["option_state"]["choices"]["research"],
                         {"choice": "skipped", "generation": 3})
        self.assertEqual(calls, ["Tide clock", "Public tide topic"])

    def test_research_uses_only_the_topic_and_keeps_its_own_receipt(self):
        observed = []

        def adapter(work, _):
            work.transition("running", session_id="research")
            observed.append((work.prompt, work.workflow.initial_prompt))
            return {"text": json.dumps({
                "state": "awaiting_answer", "step": work.workflow.steps[0], "question": "Confirm the scope?",
                "proposed_topic": work.workflow.initial_prompt, "choices": ["C"],
                    "stage_output": "## Game Domain Research Scope Confirmation\nTest topic.",
                "artifacts": [], "records": [], "citations": [],
            })}

        self.api = self.runtime(adapter)
        self.change("""UPDATE project SET options=json_set(options,'$.research','enabled')""")
        turn = self.send("study", "Private title.md", kind="research")
        self.wait(self.api, turn["task"], "awaiting_answer")
        self.assertEqual(observed, [("Tide clock", "Tide clock")])
        with self.index.project_observation("Harbor", self.harbor["id"]) as (db, *_):
            labels = artifact_names.primary_labels(db, (self.workspace.id, self.harbor["id"]))
            self.assertEqual(labels, {turn["task"]["task_id"]: "Private title.md"})
        self.assertEqual(self.request(EVENTS_ROUTE)["option_state"]["research_task"]["topic"], "Tide clock")
        self.assertEqual(self.send("study", "Private title.md", kind="research")["artifact_filename"],
                         "Private title.md")
