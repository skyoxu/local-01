"""AD-8 scoped reads and conditional saves over the actual HTTP boundaries. ADR-0035."""

import json
import unittest
from unittest.mock import patch

from workbench import artifact_catalog, conversation_state as views, project_chat, project_chat_branch, shared_tests
from workbench.instance import PROJECTS_ROUTE
from workbench.invited_tests import GatewayFixture
from workbench.paths import ProjectError
from workbench.tests.artifact_catalog_edge import adapter_for, controlled_fork, seed, until
from workbench.tests.operation_edge import seed_standalone
from workbench.tests.test_project_chat import ChatFixtureRegistry


def view(**kwargs):
    return dict({"mode": "chat", "discussion": False, "right_open": True, "panel": "summary",
                 "selected": None, "hidden": [], "reference": None, "drafts": []}, **kwargs)


def draft(text="", versions=(), slot="chat", child=None, checkpoint=None):
    return dict(text=text, versions=list(versions), slot=slot, child=child, checkpoint=checkpoint)


class ConversationStateTests(GatewayFixture, unittest.TestCase):
    prepare = shared_tests.SharedTests.prepare

    def seed(self):
        self.calls = []
        self.desktop.execution.adapters = {"opencode": adapter_for(self.calls)}
        self.desktop.execution.gds = ChatFixtureRegistry()
        self.instance = self.desktop.instance
        self.scope, self.threads = seed(self.instance)
        self.desktop.rounds.enter(self.desktop.rounds.epoch, "a"*64)
        self.remote = self.browser()
        listing = json.loads(self.request(PROJECTS_ROUTE, **self.remote))
        self.root = listing["root_id"]
        self.address = dict(self.scope, root_id=self.root, thread_id=self.threads["A"])

    def state(self, **kwargs):
        return self.instance.request("POST", views.ROUTE, dict(self.address, **kwargs))

    def denied(self, code, **kwargs):
        with self.assertRaises(ProjectError) as caught:
            self.state(**kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_release_unregistered_child_never_edits_the_view_or_releases_a_registered_operation(self):
        self.seed()
        self.instance.request("POST", project_chat.SEND_ROUTE, dict(
            **self.scope, thread_id=self.threads["A"], text="Brief B", kind="design", main=True,
            base_revision=0, operation_id="design", previous_operation="seed-A"))
        until(lambda: "brief-B" in self.calls and not self.desktop.execution.running)
        saved = view(panel="child", selected="design", drafts=[draft("idea", [], "child", "design")])
        self.state(view=saved, revision=0)
        self.denied("operation_conflict", settle_child="design", view=saved, revision=1)
        self.denied("operation_conflict", settle_child="lost", view=view(), revision=1)
        self.assertEqual(self.state()["revision"], 1)
        ack = self.state(settle_child="lost", view=saved, revision=1)
        self.assertEqual((ack["revision"], ack["settled"]), (2, "lost"))
        self.assertEqual(self.state(settle_child="lost", view=saved, revision=1), ack)
        self.assertEqual(self.state()["view"], saved)
        self.denied("operation_conflict", view=view(), revision=1)

    def test_unavailable_design_pin_cannot_be_inserted_or_silently_replaced(self):
        self.seed()
        pin = dict(version_id="a" * 64, sha256="1" * 64)
        selected = view(mode="design", design_inputs={"brief": pin})
        self.denied("invalid_request", revision=0, view=view(design_inputs={"brief": {"version_id": pin["version_id"]}}))
        self.denied("artifact_unavailable", revision=0, view=selected)
        with patch.object(views.guide_inputs, "choices", return_value={"briefs": [pin]}):
            self.state(view=selected, revision=0)
        receipt = self.state()
        self.assertEqual(receipt["view"], selected)
        self.assertIn("artifact_unavailable", receipt["issues"])
        self.assertIsNone(self.state(thread_id=self.threads["B"])["view"])
        self.state(revision=1, view=dict(selected, mode="chat"))
        self.assertEqual(self.calls, ["chat-A", "chat-B"])

    def test_operator_only_revision_and_empty_exit(self):
        self.seed()
        initial = self.state()
        self.assertEqual(initial["revision"], 0)
        self.assertIsNone(initial["view"])
        with self.desktop.project_index().project_observation("Harbor") as (db, *_):
            self.assertFalse(views._present(db, "conversation_view"))
        active = view(mode="design", discussion=True, drafts=[draft("local")])
        receipt = self.state(view=active, revision=0)
        self.assertEqual(receipt, self.state(view=active, revision=0))
        closed = view(right_open=False)
        saved = self.state(view=closed, revision=1)
        self.assertEqual(saved["revision"], 2)
        self.denied("operation_conflict", view=active, revision=1)
        self.denied("operation_conflict", view=active, revision=0)
        self.assertEqual(self.state(), saved)
        self.assertIsNone(self.state(thread_id=self.threads["B"])["view"])
        for body in (self.address, dict(self.address, view=active, revision=2)):
            result = self.request(views.ROUTE, 403, body, **self.remote)
            self.assertEqual(json.loads(result)["error"]["code"], "observer_only")
            self.assertNotIn(b"local input", result)
        self.assertEqual(self.calls, ["chat-A", "chat-B"])

    def test_selection_and_verified_cursor_are_private_and_not_updated_by_polls(self):
        self.seed()
        self.state(thread_id=self.threads["B"], remember=True)

        def saved():
            from workbench.operation_rounds import LOCAL
            with self.desktop.project_index().project_observation("Harbor") as (db, *_):
                return views.position(db, (self.workspace.id, self.scope["project_id"]), LOCAL)

        prior = saved()
        self.assertEqual(prior["thread_id"], self.threads["B"])
        self.state()
        address = {k:v for k,v in self.address.items() if k != "thread_id"}
        with self.desktop.project_index().project_observation("Harbor") as (db, *_):
            cursor = db.execute("SELECT max(cursor) FROM executor_event").fetchone()[0]
        for value in [cursor, 0]:
            self.instance.request("POST", views.ROUTE, dict(address, cursor=value))
            self.assertEqual(saved(), dict(prior, cursor=cursor))
        with self.assertRaises(ProjectError) as error:
            self.instance.request("POST", views.ROUTE, dict(address, cursor=cursor+1))
        self.assertEqual(error.exception.code, "invalid_request")
        listing = json.loads(self.request(PROJECTS_ROUTE, **self.remote))
        self.assertTrue(all("resume" not in p.get("navigation", {}) for p in listing["projects"]))
        self.request(views.ROUTE, 403, dict(address, cursor=cursor), **self.remote)
        self.request(views.ROUTE, 403, dict(self.address, remember=True), **self.remote)
        self.assertEqual(saved(), dict(prior, cursor=cursor))
        self.assertEqual(self.calls, ["chat-A", "chat-B"])

    def test_navigation_checks_operator_outside_sql_and_refuses_expired_result(self):
        from contextlib import contextmanager
        from workbench import navigation, operation_access
        from workbench.operation_rounds import LOCAL

        self.seed()
        self.state(remember=True)
        index = self.desktop.project_index()
        original = index.project_observation
        events = []

        @contextmanager
        def reader(*args, **kwargs):
            with original(*args, **kwargs) as state:
                events.append("reading")
                yield state
            events.append("closed")

        def verify(*, write=False):
            self.assertNotEqual(events[-1:] or None, ["reading"])
            events.append("recheck" if write else "before")
            if write:
                raise ProjectError("round_ended", "Expired operator.")
            return True

        rows = index.scan(visible_only=True)
        with patch.object(operation_access, "participation") as participant, patch.object(
                index, "project_observation", reader):
            participant.return_value.subject = LOCAL
            participant.return_value.check.side_effect = verify
            with self.assertRaises(ProjectError) as denied:
                navigation.attach(index, rows)
        self.assertEqual(denied.exception.code, "round_ended")
        self.assertEqual(events, ["before", "reading", "closed", "reading", "closed", "recheck"])

    def test_wrong_owner_and_input_matrix(self):
        self.seed()
        self.denied("root_changed", root_id="stale")
        self.denied("project_changed", name="Clock")
        self.denied("unknown_chat_thread", thread_id="f" * 32)
        self.denied("unknown_chat_thread", thread_id="")
        for data in (view(mode="unknown"), view(right_open="yes"), view(panel="child"),
                     view(drafts=[draft(), draft()]), view(drafts=[draft(child="other")]),
                     view(drafts=[draft(versions=["invalid"])]), view(session_id="invalid")):
            self.denied("invalid_request", revision=0, view=data)
        self.denied("artifact_unavailable", revision=0, view=view(drafts=[draft(versions=["0"*64])]))
        self.denied("session_mismatch", revision=0, view=view(selected="seed-A"))
        self.denied("invalid_request", view=view(), revision=False)
        self.assertIsNone(self.state()["view"])

    def test_provisional_slots_and_first_receipt(self):
        self.seed()
        clock = self.desktop.project_index().open("Clock")["project"]
        target = dict(name="Clock", project_id=clock["id"])
        original = view(mode="design", drafts=[draft("Tide B"), draft("keep", slot="research")])
        self.state(**target, thread_id="", view=original, revision=0)
        self.state(**target, thread_id=None, view=view(right_open=False), revision=0)
        turn = self.instance.request("POST", project_chat.SEND_ROUTE, dict(
            **target, main=True, thread_id=None, base_revision=0, text="Tide B", operation_id="first",
            view_guard={"thread_id": "", "revision": 1}))["turn"]
        until(lambda: not self.desktop.execution.running)
        moved = self.state(**target, thread_id=turn["thread_id"])
        self.assertEqual(moved["view"]["drafts"], original["drafts"][1:])
        self.assertFalse(self.state(**target, thread_id=None)["view"]["right_open"])
        self.denied("unknown_chat_thread", **target, thread_id="")

    def test_exact_versions_child_and_fork(self):
        self.seed()
        self.instance.request("POST", project_chat.SEND_ROUTE, dict(
            **self.scope, thread_id=self.threads["A"], text="Brief B", kind="design", main=True,
            base_revision=0, operation_id="design", previous_operation="seed-A"))
        until(lambda: "brief-B" in self.calls and not self.desktop.execution.running)
        item, = self.instance.request("POST", artifact_catalog.LIST_ROUTE, self.scope)["artifacts"]
        version = item["version_id"]
        saved = view(panel="child", selected="design", reference="design",
                     drafts=[draft(versions=[version]), draft("query", [version], "child", "design")])
        receipt = self.state(view=saved, revision=0)
        self.assertEqual(receipt["children"][0]["task_id"], item["task_id"])
        self.assertEqual(self.state(locate_task=item["task_id"])["owner"]["id"], "design")
        self.denied("session_mismatch", thread_id=self.threads["B"], locate_task=item["task_id"])
        self.assertEqual(receipt["references"][0]["filename"], item["filename"])
        self.assertEqual(self.state(), receipt)
        self.denied("session_mismatch", thread_id=self.threads["B"], view=saved, revision=0)
        with patch("workbench.opencode_fork.fork", controlled_fork):
            branch = self.instance.request("POST", project_chat_branch.ROUTE, dict(
                **self.scope, thread_id=self.threads["A"], anchor_operation="seed-A", operation_id="fork"))
        self.assertIsNone(self.state(thread_id=branch["thread_id"])["view"])
        self.denied("session_mismatch", thread_id=branch["thread_id"], view=saved, revision=0)
        with patch.object(views.artifact_revisions, "history", return_value=({}, 1)):
            restored = self.state()
            self.assertEqual(restored["issues"], ["artifact_unavailable"])
            self.assertEqual(restored["view"], saved)
        self.assertEqual(self.calls, ["chat-A", "chat-B", "design-B", "brief-B"])

    def test_external_task_bound_to_main_and_checkpoint(self):
        self.seed()
        task, _ = seed_standalone(self.desktop, self.scope, self.calls)
        def sample(point):
            return view(panel="child", selected=task, drafts=[draft("edit", [], "child", task, point)])
        self.denied("gds_checkpoint_mismatch", revision=0, view=sample("wrong"))
        self.denied("session_mismatch", revision=0, view=sample(None), thread_id=self.threads["B"])
        with self.desktop.project_index().project_observation("Harbor") as (db, *_):
            point = json.loads(db.execute("SELECT checkpoint FROM executor_gds WHERE task_id=?", (task,)).fetchone()[0])
        self.assertTrue(self.state(locate_task=task)["owner"]["external"])
        self.denied("session_mismatch", thread_id=self.threads["B"], locate_task=task)
        result = self.state(revision=0, view=sample(point["id"]))
        self.assertEqual(result["children"][0]["checkpoint"], point["id"])
        self.assertEqual(result, self.state())

    def test_delayed_send_cannot_move_a_different_tab_or_unbound_legacy_view(self):
        self.seed()
        self.state(thread_id=None, revision=0, view=view(drafts=[draft("Old A")]))
        newer = self.state(thread_id=None, revision=1, view=view(drafts=[draft("New B")]))
        body = dict(**self.scope, thread_id=None, base_revision=0, text="Old A", operation_id="late")
        for slot, revision in [(None, 1), (None, 2), ("", 2), (self.threads["B"], 2)]:
            with self.assertRaises(ProjectError) as error:
                self.instance.request("POST", project_chat.SEND_ROUTE,
                                      dict(body, view_guard=dict(thread_id=slot, revision=revision)))
            self.assertEqual(error.exception.code, "operation_conflict")
            self.assertEqual(self.state(thread_id=None), newer)
        self.assertEqual(self.calls, ["chat-A", "chat-B"])
        self.instance.request("POST", project_chat.SEND_ROUTE, body)
        until(lambda: not self.desktop.execution.running)
        self.assertEqual(self.state(thread_id=None), newer)
        self.assertEqual(self.calls, ["chat-A", "chat-B", "chat-A"])

    def test_existing_send_consumes_exact_draft_once_even_if_the_response_was_lost(self):
        self.seed()
        thread = self.threads["A"]
        keep = draft("keep", slot="design")
        self.state(revision=0, view=view(drafts=[draft("More B"), keep]))
        body = dict(**self.scope, thread_id=thread, main=True, previous_operation="seed-A",
                    base_revision=0, text="More B", operation_id="receipt",
                    view_guard=dict(thread_id=thread, revision=1))
        original = self.instance.request("POST", project_chat.SEND_ROUTE, body)
        until(lambda: not self.desktop.execution.running)
        self.assertEqual(self.state()["view"]["drafts"], [keep])
        self.assertEqual(original["view_revision"], 2)
        newer = self.state(revision=2, view=view(drafts=[draft("More B"), keep]))
        replay = self.instance.request("POST", project_chat.SEND_ROUTE, body)
        self.assertEqual(replay["turn"]["operation_id"], "receipt")
        self.assertEqual(self.state(), newer)
        self.assertEqual(self.calls, ["chat-A", "chat-B", "chat-B"])

    def test_independent_answer_history_excludes_bootstrap_and_discussion(self):
        from workbench.execution import EVENTS_ROUTE, RESUME_ROUTE
        from workbench.execution_intent import _OWNER
        from workbench.tests.test_gds_execution import native_text

        self.seed()
        task, _ = seed_standalone(self.desktop, self.scope, self.calls)

        def read():
            return self.instance.request("POST", EVENTS_ROUTE, dict(**self.scope, task_id=task, cursor=0))

        def next_question(work, _):
            work.transition("session_ready", session_id=work.task["session_id"])
            work.before_send(running=True)
            return native_text("awaiting_answer", "pillars", question="Which pillars?")

        self.desktop.execution.adapters = {"opencode": next_question}
        before = read()["task"]
        self.assertEqual(before["replies"], [])
        self.instance.request("POST", RESUME_ROUTE, dict(
            **self.scope, **{k: before[k] for k in _OWNER}, operation_id="answer", prompt="Facilitative",
            checkpoint_id=before["gds"]["checkpoint"]["id"]))
        until(lambda: not self.desktop.execution.running)
        after = read()
        self.assertEqual(after["task"]["gds"]["checkpoint"]["question"], "Which pillars?")
        self.assertEqual(after["task"]["replies"], [{"operation_id": "answer", "text": "Facilitative"}])
        self.assertEqual([m["text"] for m in after["discussion"]], ["Standalone discussion"])

    def test_unavailable_child_is_readable_but_cannot_be_modified_or_rebound(self):
        self.seed()
        self.instance.request("POST", project_chat.SEND_ROUTE, dict(
            **self.scope, thread_id=self.threads["A"], text="Brief B", kind="design", main=True,
            base_revision=0, operation_id="design", previous_operation="seed-A"))
        until(lambda: not self.desktop.execution.running)
        item, = self.instance.request("POST", artifact_catalog.LIST_ROUTE, self.scope)["artifacts"]
        original = draft("still readable", [item["version_id"]], "child", "design")
        self.state(revision=0, view=view(selected="design", panel="child", drafts=[original]))
        with patch.object(views, "_child", return_value=None):
            self.assertEqual(self.state()["issues"], ["missing_child"])
            updated = view(drafts=[draft("current"), original])
            saved = self.state(revision=1, view=updated)
            self.assertEqual(saved["view"], updated)
            for changed in (dict(original, text="rewrite"), dict(original, versions=[]),
                            dict(original, child="other"), dict(original, checkpoint="fake")):
                self.denied("session_mismatch", revision=2, view=view(drafts=[changed]))
            for changes in (dict(reference="design"), dict(selected="design"), dict(hidden=["design"]),
                            dict(drafts=[]), dict(drafts=[original, dict(original, child="fake")])):
                self.denied("session_mismatch", revision=2, view=dict(updated, **changes))
            self.denied("session_mismatch", revision=0, thread_id=self.threads["B"], view=updated)
            self.assertEqual(self.state(), saved)

    def test_guarded_child_registration_consumes_only_the_exact_slot_and_replays_before_revision_checks(self):
        from workbench.execution import EVENTS_ROUTE, RESUME_ROUTE
        from workbench.execution_intent import _OWNER
        from workbench.tests.test_gds_execution import native_text

        self.seed()
        task, _ = seed_standalone(self.desktop, self.scope, self.calls)
        card = self.instance.request("POST", EVENTS_ROUTE, dict(**self.scope, task_id=task, cursor=0))["task"]
        point = card["gds"]["checkpoint"]["id"]
        question = draft("Facilitative", [], "child", task, point)
        aside = draft("A different idea", [], "child", task)
        keep = draft("Keep this")
        self.state(revision=0, view=view(selected=task, panel="child", drafts=[question, aside]))
        latest = self.state(revision=1, view=view(selected=task, panel="child", drafts=[question, aside, keep]))
        chat = dict(**self.scope, thread_id=None, child_task_id=task, previous_operation="independent-message",
                    text=aside["text"], base_revision=0, operation_id="new-discussion")
        reply = dict(**self.scope, **{k: card[k] for k in _OWNER}, operation_id="answer",
                     prompt=question["text"], checkpoint_id=point)
        guard = dict(thread_id=self.threads["A"], child=task, revision=2, checkpoint=None)
        before = list(self.calls)
        for route, body, slot in [(project_chat.SEND_ROUTE, chat, guard),
                                  (RESUME_ROUTE, reply, dict(guard, checkpoint=point))]:
            for change, code in [({"revision": 1}, "operation_conflict"),
                                 ({"child": "wrong"}, "session_mismatch"),
                                 ({"checkpoint": "bad"}, "session_mismatch")]:
                with self.assertRaises(ProjectError) as error:
                    self.instance.request("POST", route, dict(body, view_guard=dict(slot, **change)))
                self.assertEqual(error.exception.code, code)
            key = "prompt" if route == RESUME_ROUTE else "text"
            with self.assertRaises(ProjectError) as error:
                self.instance.request("POST", route, dict(body, view_guard=slot, **{key: "Different"}))
            self.assertEqual(error.exception.code, "operation_conflict")
            self.assertEqual(self.state(), latest)
            self.assertEqual(self.calls, before)

        def adapter(work, _):
            work.transition("session_ready", session_id=work.task["session_id"])
            work.before_send(running=True)
            self.calls.append(work.task["operation_id"])
            if work.workflow:
                return native_text("awaiting_answer", "pillars", question="Which pillars?")
            return {"text": "Not an answer"}

        self.desktop.execution.adapters = {"opencode": adapter}
        chat.update(view_guard=guard)
        self.assertEqual(self.instance.request("POST", project_chat.SEND_ROUTE, chat)["view_revision"], 3)
        until(lambda: not self.desktop.execution.running)
        self.assertEqual(self.state()["view"]["drafts"], [question, keep])
        next_aside = dict(aside, text="Newer")
        newer = self.state(revision=3, view=view(selected=task, drafts=[question, keep, next_aside]))
        self.instance.request("POST", project_chat.SEND_ROUTE, chat)
        self.assertEqual(self.state(), newer)
        reply.update(view_guard=dict(guard, checkpoint=point, revision=4))
        self.assertEqual(self.instance.request("POST", RESUME_ROUTE, reply)["view_revision"], 5)
        until(lambda: not self.desktop.execution.running)
        final = self.state()
        self.assertEqual(final["view"]["drafts"], [keep, next_aside])
        self.instance.request("POST", RESUME_ROUTE, reply)
        self.assertEqual(self.state(), final)
        self.assertEqual(self.calls, before + ["new-discussion", "answer"])

    def test_first_send_migrates_only_its_provisional_position_without_reordering_projects(self):
        from workbench.operation_rounds import LOCAL
        self.seed()
        target = dict(name="Clock", project_id=self.desktop.project_index().open("Clock")["project"]["id"])
        def position(scope):
            with self.desktop.project_index().project_observation(scope["name"]) as (db, *_):
                return views.position(db, (self.workspace.id, scope["project_id"]), LOCAL)
        def attachment(work, _):
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            self.calls.append(work.task["operation_id"])
            return {"text": "Noted."}
        self.desktop.execution.adapters = {"opencode": attachment}
        initial = self.state(**target, thread_id="", remember=True)
        self.assertIsNone(initial["view"])
        first = position(target)
        self.state(remember=True)
        latest = position(self.scope)
        self.assertLess(int(first["selected"]), int(latest["selected"]))
        for slot, name in [("", "first-file"), (None, "second-file"), (None, "moved-away")]:
            if slot is None:
                revision = self.state(**target, thread_id=slot, remember=True)["revision"]
                self.state(**target, thread_id=slot, revision=revision, view=view(right_open=False))
                if name == "moved-away":
                    self.state(**target, thread_id=previous, remember=True)
                first = position(target)
            revision = self.state(**target, thread_id=slot)["revision"]
            body = dict(**target, thread_id=None, text="", base_revision=0, operation_id=name,
                        attachment=dict(filename="sample.txt", content_base64="VGhlIHRpZGU="),
                        view_guard=dict(thread_id=slot, revision=revision))
            if slot == "":
                body["main"] = True
            self.instance.request("POST", project_chat.SEND_ROUTE, body)
            until(lambda: not self.desktop.execution.running)
            replay = self.instance.request("POST", project_chat.SEND_ROUTE, body)
            thread = replay["turn"]["thread_id"]
            if name == "first-file":
                created = self.state(**target, thread_id=thread)
                self.assertEqual((created["revision"], created["view"]), (1, view()))
            expected = first if name == "moved-away" else dict(first, thread_id=thread)
            self.assertEqual(position(target), expected)
            self.assertEqual(position(self.scope), latest)
            if slot is None:
                self.assertFalse(self.state(**target, thread_id=expected["thread_id"])["view"]["right_open"])
            previous = thread
        self.assertEqual(self.calls[2:], ["first-file", "second-file", "moved-away"])
