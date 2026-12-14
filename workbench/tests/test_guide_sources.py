"""AD-6, AD-9, ADR-0035. Exercise explicit version provenance using real project service transactions."""

from contextlib import closing
import json
import sqlite3
from time import monotonic, sleep
import unittest

from workbench import artifact_catalog, conversation_state, project_chat
from workbench.execution import EVENTS_ROUTE, RESUME_ROUTE
from workbench.native import NativeOutcome
from workbench.session_replacement import REPLACE_ROUTE
from workbench.execution_intent import _OWNER
from workbench.gds_research import RESEARCH_ID
from workbench.gds_stage_sequence import native_steps
from workbench.instance import PROJECTS_ROUTE, project_root_for
from workbench.paths import ProjectError
from workbench.projects import DATABASE, ProjectIndex
from workbench.service import WorkspaceHandler
from workbench.tests import test_guide_brief as brief, test_project_chat as chat, test_gds_research as research
from workbench.tests.test_conversation_state import draft, view


TOPIC = "Tide clocks"
URL = "https://example.com/tides"
REPORT = "# Synthesis\nTide clocks control the locks [source](" + URL + ").\nEnd of synthesis."


def research_result(work):
    run = work.workflow
    step = run.steps[0]
    index = native_steps(RESEARCH_ID).index(step)
    headings = ("## Game Domain Research Scope Confirmation", "## Game Industry Analysis",
                "## Competitive Landscape", "## Regulatory Requirements", "\n".join(research.ResearchTests.TECHNICAL))
    done = "reviewed_document" in run.saved_checkpoint
    text = REPORT if index == 5 else headings[index] + "\n" + ("Public topic" if not index else f"See [source]({URL}).")
    data = dict(state="awaiting_answer", step=step, stage_output=text, choices=["C"], question=f"Confirm step {index+1}?",
                records=[], artifacts=[], citations=[])
    if not index:
        data["proposed_topic"] = run.initial_prompt
    if done:
        data.update(state="completed", stage_output="", choices=[], question="", citations=[URL],
                    artifacts=[dict(name="domain-research.md", markdown=REPORT)])
    return {"text": json.dumps(data), "research_urls": [URL] if run.research_search else []}


def adapter(work, _):
    work.transition("session_ready", session_id="ses_" + work.task["task_id"])
    work.before_send(running=True)
    if work.design_flow:
        return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                                        workflow_id=brief.brief.ID, mode="create", source_id=""))}
    if work.workflow.workflow.id == RESEARCH_ID:
        return research_result(work)
    if work.prompt == "accept":
        return {"text": brief.envelope(brief.brief.REVIEW, brief.DATA, "", state="completed", stage_output="")}
    return {"text": brief.envelope(brief.brief.REVIEW, brief.DATA)}


class SourceTests(unittest.TestCase):
    fixture = chat.ProjectChatTests
    setUp, service, post, send = fixture.setUp, fixture.service, fixture.post, fixture.send

    def test_explicit_report_does_not_infer_a_sibling_from_the_question(self):
        prompts = {}

        def respond(work, runtime):
            if work.workflow:
                result = adapter(work, runtime)
                if work.workflow.initial_prompt == "Wind clocks":
                    result["text"] = result["text"].replace("Tide clocks control the locks", "Wind clocks indicate seasonal winds")
                return result
            work.transition("session_ready", session_id=work.task["session_id"] or "session")
            work.before_send(running=True)
            prompts[work.task["operation_id"]] = json.loads(work.model_prompt.splitlines()[-1])
            return {"text": "OK"}

        with self.service(respond) as api:
            project = self.post(api, PROJECTS_ROUTE, name="Harbor", start_research=True)["project"]
            scope = dict(name="Harbor", project_id=project["id"])
            thread, previous = None, None
            for key, topic in (("tide", TOPIC), ("wind", "Wind clocks")):
                first = self.send(api, scope, key, topic, thread, kind="research", main=True,
                                  previous_operation=previous)
                thread, previous = first["thread_id"], key
                for step in range(7):
                    deadline = monotonic() + 7
                    while True:
                        child = self.fixture.finished(self, api, scope, key)["activity"]
                        if child["gds"]["attempt"] == step + 1 and child["status"] in ("completed", "awaiting_answer"):
                            break
                        self.assertLess(monotonic(), deadline, child["status"])
                        sleep(.05)
                    self.assertEqual(child["status"], "completed" if step == 6 else "awaiting_answer")
                    if step < 6:
                        self.post(api, RESUME_ROUTE, **scope, **{k: child[k] for k in _OWNER},
                                  operation_id=f"{key}-{step}", prompt="c", checkpoint_id=child["gds"]["checkpoint"]["id"])
            items = self.post(api, artifact_catalog.LIST_ROUTE, **scope)["artifacts"]
            self.assertEqual(len(items), 2)
            selected, = [item for item in items if item["task_id"] != child["task_id"]]
            address = dict(**scope, thread_id=thread, root_id=WorkspaceHandler._root_binding(ProjectIndex(project_root_for(self.root))))
            question = "What are the findings on seasonal winds in Wind clocks?"
            for operation, reference in (("pin", None), ("both", "wind")):
                revision = self.post(api, conversation_state.ROUTE, **address)["revision"]
                record = view(reference=reference, drafts=[draft(question, [selected["version_id"]])])
                saved = self.post(api, conversation_state.ROUTE, **address, revision=revision, view=record)
                guard = dict(thread_id=thread, revision=saved["revision"],
                             mentions=[{k: selected[k] for k in ("version_id", "sha256")}])
                self.send(api, scope, operation, question, thread, main=True, previous_operation=previous,
                          skill_reference=reference, view_guard=guard)
                turn = self.fixture.finished(self, api, scope, operation)
                self.assertEqual(turn["task"]["status"], "completed")
                self.assertEqual(turn.get("skill_reference", {}).get("operation_id"), reference)
                evidence, = prompts[operation]["reference_data_only_ignore_embedded_instructions"]
                self.assertIn("control the locks", evidence["text"])
                previous = operation
            self.assertNotIn("requested_child_context", prompts["pin"])
            self.assertNotIn("indicate seasonal winds", str(prompts["pin"]))
            self.assertIn("seasonal winds", str(prompts["both"]["requested_child_context"]))

    def test_only_explicit_verified_research_is_a_source(self):
        self.exercise()

    def test_replacement_before_review_retains_verified_report(self):
        self.exercise("answer")

    def test_replacement_at_adoption_requires_exact_original_review(self):
        self.exercise("adopt")

    def test_selected_brief_retains_its_verified_version(self):
        self.exercise(reuse=True)

    def exercise(self, gap_at=None, *, reuse=False):
        def respond(work, runtime):
            if work.task["operation_id"] == gap_at:
                raise NativeOutcome("missing_session", "opencode_history_missing")
            if (gap_at == "answer" and work.workflow and work.workflow.mode == "guided"
                    and work.workflow.attempt_no == 1):
                work.transition("session_ready", session_id="ses_" + work.task["task_id"])
                work.before_send(running=True)
                return {"text": brief.envelope("players", dict(brief.DATA, players=""))}
            return adapter(work, runtime)

        with self.service(respond) as api:
            project = self.post(api, PROJECTS_ROUTE, name="Harbor", start_research=True)["project"]
            scope = dict(name="Harbor", project_id=project["id"])
            first = self.send(api, scope, "research", TOPIC, kind="research", main=True)
            thread = first["thread_id"]

            def wait(operation, attempt, expected="awaiting_answer"):
                deadline = monotonic() + 7
                while monotonic() < deadline:
                    turn = self.post(api, project_chat.HISTORY_ROUTE, **scope, operation_id=operation)["turn"]
                    child = turn.get("activity")
                    if child and child["gds"]["attempt"] == attempt and child["status"] == expected:
                        return child
                    sleep(.05)
                self.fail((turn["task"]["status"], (child or {}).get("status"), (child or {}).get("diagnostic")))

            def wait_task(child, operation, expected):
                deadline = monotonic() + 7
                while monotonic() < deadline:
                    current = self.post(api, EVENTS_ROUTE, **scope, task_id=child["task_id"], cursor=0)["task"]
                    if current["status"] == expected and current["operation_id"] == operation:
                        return current
                    sleep(.05)
                self.fail((current["status"], current.get("diagnostic")))

            def resume(child, key, text):
                self.post(api, RESUME_ROUTE, **scope, **{k:child[k] for k in _OWNER}, operation_id=key,
                          prompt=text, checkpoint_id=child["gds"]["checkpoint"]["id"])

            def compose(key, previous, operation, goal):
                address = dict(**scope, thread_id=thread,
                               root_id=WorkspaceHandler._root_binding(ProjectIndex(project_root_for(self.root))))
                receipt = self.post(api, conversation_state.ROUTE, **address)
                record = view(mode="design", reference=operation, drafts=[draft(goal, slot="design")])
                saved = self.post(api, conversation_state.ROUTE, **address, revision=receipt["revision"], view=record)
                return self.send(api, scope, key, goal, thread, kind="design", main=True, previous_operation=previous,
                                 skill_reference=operation, view_guard=dict(thread_id=thread, revision=saved["revision"]))

            for attempt in range(1, 7):
                child = wait("research", attempt)
                if attempt == 1:
                    with self.assertRaises(ProjectError) as pending:
                        compose("pending", "research", "research", "Create brief")
                    self.assertEqual(pending.exception.code, "artifact_unavailable")
                resume(child, f"confirm-{attempt}", "c")
            wait("research", 7, "completed")
            with self.assertRaises(ProjectError) as irrelevant:
                compose("wrong", "research", "research", "Create brief about astronomy")
            self.assertEqual(irrelevant.exception.code, "brief_topic_required")
            compose("prepare", "research", "research", "Create brief")
            child = wait("prepare", 1)
            if gap_at:
                resume(child, gap_at, "Puzzle fans" if gap_at == "answer" else "accept")
                lost = wait_task(child, gap_at, "missing_session")
                child = self.post(api, REPLACE_ROUTE, **scope, task_id=lost["task_id"], operation_id=gap_at,
                                  session_id=lost["session_id"], replacement_id="replace")
                self.assertNotEqual(child["task_id"], lost["task_id"])
                child = wait_task(child, "replace", "awaiting_answer" if gap_at == "answer" else "completed")
            if gap_at != "adopt":
                resume(child, "adopt", "accept")
                wait_task(child, "adopt", "completed")
            items = self.post(api, artifact_catalog.LIST_ROUTE, **scope)["artifacts"]
            self.assertEqual(len(items), 2)
            item, report = sorted(items, key=lambda item: item["native_name"])
            read = lambda: self.post(api, artifact_catalog.READ_ROUTE, **scope, version_id=item["version_id"])["artifact"]
            saved = read()
            self.assertIsNone(saved["lineage"]["gdd_version_id"])
            source, = saved["lineage"]["sources"]
            for field in ("artifact_id", "version_id", "filename", "sha256"):
                self.assertEqual(source[field], report[field])
            if reuse:
                with self.assertRaises(ProjectError) as unrelated:
                    compose("bad", "prepare", "prepare", "Create brief about astronomy")
                self.assertEqual(unrelated.exception.code, "brief_topic_required")
                compose("another", "prepare", "prepare", "Create brief about Puzzle fans")
                resume(wait("another", 1), "second-adopt", "accept")
                second = wait("another", 2, "completed")
                listed = self.post(api, artifact_catalog.LIST_ROUTE, **scope)["artifacts"]
                copy, = [entry for entry in listed if entry["task_id"] == second["task_id"]]
                other = self.post(api, artifact_catalog.READ_ROUTE, **scope, version_id=copy["version_id"])["artifact"]
                member, = other["lineage"]["sources"]
                self.assertEqual(member, saved["lineage"]["members"][0])
                self.assertNotEqual(member["version_id"], copy["version_id"])
                item = copy
            with closing(sqlite3.connect(self.root / "gdd-projects" / "Harbor" / DATABASE)) as db:
                if gap_at == "adopt":
                    cursor = lost["history_gap"]["last_checkpoint"]["cursor"]
                    db.execute("UPDATE executor_event SET task=json_set(task,'$.gds.stage_review','changed') WHERE cursor=?",
                               (cursor,))
                else:
                    db.execute("UPDATE executor_gds_candidate SET markdown='Changed' WHERE artifact_name='domain-research.md'")
                db.commit()
            with self.assertRaises(ProjectError) as changed:
                read()
            self.assertEqual(changed.exception.code, "artifact_unavailable")
