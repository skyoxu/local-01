"""T09. Windows Edge, synthetic projects and frozen history, real signed-in transport. ADR-0035/46/53."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from workbench import artifact_catalog, delivery_selection, kb_reader
from workbench.tests import delivery_export_edge, test_delivery_repair as fixture
from workbench.tests import test_handoff_combination as combination
from workbench.tests.dialogue_fixture import response
from workbench.tests.studio_workflow_edge import ROOT, Workspace, harness, service
from workbench.tests.test_delivery_preflight import ServiceFixture


KB = ROOT.parent / "local04"
SCRIPT = ROOT / "workbench-ui/test/kbEdge.cjs"
PACK, INNOVATION = "背包满时不入包", "zxunseen477123"
TEXT = fixture.SOURCE + "\n" + fixture.PATCH["append"] + "\n" + PACK + "\n" + INNOVATION


def inventory(source_id, *, pending=False):
    result = combination.extraction(source_id, pending=False)
    for name, quote in (("reject", PACK), ("novel", INNOVATION)):
        fact = dict(id=name, kind="result", status="explicit", detail=None, quantity_id=None, depends_on=[],
                    source_refs=[dict(source_id=source_id, line=TEXT.splitlines().index(quote)+1, quote=quote)])
        result["mechanisms"][1]["facts"].append(fact)
    return result


def evidence(data):
    result = data["result"].copy()
    result.pop("elapsed_us", None)
    if data["action"] == "open":
        assert result.pop("id") == data["request_id"]
    return {**{k: v for k, v in data.items() if k != "request_id"}, "result": result}


def interview(prompts):
    def reply(work, _):
        assert work.interview is not None
        work.transition("session_ready", session_id="ses_"+work.task["task_id"])
        work.before_send(running=True)
        prompts.append(work.model_prompt)
        return response(work, question="背包已满时，如何处理奖励？", answers=["请玩家选择去向", "暂缓领取"])
    return reply


@unittest.skipUnless(os.name == "nt" and (KB / "kb/releases/gdd-v1/author/bundle.zip").is_file() and
                     (ROOT / "logs/local01/tooling/browser-test/node_modules/playwright-core").is_dir(),
                     "Windows, the pinned Local 04 package and the Edge harness are required")
class StudioTests(unittest.TestCase):
    def test_paired_and_cli(self):
        temp = Path(self.enterContext(TemporaryDirectory(dir=ROOT/"logs", prefix="kb-edge-")))
        private = temp / "private"
        private.mkdir()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(private), LOCAL01_KB_ROOT=""))
        workspace = Workspace.select(temp)
        counts, prompts = Counter(), []
        server = self.enterContext(service(workspace, counts))
        workspace.publish(server.instance)
        self.addCleanup(workspace.record.unlink, missing_ok=True)
        with patch.object(fixture, "SOURCE", TEXT), patch.object(fixture, "extraction", inventory):
            post, root = fixture.prepare(server, Counter(), fixture.PATCH.copy())
        baseline = post(delivery_selection.READ)
        self.assertTrue(baseline["eligible"], baseline["gaps"])
        post(delivery_selection.CHANGE, action="directory", generation=1, operation_id="directory")
        before = post(artifact_catalog.LIST_ROUTE)["artifacts"]
        initial = counts["dispatches"]
        server.execution.adapters = {"opencode": interview(prompts)}

        def configure(expect, send):
            expect("configured", check_pairing=True)
            self.assertEqual(counts["dispatches"], initial)
            os.environ["LOCAL01_KB_ROOT"] = str(KB)
            send({})

        proof = harness(server, "kb", temp/"profile", configure, script=SCRIPT, quote=PACK)
        for name in ("grouped", "first", "opened", "visual", "preview"):
            web = proof.pop(name)
            args = ["kb-review", "Harbor", "--focus-json", json.dumps(web["focus"]), "--action", web["action"]]
            if "key" in web:
                args.extend(["--key", web["key"]])
            cli = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT/"local01_cli.py"),
                                  "--workspace", str(temp), *args], cwd=temp, timeout=40,
                                 capture_output=True, encoding="utf-8")
            self.assertEqual(cli.returncode, 0, cli.stderr)
            self.assertEqual(evidence(json.loads(cli.stdout)), evidence(web))
        self.assertEqual(post(artifact_catalog.LIST_ROUTE)["artifacts"], before)
        reloaded = post(delivery_selection.CHANGE, action="prepare", generation=2,
                        operation_id="recheck", version_id=root["version_id"])
        self.assertTrue(reloaded["eligible"], reloaded["gaps"])
        self.assertEqual(reloaded["combination_id"], baseline["combination_id"])
        self.assertEqual(counts["dispatches"], initial+1)
        self.assertEqual(len(prompts), 1)
        self.assertIn(PACK, prompts[0])
        self.assertNotIn("inventory.", prompts[0])
        self.assertNotIn("销毁", prompts[0])
        print(json.dumps(dict(proof, cli_matches=5, saves=0, live_models=0), sort_keys=True))

    def test_historical_edge_and_offline_cli(self):
        # Existing synthetic fixture freezes revision 3, changes its live attachment,
        # downloads twice, and verifies every original offline after revision 4.
        from workbench import kb_capabilities
        with patch.dict(os.environ, LOCAL01_KB_ROOT=""), \
                patch.object(kb_capabilities, "lookup", side_effect=AssertionError("unexpected group read")), \
                patch.object(kb_reader, "v1", side_effect=AssertionError("unexpected KB read")), \
                patch.object(kb_reader, "gdd", side_effect=AssertionError("unexpected KB read")):
            case = delivery_export_edge.PairedExport()
            self.addCleanup(case.doCleanups)
            case.debug()


@unittest.skipUnless((KB / "kb/tool/local_kb.py").is_file(), "Local 04 v1 package required")
class Gates(ServiceFixture, unittest.TestCase):
    def test_reference_outcomes_leave_original_mechanic_gate_intact(self):
        baseline = self.selected_tree()
        self.assertTrue(baseline["eligible"], baseline["gaps"])
        self.assertEqual(self.run_review("no-references")["status"], "passed")
        for name, value, request, status in [
            ("zero", str(KB), dict(text=INNOVATION), "zero_hit"),
            ("ambiguous", str(KB), dict(text=PACK), "multiple"),
            ("missing", str(KB), dict(ref="inventory.reject_full@9.9.9"), "version_missing"),
            ("absent", "", dict(text=PACK), "not_configured"),
        ]:
            with self.subTest(case=name), patch.dict(os.environ, LOCAL01_KB_ROOT=value):
                self.assertEqual(kb_reader.v1(kind="capability", **request)["status"], status)
                self.assertEqual(self.get()["combination_id"], baseline["combination_id"])
                self.assertEqual(self.run_review(name, budget=False)["status"], "passed")
        from workbench import kb_capabilities
        for name, value, expected in (("group-zero",str(KB),"zero_hit"), ("group-missing","","not_configured")):
            with patch.dict(os.environ,LOCAL01_KB_ROOT=value):
                data = kb_capabilities.lookup([dict(text=INNOVATION,lines=[1])])
                self.assertEqual(data["status"],expected)
                self.assertEqual(self.get()["combination_id"],baseline["combination_id"])
                self.assertEqual(self.run_review(name,budget=False)["status"],"passed")
        self.assertEqual(len(self.calls), 1)
        with self.index.project_transaction(**self.address) as (db, _):
            db.execute("DELETE FROM executor_mechanics")
        blocked, _ = self.evaluate(baseline["pins"])
        self.assertFalse(blocked["eligible"])
        self.assertIn("mechanics", {gap["location"] for gap in blocked["gaps"]})
