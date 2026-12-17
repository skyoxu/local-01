"""ADR-0041. Real Edge, synthetic model replies and a disposable workspace."""

from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from workbench import brief_progress, question_groups
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.gds_registry import GDSRegistry
from workbench.instance import PROJECTS_ROUTE, Workspace
from workbench.tests.resume_edge import ROOT, service
from workbench.tests.test_guide_brief import DATA, envelope


def main():
    calls, contexts = [], []

    def respond(work, _):
        task = work.task
        work.transition("session_ready", session_id=task["session_id"] or "ses_" + task["task_id"])
        work.before_send(running=True)
        calls.append((task["role"], work.prompt))
        if work.design_flow:
            return {"text": json.dumps(dict(project_id=work.store.project_id, base_revision=0,
                                            workflow_id=brief_progress.ID, mode="create", source_id=""))}
        if work.workflow:
            if work.workflow.initial_prompt == "Create brief with optional questions":
                if work.prompt == "I have not decided yet":
                    assert work.workflow.saved_checkpoint["step"] == "loop"
                    return {"text": envelope("loop", dict.fromkeys(DATA, ""), "暂存本组：Which loop?", answer_options=[
                        dict(step="scope", answers=["One puzzle", "Two rooms"], recommended=1)])}
                if work.prompt == "Calm":
                    assert work.workflow.saved_checkpoint["discussion_context"]["text"].startswith("Which feeling?")
                if work.prompt.startswith(question_groups.command("guided")):
                    assert work.workflow.saved_checkpoint["deferred_from"]
                    assert not work.workflow.saved_checkpoint["brief"]["loop"]
                    return {"text": envelope(brief_progress.REVIEW, DATA)}
                return {"text": envelope("players", dict.fromkeys(DATA, ""), "Which audience?", answer_options=[
                    dict(step="players", answers=["Solo players", "Friends", "Families"], recommended=3),
                    dict(step="loop", answers=["Rotate the room", "Move the door"], recommended=2),
                    dict(step="scope", answers=["One puzzle", "Two rooms"], recommended=1)])}
            if work.workflow.attempt_no == 1:
                return {"text": envelope("players", dict(DATA, players=""), "Who plays this game?",
                                             answer_options=[dict(step="players",answers=["Kids","Parents"],recommended=2)])}
            if work.prompt == "采纳简报":
                return {"text": json.dumps({"stage_output": "Readable malformed draft"})}
            return {"text": envelope(brief_progress.REVIEW, DATA)}
        if work.prompt.startswith("请为当前创作问题补齐回答与建议"):
            assert "Which family members play together?" in work.prompt
            assert "Unsent child draft" not in work.prompt and "Keep main draft" not in work.prompt
            return {"text": "Parents｜【建议】Siblings"}
        contexts.append(json.loads(work.model_prompt.rsplit("\n", 1)[1]))
        text = contexts[-1]["creator_message"]
        replies = {"What time is it?": "Main channel response",
                   "Enough for a prototype": "Notes about the prototype. " * 175 + "OK.\n可以起草：Keep the core choice.",
                   "I am unsure which style": "OK.\n换组提问：How large?｜One room｜【建议】Two rooms",
                   "One room": "OK.\n换组提问：Which feeling?｜【建议】Calm｜Tense",
                   "Still exploring": "OK.\n更新问题：Which style?｜Fast｜【建议】Relaxed",
                   "Target a family audience instead": "Understood.\n更新问题：Which family members play together?",
                   "Drop audience targeting entirely": "Understood.\n问题已过时：Audience targeting has been dropped.",
                   "Tell me about the weather": "Unrelated main reply",
                   "Return to the original audience question": "OK.\n恢复原问题：The original audience applies.",
                   "Keep puzzle fans as the audience": "Agreed.\n建议回复：Puzzle fans"}
        return {"text": replies.get(text, "Plain reply despite pending child")}

    with TemporaryDirectory(dir=ROOT / "logs", prefix="main-checkpoint-") as tmp:
        root = Path(tmp).resolve()
        private = root / "private"
        private.mkdir()
        workspace = Workspace(root, uuid4().hex, private / "service.json")
        with service(workspace, Counter()) as server:
            server.execution.adapters = {"opencode": respond}
            server.execution.gds = GDSRegistry()
            api = server.instance
            api.request("POST", PROJECTS_ROUTE, dict(name="Harbor", skip_research=True))
            api.request("POST", PROJECTS_ROUTE, dict(name="Shore", skip_research=True))
            ticket = api.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
            file = root / "pair.html"
            file.write_text(bootstrap_form(api.url, ticket), encoding="utf-8", newline="\n")
            run = subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], cwd=ROOT,
                                 input=file.as_uri(), capture_output=True, timeout=85, encoding="utf-8")
            if run.returncode:
                raise AssertionError(str(calls) + run.stderr[-1800:])
            assert len(contexts) == 12
            assert calls[-1][1].startswith(question_groups.command("guided"))
            assert contexts[-1]["requested_child_context"]["question_groups"]["remaining"] == 3
            assert contexts[-4]["requested_child_context"]["question_groups"]["remaining"] == 4
            contexts = contexts[:-4]
            boundary = next(i for i, (_, prompt) in enumerate(calls) if prompt == "Create brief with optional questions")
            calls = calls[:boundary]
            assert len(contexts) == 8 and contexts[1]["requested_child_context"]["question"] == "Who plays this game?"
            assert [c["requested_child_context"]["previous_advice"]["kind"] for c in contexts[2:6]] == [
                "update", "stale", "stale", "restore"]
            assert calls[-4][1] == "Puzzle fans" and calls[-1][0] == "project-chat", calls
            assert not contexts[-1]["requested_child_context"]["can_propose"]
            print(run.stdout.strip())


if __name__ == "__main__":
    main()
