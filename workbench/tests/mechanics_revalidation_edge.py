"""Pair isolated Edge to the real workbench with a staged legacy extraction."""
from pathlib import Path
from threading import Event
from unittest.mock import patch

from workbench import save_evidence
from workbench.tests.test_mechanics_feedback import TEXT, fixture
from workbench.tests.test_gdd_focus import reply
from workbench.tests.test_rule_check_lineage import _RT
from workbench.tests.test_rule_check_lineage import _TEXT

from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_mechanics_revalidation import Revalidate


def run(repair=False, prior=0):
    case = Revalidate("test_read_only_reparse_across_workers")
    try:
        case.setUp()
        text = TEXT + "\n" + _TEXT
        if repair:
            text = text.replace(_RT, """## RT
| 流程 | 编号 | 类型 | 条件 | 动作 | 初始状态 | 预期分支 |
|---|---|---|---|---|---|---|
| 战斗 | b | 分支 | 生命=0，且场次=1 或 2 | 奖励 | | |
| 战斗 | c | 兜底 | 否则 | 继续 | | |
| 战斗 | s | 场景 | | | 生命=0，场次=2 | b |
| 战斗 | t | 场景 | | | 生命=1，场次=1 | c |
""")
        rejected = fixture()
        if repair:
            rejected["mechanisms"][0]["facts"][1]["depends_on"] = ["draw"]
        with patch("workbench.tests.test_mechanics_revalidation.TEXT", text), \
                patch("workbench.tests.test_mechanics_revalidation.fixture", return_value=rejected), \
                patch.dict(save_evidence.LAYER_RULES, G3="rt-1" if repair else "rt-2"):
            # ADR-0047. An explicit recheck may resume a nonzero correction round.
            if prior:
                case.legacy_rounds(prior)
            else:
                case.reject(save_evidence.TRIGGER_RULES)
        release = Event()
        reviewed = Event()

        def coordinate(expect, send):
            if repair:
                try:
                    expect("correcting")
                finally:
                    release.set()
            try:
                expect("reviewing")
            finally:
                reviewed.set()

        def respond(work, directory):
            if work.mechanics and repair:
                assert release.wait(35)
            if work.pillars:
                assert reviewed.wait(35)
            if work.mechanics or work.pillars:
                return case.respond(work, directory)
            work.transition("session_ready", session_id="ses_" + work.task["task_id"])
            work.before_send(running=True)
            return reply("每回合抽牌")
        case.server.execution.adapters["opencode"] = respond
        case.server.execution.worker_id = "restart"
        result = harness(case.server, "revalidate", case.workspace.path / "profile", coordinate,
                         script=Path(__file__).with_suffix(".cjs"), task=case.job["task_id"], repair=repair, prior=prior)
        assert case.sent == ["extraction"] * (1 + prior + repair) + ["review"], case.sent
        assert case.rows()[1]["dispatches"] == 1 + prior + repair
        if repair:
            report = case.report(case.rows()[0])
            assert report["layers"]["G3"]["status"] == "pass"
            assert report["save_evidence"]["jobs"][0]["state"] == "completed"
        print(result)
    finally:
        case.doCleanups()


if __name__ == "__main__":
    run()
    run(True)
    run(True, 1)
