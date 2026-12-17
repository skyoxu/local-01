"""ADR-0046. Replace invalid selection in a paired Edge profile without dispatching work."""
from pathlib import Path
from unittest.mock import patch

from workbench import delivery_selection
from workbench.tests import delivery_match_edge as fixtures


def run():
    t = fixtures.PairedStudio()
    try:
        t.setUp()
        t.server.execution.gds = fixtures.ChatFixtureRegistry()
        t.server.execution.login.status = lambda: {"workspace_id": t.instance.workspace_id, "status": "unknown"}
        t.index.set_executor(fixtures.NAME, t.opened["id"], "codex")
        fixtures.publish_brief(t.store, 1)
        root = t.publish("first", t.gdd, 0)["root"]
        initial = delivery_selection.request(t.store, delivery_selection.CHANGE, dict(
            t.address, generation=0, action="prepare", version_id=root, operation_id="pick"))
        old = initial["pins"]["mechanics"]
        alt = t.save_mechanics("later")["result_id"]
        t.save_pillars("alternate-pillars")
        t.store.discard_mechanics(dict(
            t.address, task_id=old["task_id"], operation_id="discard-outcome", result_id=old["id"],
            source_id=t.source["id"], fact_id="reveal", reason="No longer usable"))
        with patch.object(t.server.execution, "_schedule", side_effect=AssertionError("No dispatch")) as schedule:
            proof = fixtures.harness(t.server, "verify", t.root / "profile", lambda *_: None,
                                     script=Path(__file__).with_suffix(".cjs"), root=root, alt=alt)
            final = delivery_selection.request(t.store, delivery_selection.READ, t.address)
            assert final["eligible"] and final["pins"]["mechanics"]["id"] == alt
            assert final["pins"]["pillars"]["mechanics"] == alt
            assert final["pins"]["brief"] == initial["pins"]["brief"]
            schedule.assert_not_called()
            print(proof)
    finally:
        t.doCleanups()


if __name__ == "__main__":
    run()
