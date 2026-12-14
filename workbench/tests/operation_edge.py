"""Exercise Studio and invited Studio in isolated Edge profiles. ADR-0035.

The loopback Worker fixture maps a test origin only, verifies the browser's
own origin and forwards a signed, ephemeral guest assertion. No real accounts,
Windows credentials, sharing service, project data or model requests.
"""

from base64 import b64encode
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier, Lock
import unittest
from unittest.mock import patch
from uuid import uuid4

from workbench import artifact_catalog, operation_rounds
from workbench.browser import TICKET_ROUTE, bootstrap_form
from workbench.instance import PROJECTS_ROUTE
from workbench.invitations import GuestAccess, Registry
from workbench.tests.delivery_gateway import loopback_worker
from workbench.invited_tests import GatewayFixture
from workbench.project_chat import SEND_ROUTE
from workbench.projects import DATABASE, ProjectIndex
from workbench.shared_tests import SharedTests
from workbench.tests.artifact_catalog_edge import ROOT, adapter_for, until
from workbench.tests.test_project_chat import ChatFixtureRegistry


@contextmanager
def simultaneous_entry(rounds, enabled):
    """Release both real HTTP workers together at the reservation boundary."""
    arrivals = []
    if not enabled:
        yield arrivals
        return
    barrier, lock = Barrier(2, timeout=7), Lock()
    enter = rounds.enter

    def wait_for_peer(epoch, subject=operation_rounds.LOCAL, *args):
        with lock:
            first_pair = len(arrivals) < 2
            if first_pair:
                arrivals.append("local" if subject == operation_rounds.LOCAL else "guest")
        if first_pair:
            barrier.wait()
        return enter(epoch, subject, *args)

    with patch.object(rounds, "enter", wait_for_peer):
        yield arrivals
    assert sorted(arrivals) == ["guest", "local"]


def compare_writes(report, before, after):
    writes = report["writes"]
    assert len(writes) == 2 and {w["entrance"] for w in writes} == {"guest", "observer"}
    assert {w["role"] for w in writes} == {"operator", "observer"}
    assert len({w["name"] for w in writes}) == 2
    for w in writes:
        assert w["name"] not in before
        w["persisted"] = w["name"] in after
        w["success"] = w["status"] == 200 and w["result"] == "created" and w["persisted"]
    report["successful_writes"] = sum(w["success"] for w in writes)
    authorized = {w["name"] for w in writes if w["role"] == "operator" and w["success"]}
    report["unauthorized_writes"] = len(set(after) - set(before) - authorized) + sum(
        after.get(name) != state for name, state in before.items())
    assert report["successful_writes"] == 1 and report["unauthorized_writes"] == 0
    observer, = (w for w in writes if w["role"] == "observer")
    assert (observer["status"], observer["result"], observer["persisted"]) == (403, "observer_only", False)
    for stale in report["stale_writes"]:
        assert stale["name"] not in after
        assert (stale["status"], stale["result"]) == (401, "round_ended")


def seed_standalone(server, scope, calls):
    from workbench.execution import RUN_ROUTE, ExecutionStore
    from workbench.tests.gds_publication_fixture import publish_brief
    from workbench.tests.test_gds_execution import native_text

    def adapter(work, directory):
        work.transition("session_ready", session_id="private-" + work.task["task_id"])
        work.before_send(running=True)
        if work.workflow:
            calls.append("independent")
            return native_text("awaiting_answer", "discovery", question="Choose a mode.",
                               choices=("Express", "Facilitative"))
        calls.append("independent-chat")
        return {"text": "Standalone reply"}

    server.execution.gds = ChatFixtureRegistry()
    server.execution.adapters = {"opencode": adapter}
    instance = server.instance
    store = ExecutionStore(server.project_index(), scope["name"], scope["project_id"], server.workspace.id,
                           server.workspace.record.parent, server.execution.worker_id)
    publish_brief(store, 0)
    parent = instance.request("POST", RUN_ROUTE, dict(
        **scope, workflow_id="gds-gdd", operation_id="independent-start", prompt="Private bootstrap",
        mode="interactive", base_revision=0))
    until(lambda: "independent" in calls and not server.execution.running)
    attachment = dict(filename="separate.txt", content_base64=b64encode(b"Hidden sample").decode("ascii"))
    instance.request("POST", SEND_ROUTE, dict(
        **scope, operation_id="independent-message", text="Standalone discussion", base_revision=0,
        child_task_id=parent["task_id"], thread_id=None, attachment=attachment))
    until(lambda: "independent-chat" in calls and not server.execution.running)
    return parent["task_id"], attachment


class DualEntrance(GatewayFixture, unittest.TestCase):
    def prepare(self, access):
        directory = self.enterContext(TemporaryDirectory(dir=ROOT / "logs", prefix="operator-members-"))
        registry = Registry(directory, self.config)
        self.guest = "fixture@example.org"
        registry.change("add", self.guest)
        members = registry.read()
        members[self.guest]["state"] = "active"
        registry.write(members)
        guest = GuestAccess(self.config, registry)
        guest.keys = access.keys
        SharedTests.prepare(self, guest)
        gateway = self.gateway
        self.addCleanup(gateway.sharing.close)

        self.gateway = loopback_worker(self, access, gateway)

    def snapshot(self):
        result = {}
        for item in self.desktop.project_index().scan():
            assert item["status"] == "ready"
            name = item["name"]
            path = self.workspace.path / "gdd-projects" / name / DATABASE
            with self.desktop.project_index().project_observation(name) as (db, *_):
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema")}
                counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if table in tables else 0
                          for table in ("executor_attempt", "project_chat_turn", "handoff_confirmation", "navigation_item")}
                result[name] = dict(sha256=sha256(path.read_bytes()).hexdigest(), **counts)
        return result

    def clock_data(self, subject=None):
        from workbench.tests.test_conversation_state import draft, view
        with self.desktop.project_index().project_observation("Clock") as (db, _, _, identity):
            private = ("conversation_view", "conversation_position")
            if subject is not None:
                (row,) = db.execute("SELECT * FROM conversation_view")
                assert tuple(row)[:5] == (self.workspace.id, identity, subject, "", 1)
                assert json.loads(row["view"]) == view(drafts=[draft("Unsent fixture")])
                (position,) = db.execute("SELECT * FROM conversation_position")
                assert tuple(position)[:4] == (self.workspace.id, identity, subject, "")
                assert position["selected_ns"] > 0
                assert position["cursor"] == db.execute("SELECT max(cursor) FROM executor_event").fetchone()[0]
            # Compare every other table, index, trigger and row, including their schema.
            lines = (line for line in db.iterdump() if not any(
                line.startswith((f'CREATE TABLE {table} ', f'INSERT INTO "{table}" ')) for table in private))
            return sha256("\n".join(lines).encode()).hexdigest()

    def exercise(self):
        server = self.desktop
        instance = server.instance
        calls = []
        server.execution.gds = ChatFixtureRegistry()
        server.execution.adapters = {"opencode": adapter_for(calls)}
        server.execution.login.status = lambda: {"workspace_id": self.workspace.id, "status": "connected"}
        project = instance.request("POST", PROJECTS_ROUTE, {"name": "Harbor"})["project"]
        clock = instance.request("POST", PROJECTS_ROUTE, {"name": "Clock"})["project"]
        scope = {"name": "Harbor", "project_id": project["id"]}
        def attachment(name):
            return dict(filename=name, content_base64=b64encode(b"Hidden sample").decode("ascii"))

        first = instance.request("POST", SEND_ROUTE, dict(
            **scope, operation_id="question", text="Tide B", base_revision=0, main=True,
            thread_id=None, attachment=attachment("main.txt")))["turn"]
        until(lambda: "chat-B" in calls and not server.execution.running)
        design = instance.request("POST", SEND_ROUTE, dict(
            **scope, operation_id="design", text="Brief B", base_revision=0, main=True, kind="design",
            previous_operation="question", thread_id=first["thread_id"]))["turn"]
        until(lambda: "brief-B" in calls and not server.execution.running)
        instance.request("POST", SEND_ROUTE, dict(
            **scope, operation_id="discussion", text="Child A", base_revision=0, child_task_id=design["task"]["task_id"],
            thread_id=first["thread_id"], attachment=attachment("child.txt")))
        until(lambda: "chat-A" in calls and not server.execution.running)
        item, = instance.request("POST", artifact_catalog.LIST_ROUTE, scope)["artifacts"]
        assert item["status"] == "candidate"
        seed_standalone(server, {"name": "Clock", "project_id": clock["id"]}, calls)
        instance.request("POST", operation_rounds.END, {"action": "end"})
        baseline = self.snapshot()
        original_clock = self.clock_data()
        before_creation = []
        create = ProjectIndex.create

        def verify_draft(index, name, **options):
            # The only authorized prior changes are the operator's private position and one exact edit.
            subject = server.rounds.operator
            assert subject not in (None, operation_rounds.LOCAL) and name == "Synthetic guest"
            assert self.clock_data(subject) == original_clock
            observed = self.snapshot()
            assert set(observed) == set(baseline) and observed["Harbor"] == baseline["Harbor"]
            before_creation.append(observed)
            return create(index, name, **options)

        assert calls == ["chat-B", "design-B", "brief-B", "chat-A", "independent", "independent-chat"]
        seed_dispatches = len(calls)
        token = self.signed(email=self.guest, sub="guest-edge")
        reports = []
        for first_user in ("local", "guest", "concurrent"):
            ticket = instance.request("POST", TICKET_ROUTE, {"source": "launcher"})["ticket"]
            page = self.workspace.path / "pair.html"
            page.write_text(bootstrap_form(instance.url, ticket), encoding="utf-8", newline="\n")
            data = dict(bootstrap=page.as_uri(), invited=f"http://127.0.0.1:{self.port}/",
                        first=first_user, assertion=token, second=self.token)
            concurrent = first_user == "concurrent"
            with simultaneous_entry(server.rounds, concurrent) as arrivals, patch.object(ProjectIndex, "create", verify_draft):
                result = subprocess.run(
                    ["node", str(Path(__file__).with_suffix(".cjs"))], input=json.dumps(data), cwd=ROOT,
                    timeout=80, capture_output=True, encoding="utf-8",
                )
            if result.returncode:
                raise AssertionError(result.stderr[-1800:].replace(token, "[fixture]").replace(self.token, "[fixture]"))
            assert server.browser_sessions.used(ticket)
            assert server.rounds.operator is None
            current = self.snapshot()
            report = json.loads(result.stdout)
            if concurrent:
                report["reservation_arrivals"] = arrivals
                (verified,) = before_creation
                report["authorized_private_draft"] = True
                report["before_creation"] = verified
                compare_writes(report, verified, current)
            else:
                assert current == baseline and not report["writes"]
            assert len(calls) == seed_dispatches
            reports.append(report)
        after = self.snapshot()
        def total(snapshot, table):
            return sum(row[table] for row in snapshot.values())
        attempts = total(after, "executor_attempt") - total(baseline, "executor_attempt")
        confirmations = total(after, "handoff_confirmation") - total(baseline, "handoff_confirmation")
        assert attempts == confirmations == 0
        return {"entrances": reports, "before": baseline, "after": after,
                "controlled_seed_dispatches": seed_dispatches, "additional_dispatches": len(calls) - seed_dispatches,
                "new_attempts": attempts, "successful_writes": reports[-1]["successful_writes"],
                "unauthorized_writes": reports[-1]["unauthorized_writes"], "model_calls": 0, "new_h1": confirmations}


def main():
    DualEntrance.setUpClass()
    case = DualEntrance()
    try:
        case.setUp()
        report = case.exercise()
    finally:
        case.doCleanups()
    run_id = uuid4().hex
    output = ROOT / "logs/local01/workflow-build/checks" / f"7.1-edge-{run_id}.json"
    output.parent.mkdir(exist_ok=True, parents=True)
    report.update(run_id=run_id, finished_utc=datetime.now(timezone.utc).isoformat(),
                  real="Edge, paired service, Studio, gateway checks, SQLite",
                  controlled="Worker binding, signed invited identity, synthetic data, adapters, login status",
                  launcher_tested=False, real_identity_tested=False)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(output.relative_to(ROOT))


if __name__ == "__main__":
    main()
