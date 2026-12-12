"""Check scoped Codex replies and the native JSON-RPC notification boundaries."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from workbench.codex_reply import _reply_text
from workbench.codex_skill_scope import codex_app_server
from workbench.native import NativeOutcome


def event(method, *, thread="thread", turn="turn", **detail):
    return {"method": method, "params": {"threadId": thread, "turnId": turn, **detail}}


class CodexReplyTests(unittest.TestCase):
    def test_selected_text_is_emitted_during_the_turn_and_other_turns_are_excluded(self):
        text = []
        item = {"type": "agentMessage", "id": "reply"}

        def events():
            yield event("item/started", item=item)
            yield event("item/agentMessage/delta", itemId="reply", delta="first")
            self.assertEqual(text, ["first"])
            yield event("item/agentMessage/delta", thread="other", itemId="reply", delta="foreign")
            yield event("item/agentMessage/delta", turn="earlier", itemId="reply", delta="old")
            yield event("item/agentMessage/delta", itemId="other-item", delta="unowned")
            yield event("item/reasoning/textDelta", itemId="reply", delta="reasoning")
            yield event("item/agentMessage/delta", itemId="reply", delta=" second")
            yield event("item/completed", item={**item, "text": "first second"})
            yield {"method": "turn/completed", "params": {"threadId": "thread",
                   "turn": {"id": "turn", "status": "completed"}}}

        self.assertEqual(_reply_text(events(), "thread", "turn", text.append), "first second")
        self.assertEqual(text, ["first", " second"])

    def test_unexpected_tool_and_approval_frames_stop_without_returning_text(self):
        for frame in (
            event("item/started", item={"type": "commandExecution", "id": "tool"}),
            {"method": "item/commandExecution/requestApproval", "id": 44, "params": {}},
        ):
            with self.subTest(frame=frame), self.assertRaises(NativeOutcome) as error:
                _reply_text([frame], "thread", "turn", lambda _: self.fail("Exposed tool data"))
            self.assertEqual(error.exception.diagnostic, "codex_scope_unverified")

    def test_stdio_transport_keeps_notifications_both_before_and_after_turn_acknowledgment(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        fixture = root / "fake-codex.py"
        fixture.write_text(
            """import json
import sys

def send(value):
    print(json.dumps(value), flush=True)

for line in sys.stdin:
    request = json.loads(line)
    if request["method"] == "initialize":
        send({"id": request["id"], "result": {}})
    elif request["method"] == "turn/start":
        send({"method": "before", "params": {}})
        send({"id": request["id"], "result": {"turn": {"id": "exact-turn"}}})
        send({"method": "after", "params": {}})
        break
""", encoding="utf-8",
        )
        with codex_app_server(sys.executable, [str(fixture)], root, None, streaming=True) as (request, events, _):
            self.assertEqual(request("turn/start", {}, capture=True)["turn"]["id"], "exact-turn")
            self.assertEqual([record["method"] for record in events(Event())], ["before", "after"])
