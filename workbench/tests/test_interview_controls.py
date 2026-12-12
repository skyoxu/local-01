"""Project boundaries and resumable interview controls (E04.2, ADR-0011, ADR-0031)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from workbench.intake import IntakeContent, IntakeSubmission
from workbench.interviews import request
from workbench.paths import ProjectError
from workbench.projects import ProjectIndex


class InterviewControlsTests(unittest.TestCase):
    def setUp(self):
        repo_logs = Path(__file__).resolve().parents[2] / "logs"
        root = Path(self.enterContext(TemporaryDirectory(dir=repo_logs, prefix="test-interview-controls-")))
        self.index = ProjectIndex(root / "projects", "test-workspace")
        self.harbor = self.fixture("Harbor")
        self.clock = self.fixture("Clock")

    def fixture(self, name):
        project = self.index.create(name)["project"]
        self.index.submit_intake(name, project["id"], IntakeSubmission(
            "gdd", 0, IntakeContent.txt("design.txt", b"# GDD\n\n## Design pillars\n### Predictable risk\nThe cost is visible before commitment."),
        ))
        return {"name": name, "project_id": project["id"]}

    def start_input(self, scope=None, **changes):
        scope = scope or self.harbor
        state = request(self.index, scope)
        return {**scope, "action": "start", "source_id": state["sources"][0]["id"], "topic": "G3",
                "operation_id": "start", "version": state["version"], "revision": state["revision"], **changes}

    def change(self, state, action, **changes):
        return request(self.index, {**self.harbor, "action": action, "operation_id": action,
                                    "version": state["version"], "revision": state["revision"],
                                    "interview_id": state["interview"]["id"], **changes})

    def assert_rejected(self, code, fields):
        with self.assertRaises(ProjectError) as caught:
            request(self.index, fields)
        self.assertEqual(caught.exception.code, code)

    def test_explicit_start_pause_resume_end_are_isolated_and_durable(self):
        self.assertFalse(request(self.index, self.harbor)["enabled"])
        fields = self.start_input()
        active = request(self.index, fields)
        self.assertTrue(self.index.open("Harbor")["project"]["options"]["interview_enabled"])
        self.assertFalse(request(self.index, self.clock)["enabled"])
        paused = self.change(active, "pause")
        self.index = ProjectIndex(self.index.workspace, self.index.workspace_id)
        recovered = request(self.index, self.harbor)
        self.assertEqual(recovered["interview"], paused["interview"])
        resumed = self.change(recovered, "resume")
        self.assertEqual(resumed["interview"]["id"], active["interview"]["id"])
        self.assertFalse(self.change(resumed, "end")["enabled"])
        self.assertEqual(request(self.index, fields), active)
        self.assertFalse(request(self.index, self.harbor)["enabled"])

    def test_a2z_and_focused_spine_share_one_interview(self):
        selected = [{"kind": "G3", "mechanic": "Reward"}, {"kind": "spine-fit", "pillar": "Predictable risk"}]
        fields = self.start_input()
        fields.pop("topic")
        fields["scope"] = selected
        active = request(self.index, fields)
        self.assertEqual(active["interview"]["scope"], selected)
        paused = self.change(active, "pause")
        self.assertEqual(paused["interview"]["scope"], selected)

    def test_exact_pillar_selection_rejects_partial_and_nonunique_names(self):
        state = request(self.index, self.harbor)
        partial = self.start_input(topic="spine-pillar", pillar="Predictable")
        self.assert_rejected("interview_scope", partial)
        duplicate = b"# Draft\n## Design pillars\n### Risk\nVisible first.\n### Risk\nVisible after."
        self.index.submit_intake("Harbor", self.harbor["project_id"], IntakeSubmission(
            "ambiguous", state["revision"], IntakeContent.txt("two-pillars.txt", duplicate), state["sources"][0]["id"],
        ))
        self.assert_rejected("interview_scope", self.start_input(topic="spine-pillar", pillar="Risk"))
        available = request(self.index, {**self.harbor, "preview_source_id": request(self.index, self.harbor)["sources"][0]["id"]})
        self.assertEqual(available["pillars"], [])

    def test_revision_scope_and_concurrent_request_rejection(self):
        foreign = self.start_input(self.clock)
        fields = self.start_input()
        self.assert_rejected("interview_source_changed", {**fields, "source_id": foreign["source_id"]})
        self.assert_rejected("interview_scope", {**fields, "topic": "architecture"})
        self.assert_rejected("interview_scope", {**fields, "topic": "spine-pillar"})
        self.assert_rejected("project_changed", {**fields, "project_id": foreign["project_id"]})
        active = request(self.index, fields)
        self.assert_rejected("operation_conflict", {**fields, "topic": "G2"})
        paused = self.change(active, "pause")
        with self.assertRaises(ProjectError) as caught:
            self.change(active, "pause", operation_id="stale")
        self.assertEqual(caught.exception.code, "interview_changed")
        self.index.submit_intake("Harbor", self.harbor["project_id"], IntakeSubmission(
            "chat-edits", 1, IntakeContent.chat("A changed game proposal."),
        ))
        state = request(self.index, self.harbor)
        self.assertTrue(state["current_source"])
        self.assertEqual(state["interview"]["id"], paused["interview"]["id"])
        resumed = self.change(state, "resume")
        self.assertEqual(resumed["interview"]["status"], "active")
        self.assertFalse(self.change(resumed, "end")["enabled"])
