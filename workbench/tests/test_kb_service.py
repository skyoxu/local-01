"""ADR-0035/53. Real operator service, disposable projects and synthetic saved extractions."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from workbench import kb_reader, kb_service, observations, save_evidence
from workbench.execution_cli import add_execution_commands, run_execution_command
from workbench.paths import ProjectError
from workbench.projects import DATABASE
from workbench.tests import test_delivery_repair as fixture
from workbench.tests.pillar_fixtures import MECHANIC


ROOT = Path(__file__).resolve().parents[3] / "local04"
PACK = "背包满时不入包"


class CancelledRead(TestCase):
    def test_disconnected_read_does_not_retry_or_mask_other_transport_errors(self):
        from workbench.service import WorkspaceHandler
        for error in (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            handler = Mock(path=kb_service.ROUTE)
            handler._send.side_effect = error
            WorkspaceHandler._reply(handler, 200, {"result": {"status": "zero_hit"}})
            handler._send.assert_called_once()
            handler.path = "/other"
            with self.assertRaises(error):
                WorkspaceHandler._reply(handler, 200, {})
        handler.path = kb_service.ROUTE
        handler._send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            WorkspaceHandler._reply(handler, 200, {})


class OperatorReview(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, LOCAL01_KB_ROOT=""))
        fixture.RepairTests.setUp(self)
        self.api = self.server.instance
        with self.server.project_index().project_observation("Harbor", self.root["project_id"]) as (db, row, path, key):
            jobs = save_evidence.rows(db, (self.server.workspace.id, key))
            self.db = path / DATABASE
            self.revision = row["revision"]
        result = next(j["result_id"] for j in jobs if j["kind"] == "mechanics")
        self.focus = dict(version_id=self.root["version_id"], sha256=self.root["sha256"], result_id=result,
                          group="flip", fact="pay", kind="trigger", line=12)
        self.initial = self.calls.copy()
        self.digest = self.state()

    def state(self):
        return sha256(self.db.read_bytes()).hexdigest()

    def tearDown(self):
        self.assertEqual(self.state(), self.digest)
        self.assertEqual(self.initial, self.calls)

    def read(self, **fields):
        request = dict(action="review", request_id="web-1", revision=self.revision, focus=self.focus)
        return self.post(kb_service.ROUTE, **dict(request, **fields))

    def cli(self, *options):
        parser = argparse.ArgumentParser()
        add_execution_commands(parser.add_subparsers(dest="command"))
        args = parser.parse_args(["kb-review", "Harbor", "--focus-json", json.dumps(self.focus), *options])
        return run_execution_command(self.api, args, {})

    def test_graph_requires_pinned_source(self):
        self.assertEqual(self.read(action="graph", offset=0)["result"], {"status":"not_configured"})
        with patch("workbench.kb_graph.lookup") as lookup:
            for bad in [dict(offset=True), dict(offset=-1), dict(revision=self.revision+1),
                        dict(focus=dict(self.focus, result_id="other")), dict(text="untrusted")]:
                with self.assertRaises(ProjectError):
                    self.read(action="graph", **bad)
            lookup.assert_not_called()

    def test_no_configuration_does_not_change_project_or_dispatch(self):
        web = self.read()
        cli = self.cli()
        self.assertEqual(web["quote"], MECHANIC)
        self.assertEqual(web["result"], dict(status="not_configured"))
        self.assertNotEqual(web.pop("request_id"), cli.pop("request_id"))
        self.assertEqual(web, cli)
        self.assertEqual(self.read(action="visual")["result"]["status"], "not_configured")

    def test_stale_unverified_and_foreign_requests_do_not_reach_reader(self):
        self.assertNotIn(kb_service.ROUTE, observations.ROUTES)
        from workbench.service import _BROWSER_ROUTES
        self.assertNotIn(("POST", kb_service.SCOPE), _BROWSER_ROUTES)
        with patch.object(kb_reader, "gdd") as reader, patch.object(kb_reader, "v1") as visual:
            for change in [
                dict(project_id="elsewhere"), dict(revision=self.revision+1), dict(revision=False),
                dict(request_id=""), dict(action="batch"), dict(action="evaluation"), dict(mode="evaluation"),
                dict(path="elsewhere"), dict(root="elsewhere"), dict(key="ignored"), dict(text="extra"),
                dict(action="open", key="a2z:../other"), dict(action="open", key="C:/file.md"),
                dict(action="visual-open", key="latest"), dict(action="visual", text=""),
                dict(action="open", key="inventory.reject_full@0.1.0", snapshot="other"),
                *[dict(focus=dict(self.focus, **delta)) for delta in [
                    dict(group="clue"), dict(fact=""), dict(fact="guess", kind="condition"),
                    dict(fact="overflow", kind="exception"), dict(line=14), dict(line=True),
                    dict(sha256="a"*64), dict(result_id="a"*64), dict(version_id="a"*64), dict(extra=True)]],
            ]:
                with self.subTest(change=change), self.assertRaises(ProjectError):
                    self.read(**change)
            reader.assert_not_called()
            visual.assert_not_called()

    def test_observer_and_expired_operator_are_rejected(self):
        rounds = self.server.rounds
        rounds.enter(rounds.epoch, "0"*64)
        observer = rounds.enter(rounds.epoch, "1"*64)
        with patch.object(rounds, "enter", return_value=observer), patch.object(kb_reader, "gdd") as reader:
            for call in (self.read, self.cli):
                with self.assertRaises(ProjectError) as denied:
                    call()
                self.assertEqual(denied.exception.code, "observer_only")
            reader.assert_not_called()

        def expired(_):
            rounds.enter(rounds.epoch).end()
            return dict(status="not_configured")

        with patch.object(kb_reader, "gdd", side_effect=expired), self.assertRaises(ProjectError) as denied:
            self.read()
        self.assertEqual(denied.exception.code, "round_ended")

    def test_group_is_scoped_to_verified_selected_mechanic(self):
        from workbench import kb_capabilities
        self.assertEqual(self.cli("--action", "group")["result"], dict(status="not_configured"))
        with patch.object(kb_capabilities,"lookup",return_value=dict(status="zero_hit")) as lookup:
            self.read(action="group")
            parts = lookup.call_args.args[0]
            self.assertEqual(len(parts),1)
            self.assertEqual(parts[0]["lines"],[12])
            self.assertIn("先支付盐币并翻牌",parts[0]["text"])
            self.assertIn("翻牌后才揭示本次代价",parts[0]["text"])
            self.assertNotIn("线索",parts[0]["text"])
            for delta in (dict(text="override"),dict(mode="evaluation"),dict(revision=self.revision+1),
                          dict(focus=dict(self.focus,fact="guess",kind="condition"))):
                with self.assertRaises(ProjectError):
                    self.read(action="group",**delta)
            self.assertEqual(lookup.call_count,1)
            with patch.object(kb_service,"_line",side_effect=[(MECHANIC,parts),(MECHANIC,[])]):
                with self.assertRaises(ProjectError):
                    self.read(action="group")

    def test_late_reply_cannot_be_rebound(self):
        with patch.object(kb_service, "_line", side_effect=[(MECHANIC, MECHANIC), ("changed", MECHANIC)]):
            with self.assertRaises(ProjectError) as error:
                self.read()
            self.assertEqual(error.exception.code, "artifact_changed")
        with patch.object(kb_service, "_line", side_effect=[(MECHANIC, MECHANIC), (MECHANIC, "")]):
            with self.assertRaises(ProjectError):
                self.read()

    @skipUnless((ROOT / "kb/releases/gdd-v1/author/bundle.zip").is_file(), "Local 04 release required")
    def test_real_readers_cli_parity_and_exact_reopen(self):
        os.environ["LOCAL01_KB_ROOT"] = str(ROOT)
        for action, params, expected in [
                ("review", {}, "batch"), ("visual", dict(text=PACK), "hit"),
                ("visual-open", dict(key="visual.inventory_full@0.1.0"), "ok"),
                ("open", dict(key="inventory.reject_full@0.1.0"), "ok"),
                ("open", dict(key="inventory.reject_full@0.7.0"), "version_missing")]:
            with self.subTest(action=action, params=params):
                web = self.read(action=action, **params)
                flags = [arg for k, v in params.items() for arg in ("--"+k, v)]
                cli = self.cli("--action", action, *flags)
                self.assertEqual(web["result"]["status"], expected, web["result"])
                for data in (web, cli):
                    data["result"].pop("elapsed_us", None)
                    if action == "open":
                        self.assertEqual(data["result"].pop("id"), data["request_id"])
                    data.pop("request_id")
                self.assertEqual(web, cli)


class GroupBoundaryService(TestCase):
    """Exercise saved extractions through the group endpoint and the pinned author bundle."""

    state = OperatorReview.state
    read = OperatorReview.read

    def test_blank_line_does_not_create_a_match(self):
        self.check_group(2, False)

    def test_contiguous_lines_still_match(self):
        self.check_group(1, True)

    def check_group(self, gap, expected):
        from workbench import kb_capabilities as kb
        if not (ROOT / kb.PACK / "bundle.zip").is_file():
            self.skipTest("requires v2.6 author")
        first, second = "Toxin damages the guard.", "This effect repeats every 250 ms."
        source = fixture.SOURCE.rstrip("\r\n") + "\n## Toxin\n" + first + "\n"*gap + second
        start = source.splitlines().index(first) + 1
        original = fixture.extraction

        def extract(source_id, **options):
            result = original(source_id, **options)
            facts = []
            for label, kind, n, quote in (("hit", "trigger", start, first),
                                          ("tick", "result", start+gap, second)):
                facts.append(dict(id=label, kind=kind, status="explicit", detail=None,
                                  quantity_id=None, depends_on=[],
                                  source_refs=[dict(source_id=source_id, line=n, quote=quote)]))
            result["mechanisms"].append(dict(id="poison", title="Effect", facts=facts))
            return result

        with patch.object(fixture, "SOURCE", source), patch.object(fixture, "extraction", extract):
            OperatorReview.setUp(self)
        self.addCleanup(OperatorReview.tearDown, self)
        with patch.dict(os.environ, LOCAL01_KB_ROOT=str(ROOT)):
            point = dict(self.focus, group="poison", fact="hit", line=start)
            result = self.read(action="group", focus=point)["result"]
            self.assertEqual(result.get("snapshot_id"), kb.SNAPSHOT, result.get("status"))
            self.assertEqual("definition.o:damage_over_time@0.1.0" in
                             {item["ref"] for item in result["candidates"]}, expected)


class GraphBoundaryService(TestCase):
    """ADR-0053. A Unicode line break inside one saved quote is not inline spacing."""

    state = OperatorReview.state
    read = OperatorReview.read
    cli = OperatorReview.cli

    def test_graph_preserves_localized_evidence_across_http_and_cli(self):
        from workbench import kb_capabilities as kb
        if not (ROOT / kb.PACK / "bundle.zip").is_file():
            self.skipTest("requires v2.6 author")
        cases = [("joined", "玩家抽一张牌。"), ("break", "玩家抽\u2028\u2028一张牌。"), ("neutral", "天空下雨。")]
        base = fixture.SOURCE.rstrip("\r\n") + "\n## Action\n"
        start = base.count("\n") + 1
        source = base + "\n".join(quote for _, quote in cases)
        original = fixture.extraction

        def extract(source_id, **options):
            result = original(source_id, **options)
            for line, (key, quote) in enumerate(cases, start):
                fact = dict(id="hit_"+key, kind="trigger", status="explicit", detail=None, quantity_id=None,
                            depends_on=[], source_refs=[dict(source_id=source_id, line=line, quote=quote)])
                result["mechanisms"].append(dict(id="case_"+key, title="Example "+key, facts=[fact]))
            return result

        with patch.object(fixture, "SOURCE", source), patch.object(fixture, "extraction", extract):
            OperatorReview.setUp(self)
        self.addCleanup(OperatorReview.tearDown, self)
        self.focus.update(group="case_joined", fact="hit_joined", kind="trigger", line=start)
        with patch.dict(os.environ, LOCAL01_KB_ROOT=str(ROOT)):
            result = self.read(action="graph", offset=0)["result"]
            self.assertEqual(result, self.cli("--action", "graph")["result"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["snapshot_id"], kb.SNAPSHOT)
        hints = [edge for edge in result["edges"] if edge["basis"] == "localized" and edge["group"].startswith("case_")]
        self.assertEqual([edge["group"] for edge in hints], ["case_joined"])
        edge, = hints
        self.assertEqual(edge["ref"], "definition.g:card-draw-hand-management@0.1.0")
        self.assertEqual((edge["matched"], edge["lines"], edge["facts"]), ("抽一张牌", [start], ["hit_joined"]))
        self.assertTrue(edge["candidate_only"])
