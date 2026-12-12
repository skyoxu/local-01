"""Check the task-local native skill path and receipt gates (AD-4, ADR-0031)."""

from contextlib import contextmanager
from datetime import date, timedelta
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from workbench.codex_skill_scope import capture_rollout_boundary, selected_skill_flags, verify_native_skill
from workbench.gds_native_scope import stage_skill
from workbench.gds_workflow import native_scope_json
from workbench.native import NativeOutcome


REPO = Path(__file__).resolve().parents[2]


class GDSScopeTests(unittest.TestCase):
    def test_explicit_native_mention_cannot_come_from_project_data(self):
        data = {"text": "Preserve $external and @external in the creator's text."}
        encoded = native_scope_json(data)
        self.assertNotIn("$external", encoded)
        self.assertNotIn("@external", encoded)
        self.assertEqual(json.loads(encoded), data)

    def test_stage_preserves_bytes_and_rejects_an_unregistered_attachment(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=REPO / "logs", prefix="gds-native-scope-test-")))
        workflow = SimpleNamespace(workflow=SimpleNamespace(id="gds-prd"),
                                   files={"SKILL.md": b"# Pinned\r\n", "assets/input.md": b"Exact"})
        selected = stage_skill(root, (".agents", "skills"), workflow)
        self.assertEqual(selected.read_bytes(), workflow.files["SKILL.md"])
        self.assertEqual((selected.parent / "assets/input.md").read_bytes(), b"Exact")
        (selected.parent / "assets/extra.md").write_bytes(b"Extra")
        with self.assertRaises(NativeOutcome):
            stage_skill(root, (".agents", "skills"), workflow)

    def test_native_catalog_disables_all_other_detected_paths_and_requires_exact_match(self):
        directory = Path(r"C:\test\task")
        selected = directory / ".agents/skills/gds-prd/SKILL.md"
        pinned = {"name": "gds-prd", "path": str(selected), "enabled": True}
        ambient = {"name": "gds-prd", "path": r"C:\other\gds-prd\SKILL.md", "enabled": True}

        @contextmanager
        def server(_executable, flags, _directory, _env):
            enabled = ambient if len(flags) == 2 else {**ambient, "enabled": False}
            yield lambda *_: {"data": [{"errors": [], "skills": [pinned, enabled]}]}

        with patch("workbench.codex_skill_scope.codex_app_server", server):
            flags = selected_skill_flags("codex", ["-c", "flag=false"], directory, {}, selected)
        self.assertIn("enabled=false", flags[-1])
        self.assertNotIn(str(selected).replace("\\", "\\\\"), flags[-1])

    def test_retained_native_rollout_requires_selected_envelope_and_current_turn(self):
        root = Path(self.enterContext(TemporaryDirectory(dir=REPO / "logs", prefix="gds-native-rollout-test-")))
        day = root / "sessions" / (date.today() - timedelta(days=90)).strftime("%Y/%m/%d")
        day.mkdir(parents=True)
        session = "8d1baf33-d055-4eba-b0dd-f3582bc23770"
        initial = "8d1baf33-d055-4eba-b0dd-f3582bc23771"
        continuation = "8d1baf33-d055-4eba-b0dd-f3582bc23772"
        renewed = "8d1baf33-d055-4eba-b0dd-f3582bc23773"
        rollout = day / f"rollout-at-{session}.jsonl"
        (day / "rollout-unrelated.jsonl").write_text("not JSON", encoding="utf-8")
        selected = root / "task/.agents/skills/gds-prd/SKILL.md"
        body = b"# Pinned native instructions\n"
        env = {"CODEX_HOME": str(root)}

        def turn(turn_id, text):
            events = (
                ("event_msg", {"type": "task_started", "turn_id": turn_id}),
                ("turn_context", {"turn_id": turn_id}),
                ("response_item", {"role": "user", "content": [{"type": "input_text", "text": text}]}),
                ("event_msg", {"type": "task_complete", "turn_id": turn_id}),
            )
            with rollout.open("a", encoding="utf-8") as stream:
                for kind, payload in events:
                    stream.write(json.dumps({"type": kind, "payload": payload}) + "\n")

        turn(initial, body.decode())
        with self.assertRaises(NativeOutcome):
            verify_native_skill(env, session, selected, body)
        rollout.unlink()
        skill = f"<skill>\n<name>gds-prd</name>\n<path>{selected}</path>\n# Pinned native instructions\n\n</skill>"
        turn(initial, skill)
        proof = verify_native_skill(env, session, selected, body)
        self.assertEqual(proof["proof"], "codex_native_rollout")
        self.assertEqual((proof["activation"], proof["turn_id"]), ("new", initial))
        boundary = capture_rollout_boundary(env, session)
        with self.assertRaises(NativeOutcome):
            verify_native_skill(env, session, selected, body, boundary)
        turn(continuation, "Regular user input.")
        proof = verify_native_skill(env, session, selected, body, boundary)
        self.assertEqual((proof["activation"], proof["turn_id"], proof["activation_turn_id"]),
                         ("retained", continuation, initial))
        boundary = capture_rollout_boundary(env, session)
        turn(renewed, skill)
        proof = verify_native_skill(env, session, selected, body, boundary)
        self.assertEqual((proof["activation"], proof["turn_id"], proof["activation_turn_id"]),
                         ("new", renewed, renewed))
        outside = root / "external.jsonl"
        rollout.rename(outside)
        os.link(outside, rollout)
        with self.assertRaises(NativeOutcome):
            capture_rollout_boundary(env, session)
