"""ADR-0047. Real Edge against isolated services with deterministic model replies."""
import json
from pathlib import Path
from unittest import TestCase

from workbench.tests.evidence_service import EvidenceService
from workbench.tests.pillar_fixtures import insufficient
from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_mechanics_feedback import TEXT, fixture
from workbench.tests.test_rule_check_lineage import _TEXT


def transitions():
    def step(origin, event, dest, fact, guards=(), updates=()):
        return dict(origin=origin, event=event, destination=dest, facts=[fact],
                    guards=list(guards), updates=list(updates), mode="deterministic")
    end = [dict(state="end", fact="play")]
    return dict(initial="turn", initial_fact="tick", complete=True, values=["energy=0"],
                resources=["energy"], targets=end, exits=end, steps=[
                    step("turn", "recover", "active", "fill", updates=["energy=1"]),
                    step("active", "draw", "active", "draw"),
                    step("active", "play", "end", "play", ["energy>=1"], ["energy-=1"])])


class Example(EvidenceService, TestCase):
    def respond(self, work, _):
        work.transition("session_ready", session_id="ses_"+work.task["task_id"])
        work.before_send(running=True)
        if work.pillars:
            self.sent.append("pillars")
            return {"text": json.dumps(insufficient())}
        self.sent.append("mechanics")
        raw = fixture()
        for group in raw["mechanisms"]:
            for fact in group["facts"]:
                fact["source_refs"][0]["source_id"] = work.mechanics.source_id
        raw["playability"] = transitions()
        if self.excluded:
            graph = raw["playability"]
            graph["complete"] = False
            graph["values"].append("uses=0")
            graph["steps"][-1]["updates"].append("uses+=1")
            graph["steps"].append(dict(graph["steps"][-1], event="empty", guards=["energy<=0"]))
        if self.incomplete:
            graph = raw["playability"]
            graph["values"] = []
            graph["steps"].append(dict(graph["steps"][-1],event="bonus",guards=["charge>=1"]))
        cards = raw["mechanisms"][0]["facts"]
        cards[0]["detail"] = "UNTRUSTED_DETAIL"
        if self.partial:
            broken = cards[2]
            broken["source_refs"][0]["quote"] = "REJECTED_CLAIM_"+str(len(self.sent))
            if "facts" in work.output_schema["properties"]:
                raw = dict(facts=[broken], quantities=[])
        return {"text": json.dumps(raw)}


def run(partial, incomplete=False, excluded=False):
    case = Example()
    try:
        case.setUp()
        case.partial = partial
        case.incomplete = incomplete
        case.excluded = excluded
        case.save(TEXT+"\n\n能量初始为零。每次恢复到一点，出牌消耗一点后结束。\n\n"+_TEXT+
                  "\n## 核心循环\n1. 查看手牌，决定如何出牌。\n2. 执行动作。\n3. 查看反馈。\n4. 进入下一轮。")
        expected = ["mechanics"]*6 if partial else ["mechanics","pillars"]
        jobs = case.wait_for(lambda rows: len(rows) >= 2 and case.sent == expected and
                             not case.server.execution.running)
        assert jobs[1]["dispatches"] == expected.count("mechanics")
        assert jobs[1]["state"] == ("failed" if partial else "completed")
        assert bool(jobs[1]["result_id"]) != partial
        snapshot = case.report(jobs[1])["save_evidence"]
        if partial:
            assert not snapshot.get("mechanics") and not snapshot.get("mechanics_ready")
            assert not snapshot.get("analysis") and len(jobs) == 2
            payload = json.dumps(snapshot)
            assert "UNTRUSTED_DETAIL" not in payload and "REJECTED_CLAIM" not in payload
        else:
            assert snapshot["mechanics"]["verified_fact_count"] == 7
        result = harness(case.server, "mechanics-proof", case.workspace.path / "profile",
                         lambda expect, send: None, script=Path(__file__).with_suffix(".cjs"), partial=partial,
                         incomplete=incomplete, excluded=excluded)
        assert case.sent == expected
        print(result)
    finally:
        case.doCleanups()


def oversized():
    from workbench.tests.test_mechanics_recovery_scale import OversizedExtraction
    case = OversizedExtraction()
    try:
        case.setUp()
        case.oversized_job()
        result = harness(case.server, "mechanics-proof", case.workspace.path / "profile",
                         lambda expect, send: None, script=Path(__file__).with_suffix(".cjs"),
                         oversized=True)
        assert case.sent == []
        print(result)
    finally:
        case.doCleanups()


if __name__ == "__main__":
    import sys
    if len(sys.argv)==1 or sys.argv[1]=="oversized":
        oversized()
    if len(sys.argv)==1 or sys.argv[1]=="partial":
        run(True)
    if len(sys.argv)==1 or sys.argv[1]=="complete":
        run(False)
    if len(sys.argv)==1 or sys.argv[1]=="incomplete":
        run(False, True)
    if len(sys.argv)==1 or sys.argv[1]=="excluded":
        run(False, excluded=True)
