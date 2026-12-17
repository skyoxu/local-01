"""AD-11, ADR-0031/35/37. Real task lifecycle with a deterministic OpenCode adapter."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from workbench import artifact_catalog, delivery_preflight, delivery_repair, delivery_selection, gdd_focus
from workbench import delivery_repair_text
from workbench.native import NativeOutcome
from workbench.tests.studio_workflow_edge import (DRAFT, ROOT, RUN_ROUTE, Workspace, create,
    native_text, seed, service, until)
from workbench.tests.test_delivery_preflight import answer
from workbench.tests.test_gdd_focus import reply
from workbench.tests.test_handoff_combination import DIRECTION, extraction
from workbench.tests.pillar_fixtures import GDD, fixture_result

TABLES = """## DBT
| 参数 | 作用域 | 类型 | 数值 | 单位 |
| --- | --- | --- | --- | --- |
| 背包容量 | 拾取 | 权威 | 10 | 件 |
| 背包容量 | 拾取 | 消费 | 10 | 件 |

## RT
| 流程 | 编号 | 类型 | 条件 | 动作 | 初始状态 | 预期分支 |
| --- | --- | --- | --- | --- | --- | --- |
| 拾取 | accept | 分支 | 空位 > 0 | 收取 | | |
| 拾取 | full | 兜底 | 否则 | 提示已满 | | |
| 拾取 | test1 | 场景 | | | 空位=1 | accept |
| 拾取 | test2 | 场景 | | | 空位=0 | full |

## LED
| 案例 | 编号 | 类型 | 操作 | 输入 | 数值 | 单位 |
| --- | --- | --- | --- | --- | --- | --- |
| 奖励 | 开始 | 初始 | | | 2 | 枚 |
| 奖励 | 获得 | 步骤 | 加 | | 3 | 枚 |
| 奖励 | 到账 | 原稿 | | | 5 | 枚 |"""
SOURCE = GDD + "\n" + DRAFT + "\n" + DIRECTION
PATCH = dict(edits=[], append="支付后不可撤销，翻牌位置不限。\n"+TABLES, summary="补全拾取规则与结算示例。", question="")


def adapter(counts, response):
    def respond(work, _):
        role = work.task["role"]
        counts[role] += 1
        work.transition("session_ready", session_id=work.task["session_id"] or "ses_" + work.task["task_id"])
        work.before_send(running=True)
        if role == delivery_repair.ROLE:
            if work.model_prompt.startswith("Supplement one missing GDD"):
                data = json.loads(work.model_prompt.split("\nSOURCE\n", 1)[1])
                stage = data["stage"]
                assert work.output_schema == delivery_repair.SCHEMA
                appendix = dict(zip(("G2", "G3", "G4"), TABLES.split("\n\n")))[stage]
                if stage == "G2":
                    assert "ID | 作用域 | 类型 | 数值 | 单位 | 出处" in work.model_prompt
                    appendix = ("## DBT\n| ID | 作用域 | 类型 | 数值 | 单位 | 出处 |\n|---|---|---|---|---|---|\n"
                                "| 背包容量 | 拾取 | 权威 | 10 | 件 | 初始设定 |\n"
                                "| 背包容量 | 拾取 | 消费 | 10 | 件 | 物品提示 |")
                if stage == "G4" and "trial" in response:
                    attempts = response["trial"]
                    attempts.append(data.get("retry"))
                    if response.get("ask"):
                        return {"text":json.dumps(dict(edits=[],append="",summary="",question="Choose a unit?"))}
                    if len(attempts) <= response.get("fail",1):
                        appendix = appendix.replace("| 加 | | 3 |", f"| 加 | missing-{len(attempts)} | 3 |")
                return {"text": json.dumps(dict(edits=[], append=appendix, summary="补充本项规则。", question=""))}
            if work.model_prompt.startswith("Suggest a local GDD"):
                import re
                original = json.loads(re.search(r'"target":\s*("(?:[^"\\]|\\.)*")',work.model_prompt)[1])
                return {"text":json.dumps(dict(edits=[dict(original=original,replacement=original+"（示例修订）")],
                                               append="",summary="明确反馈。",question=""))}
            assert "overflow" not in work.model_prompt and "G2" in work.model_prompt
            assert work.output_schema == delivery_repair.SCHEMA
            return {"text": json.dumps(response)}
        if role == delivery_preflight.ROLE:
            return answer(work)
        if role == gdd_focus.ROLE:
            return reply("先支付盐币")
        if work.pillars:
            return {"text": json.dumps(fixture_result(mechanic_quote="先支付盐币并翻牌"))}
        if work.mechanics:
            result = extraction(work.mechanics.source_id, pending=not counts[delivery_repair.ROLE])
            return {"text": json.dumps(result)}
        result = native_text("completed", "SKILL.md", artifacts=work.workflow.filenames)
        if work.workflow.workflow.id == "gds-create-game-brief":
            data = json.loads(result["text"])
            next(a for a in data["artifacts"] if a["name"] == "brief.md")["markdown"] = "# Harbor\n" + DRAFT
            return {"text": json.dumps(data)}
        if work.workflow.workflow.id == "gds-gdd":
            data = json.loads(result["text"])
            next(a for a in data["artifacts"] if a["name"] == "gdd.md")["markdown"] = SOURCE
            result = {"text": json.dumps(data)}
        return result
    return respond


def prepare(server, counts, response):
    scope = create(server, "Harbor")
    seed(server, scope)
    server.execution.adapters = {"opencode": adapter(counts, response)}
    post = lambda route, **fields: server.instance.request("POST", route, dict(scope, **fields))
    for op, flow in (("brief","gds-create-game-brief"), ("draft","gds-gdd")):
        post(RUN_ROUTE, operation_id=op, base_revision=0, workflow_id=flow, prompt="Synthetic")
        until(lambda: not server.execution.running)
    def finished():
        from workbench import save_evidence
        with server.project_index().project_observation(**scope) as (db, _, _, key):
            jobs = save_evidence.rows(db, (server.workspace.id, key))
            return len(jobs) == 3 and all(j["state"] not in ("pending","running") for j in jobs)
    until(finished)
    root, = [i for i in post(artifact_catalog.LIST_ROUTE)["artifacts"] if i["native_name"]=="gdd.md"]
    post(delivery_selection.CHANGE, action="prepare", generation=0, version_id=root["version_id"], operation_id="pick")
    return post, root


class SupplementTests(unittest.TestCase):
    def test_only_requested_section_or_a_question(self):
        from workbench.inspection_suggestion import _parse

        def preview(**changes):
            payload = dict(edits=[], append="", summary="", question="")
            payload.update(changes)
            return _parse({"text":json.dumps(payload)}, {"stage":"G2"})

        dbt, rt, _ = TABLES.split("\n\n")
        for invalid in (rt, TABLES, dbt.replace("---", "??"), dbt+"\n## Extra", "G4：不适用：无结算"):
            with self.assertRaises(NativeOutcome):
                preview(append=invalid, summary="Wrong section")
        with self.assertRaises(NativeOutcome):
            preview(edits=[dict(original="A", replacement="B")], append=dbt, summary="Overwrite")
        self.assertEqual(preview(question="Which limit?")["append"], "")
        reason = "G2：不适用：没有跨系统复用的数值参数"
        self.assertEqual(preview(append=reason, summary="Scope")["append"], reason)


class RepairTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(dir=ROOT/"logs", prefix="repair-"))
        self.path = Path(directory).resolve()
        (self.path/"private").mkdir()
        self.calls = Counter()
        self.response = PATCH.copy()
        self.server = self.enterContext(service(Workspace(self.path, uuid4().hex, self.path/"private/service.json"), Counter()))
        self.post, self.root = prepare(self.server, self.calls, self.response)
        view = self.post(delivery_selection.READ)
        self.assertTrue(view["repair"]["available"], view["gaps"])
        self.body = dict(operation_id="auto", generation=view["generation"], action="revise", budget=True,
                         interview="skip", root_id=view["root_id"])

    def finish(self):
        self.post(delivery_preflight.ROUTE, **self.body)
        until(lambda: self.post(delivery_selection.READ)["repair"]["phase"] not in ("writing","checking"))
        until(lambda: not self.server.execution.running)
        return self.post(delivery_selection.READ)

    def test_missing_stage_preview_needs_no_line_and_preserves_materials(self):
        from workbench.paths import ProjectError
        before = self.post(artifact_catalog.LIST_ROUTE)["artifacts"]
        self.post(delivery_selection.CHANGE, action="directory", generation=1, operation_id="directory")
        body = dict(operation_id="add", action="suggest", version_id=self.root["version_id"],
                    sha256=self.root["sha256"], line=0, issue="G2", budget=True)

        def send(**changes):
            return self.post(delivery_preflight.ROUTE, **dict(body, **changes))

        for invalid in (dict(issue="G1"), dict(issue="other"), dict(line=False), dict(line=-1),
                        dict(budget=False), dict(sha256="0"*64)):
            with self.assertRaises(ProjectError):
                send(**invalid)
        self.assertEqual(self.calls[delivery_repair.ROLE], 0)
        for stage, heading in zip(("G2", "G3", "G4"), ("## DBT", "## RT", "## LED")):
            request = dict(operation_id="add-"+stage, issue=stage)
            self.assertEqual(send(**request)["phase"], "writing")
            until(lambda: not self.server.execution.running)
            result = send(**request, action="suggest_status")
            self.assertEqual(result["phase"], "ready", result)
            self.assertTrue(result["append"].startswith(heading))
            self.assertEqual(result["check"]["layers"][stage], "pass")
            self.assertEqual(result["check"]["issues"], [])
            self.assertEqual(result, send(**request))
        with self.assertRaises(ProjectError):
            send(operation_id="add-G2", issue="G3")
        self.assertEqual(before, self.post(artifact_catalog.LIST_ROUTE)["artifacts"])
        self.assertEqual(self.calls[delivery_repair.ROLE], 3)
        self.assertFalse(self.calls[delivery_preflight.ROLE])

    def test_inspection_preview_is_scoped_replayable_and_never_saves(self):
        before = self.post(artifact_catalog.LIST_ROUTE)["artifacts"]
        from workbench.paths import ProjectError
        root = self.root
        body = dict(operation_id="preview",action="suggest",version_id=root["version_id"],sha256=root["sha256"],
                    line=12,issue="trigger",budget=True)
        def send(**changes):
            return self.post(delivery_preflight.ROUTE,**dict(body,**changes))
        with self.assertRaises(ProjectError):
            send(budget=False)
        with self.assertRaises(ProjectError):
            send(sha256="0"*64)
        self.assertEqual(send()["phase"],"writing")
        until(lambda: not self.server.execution.running)
        result = send(action="suggest_status")
        self.assertEqual(result["phase"],"ready",result)
        self.assertIn("示例修订",result["replacement"])
        self.assertEqual(set(result["check"]["layers"]), {"G1","G2","G3","G4"})
        self.assertEqual(result,send())
        with self.assertRaises(ProjectError):
            send(line=15)
        self.assertEqual(before,self.post(artifact_catalog.LIST_ROUTE)["artifacts"])
        self.assertEqual(self.calls[delivery_repair.ROLE],1)
        self.assertFalse(self.calls[delivery_preflight.ROLE])

    def test_success_preserves_source_and_rechecks_once(self):
        view = self.finish()
        self.assertEqual(view["repair"]["phase"], "reviewed", (view["repair"],self.calls))
        self.assertEqual(view["preflight"]["status"], "passed", (view["gaps"],view["preflight"], self.calls))
        self.assertFalse(view["owner"]["current"])
        self.assertNotEqual(view["root_id"], self.body["root_id"])
        self.assertFalse(view["repair"]["available"])
        self.assertEqual(self.finish()["root_id"], view["root_id"])
        self.assertEqual((self.calls[delivery_repair.ROLE],self.calls[delivery_preflight.ROLE]), (1,1))
        rows = self.post(artifact_catalog.LIST_ROUTE)["artifacts"]
        drafts = {i["version_id"]:i for i in rows if i["native_name"]=="gdd.md"}
        self.assertEqual(len(drafts),2)
        self.assertEqual(drafts[self.body["root_id"]]["sha256"], self.root["sha256"])
        self.assertEqual(drafts[view["root_id"]]["parent"]["version_id"], self.body["root_id"])
        from workbench.paths import ProjectError
        # The previous version is still a valid independent branch. This one already has its table.
        key = view["root_id"]
        for version in (key, self.body["root_id"]):
            with self.assertRaises(ProjectError):
                self.post(delivery_preflight.ROUTE, action="suggest", operation_id="invalid-"+version[:8],
                          version_id=version, sha256=drafts[key]["sha256"], line=0, issue="G2", budget=True)
        self.assertEqual(self.calls[delivery_repair.ROLE], 1)

    def test_obsolete_tree_or_missing_budget_never_dispatches(self):
        from workbench.paths import ProjectError
        for fields in ({"budget":False}, {"root_id":"stale"}, {"generation":0}):
            with self.assertRaises(ProjectError):
                self.post(delivery_preflight.ROUTE, **{**self.body,**fields})
        self.assertEqual(self.calls[delivery_repair.ROLE],0)

    def test_decision_and_bad_edits_cannot_approve(self):
        self.response.update(question="是否允许撤销？", append="")
        state = self.finish()["repair"]
        self.assertEqual(state["phase"],"question",state)
        self.assertEqual(state["note"],self.response["question"])
        self.body["operation_id"]="bad"
        self.response.update(PATCH, edits=[dict(original="missing", replacement="x")])
        view = self.finish()
        self.assertEqual(view["repair"]["phase"],"failed")
        self.assertEqual(view["root_id"],self.body["root_id"])
        self.assertEqual(self.calls[delivery_preflight.ROLE],0)
        for changes in ({"append":"no evidence"}, {"append":"[link](file://private)"},
                        {"edits":[dict(original="按 E",replacement="abc"),dict(original="按 E",replacement="abc")]}):
            with self.assertRaises(NativeOutcome):
                delivery_repair_text.apply(json.dumps({**PATCH, **changes}),SOURCE,self.path,{})
