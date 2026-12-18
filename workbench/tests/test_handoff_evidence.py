"""Focused regressions for the E05.1 review evidence and CLI compatibility (ADR-0032)."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from workbench.execution_cli import run_execution_command
from workbench.gds_sources import DesignInput
from workbench.handoff_evidence import _direction_blockers, _selected_mechanics
from workbench.handoff_review import ROUTE
from workbench.mechanics import MechanicSource
from workbench.mechanics_anchors import AnchorMap
from workbench.portfolio_excerpts import direction


TEXT = "# Harbor\r\n\r\n## Cards\r\nFlip the card.\r\nThe cost appears.\r\n\r\n## Chart\r\nOpen the chart.\r\nReveal the route.\r\n"


def document(text, identity="a", revision=1):
    return MechanicSource(identity * 64, revision, DesignInput("gdd.md", text.encode(), "utf-8", text))


def fact(source, identity, kind, line, *, dependencies=(), state="verified"):
    offset, text, _ = list(source.lines())[line - 1]
    ref = {"source_id": source.source_id, "revision": source.revision, "sha256": source.document.sha256,
           "line": line, "start": offset, "end": offset + len(text), "excerpt": text}
    return {"id": identity, "kind": kind, "status": state if state in {"open", "inferred"} else "explicit",
            "detail": "Fixture requires review." if state in {"open", "inferred"} else None,
            "evidence_status": state, "depends_on": list(dependencies), "quantity_id": None,
            "sources": [ref] if state in {"inferred", "verified"} else []}


def mechanic(identity, *facts):
    return {"id": identity, "title": identity.title(), "facts": list(facts)}


def selected(source, identities, *mechanics, **extra):
    extraction = {"task_id": "task", "result_id": "result", "source": source.metadata,
                  "origin_source": source.metadata, "mechanisms": list(mechanics),
                  "quantities": [], "dispositions": [], **extra}
    return _selected_mechanics(extraction, identities, {
        "id": source.source_id, "revision": source.revision, "filename": source.document.name, "sha256": source.document.sha256,
    }, source.document)


class HandoffEvidenceTests(unittest.TestCase):
    def test_gdd_controls_section_requires_response_and_preserves_line(self):
        for body, valid in [("玩家选择出牌，能量不足时说明原因。", True),
                            ("待定", False), ("开放决策：设备和输入映射。", False)]:
            text = f"## 游戏机制\n### 操作与输入\n\n{body}\n## 技术规格\n显示分辨率\n"
            refs = direction({**document(text).metadata, "text": text})
            self.assertEqual([r["line"] for r in refs["interaction"]], [4] if valid else [])

    def test_direction_requires_substantive_gdd_or_selected_ux_with_original_placeholders_intact(self):
        def excerpts(text, category=None):
            source = document(text)
            return direction({**source.metadata, "text": text}, artifact_category=category)

        gdd = excerpts("## Visual Direction\n**TBD.**\n## 交互反馈：待定。\n")
        ux = {"artifacts": [
            {"category": "visual", "excerpts": excerpts("## Visual Direction: TBC\n", "visual")},
            {"category": "interaction", "excerpts": excerpts("## Interaction\n- [待定]\n", "interaction")},
        ]}
        self.assertEqual([ref["excerpt"] for refs in gdd.values() for ref in refs], ["**TBD.**", "## 交互反馈：待定。"])
        self.assertEqual([b["code"] for b in _direction_blockers(gdd, ux)],
                         ["visual_evidence_required", "interaction_evidence_required"])

        annotated = excerpts("## 视觉\n待定（后续补充）\n## 交互\nTBD (after review).\n")
        self.assertEqual([item["code"] for item in _direction_blockers(annotated, None)],
                         ["visual_evidence_required", "interaction_evidence_required"])
        self.assertEqual([ref["excerpt"] for ref in annotated["visual"]], ["待定（后续补充）"])

        visual = "Use amber for the beacons. Icon size TBD."
        interaction = "按下确认后展示费用；图标待定。"
        concrete_gdd = excerpts(f"## Visual Direction\n{visual}\n## 交互反馈\n待定\n")
        concrete_ux = {"artifacts": [ux["artifacts"][0],
                       {"category": "interaction", "excerpts": excerpts(f"## Interaction\n{interaction}\n", "interaction")}]}
        self.assertEqual(_direction_blockers(concrete_gdd, concrete_ux), [])
        self.assertEqual([ref["excerpt"] for ref in concrete_gdd["visual"]], [visual])
        self.assertEqual([ref["excerpt"] for ref in concrete_ux["artifacts"][1]["excerpts"]], [interaction])

    def test_follow_cross_mechanic_prerequisites_transitively_for_current_and_unresolved_evidence(self):
        source = document(TEXT)
        card = mechanic("card", fact(source, "flip", "trigger", 4, dependencies=("route",)))
        for state in ("verified", "open", "inferred", "withdrawn"):
            with self.subTest(state=state):
                chart = mechanic("chart", fact(source, "route", "result", 9, dependencies=("open-chart",)),
                                 fact(source, "open-chart", "trigger", 8, state=state),
                                 fact(source, "unrelated", "condition", 8, state="open"))
                report, blockers = selected(source, ["card"], card, chart)
                chosen, = report["mechanisms"]
                self.assertEqual(chosen["id"], "card")
                self.assertEqual([(f["mechanic_id"], f["id"], f["evidence_status"]) for f in chosen["prerequisites"]],
                                 [("chart", "route", "verified"), ("chart", "open-chart", state)])
                self.assertEqual(chosen["prerequisites"][0]["sources"][0]["excerpt"], "Reveal the route.")
                self.assertEqual([b["fact_id"] for b in blockers], [] if state == "verified" else ["open-chart"])
                self.assertEqual(chosen["prerequisites"][1]["sources"] != [], state == "verified")

    def test_scoped_review_lines_and_pending_spans_use_exact_current_offsets(self):
        old = document(TEXT)
        added = "The lantern blinks twice."
        text = TEXT.replace("The cost appears.", "The cost appears.\r\n" + added)
        source = document(text, "b", 2)
        changes = AnchorMap(old, source)
        card = mechanic("card", fact(source, "flip", "trigger", 4), fact(source, "cost", "result", 5))
        chart = mechanic("chart", fact(source, "map", "trigger", 9), fact(source, "route", "result", 10))
        review = {"pending_spans": sorted(changes.pending.items()), "review_lines": sorted(changes.changed)}
        report, blockers = selected(source, ["card", "chart"], card, chart, **review)
        first, independent = report["mechanisms"]
        self.assertEqual([(b["mechanic_id"], b["lines"]) for b in blockers], [("card", [6])])
        span, = first["pending_spans"]
        self.assertEqual((span["source_id"], span["revision"], span["sha256"], span["line"]),
                         (source.source_id, source.revision, source.document.sha256, 6))
        self.assertEqual(text[span["start"]:span["end"]], span["excerpt"])
        self.assertIn(added, [item["excerpt"] for item in first["review_lines"]])
        self.assertEqual((independent["review_lines"], independent["pending_spans"]), ([], []))
        _, without_spans = selected(source, ["card"], card, chart, review_lines=[6])
        self.assertEqual([b["code"] for b in without_spans], ["mechanic_passage_pending"])

    def test_discarded_documented_outcome_blocks_but_focused_constraint_only_does_not(self):
        source = document(TEXT)
        card = mechanic("card", fact(source, "flip", "trigger", 4), fact(source, "cost", "result", 5, state="discarded"))
        constraint = mechanic("chart", fact(source, "bound", "constraint", 9))
        report, blockers = selected(source, ["card"], card, constraint)
        self.assertEqual([(b["code"], b["fact_ids"]) for b in blockers], [("mechanic_outcome_required", ["cost"])])
        self.assertEqual([f["id"] for f in report["mechanisms"][0]["facts"]], ["flip"])
        focused, blockers = selected(source, ["chart"], constraint, focused_rule={"row_id": "limit", "line": 9})
        self.assertEqual(blockers, [])
        self.assertEqual(focused["mechanisms"][0]["scope"]["kind"], "table_row")


class HandoffLegacyCliTests(unittest.TestCase):
    def test_source_only_review_accepts_legacy_response_but_exact_selection_requires_confirmation(self):
        source = "a" * 64
        result_id = "b" * 64
        instance = SimpleNamespace(workspace_id="workspace", request=Mock(), command=Mock())
        instance.command.return_value = instance
        args = SimpleNamespace(command="review", name="Harbor", source_id=[source], source_revision=[1],
                               mechanics_result_id=None, pillar_result_id=None, ux_result_id=None, mechanic_ids=[])
        legacy = {"workspace_id": "workspace", "project_name": "Harbor", "source": {"id": source, "revision": 1}}
        instance.request.return_value = legacy
        self.assertEqual(run_execution_command(instance, args, {}), legacy)
        instance.request.assert_called_once_with("POST", ROUTE, {"name": "Harbor", "source_id": source, "source_revision": 1})

        args.mechanics_result_id = [result_id]
        args.mechanic_ids = ["card"]
        with self.assertRaisesRegex(ValueError, "did not match"):
            run_execution_command(instance, args, {})
        instance.request.assert_called_with("POST", ROUTE, {"name": "Harbor", "source_id": source, "source_revision": 1,
                                                               "mechanics_result_id": result_id, "mechanic_ids": ["card"]})
        current = {"mechanics_result_id": result_id, "pillar_result_id": None, "ux_result_id": None, "mechanic_ids": ["card"]}
        instance.request.return_value = {**legacy, "combination": {"selection": {**current, "mechanic_ids": ["other"]}}}
        with self.assertRaisesRegex(ValueError, "did not match"):
            run_execution_command(instance, args, {})
        instance.request.return_value["combination"]["selection"] = current
        self.assertEqual(run_execution_command(instance, args, {}), instance.request.return_value)
