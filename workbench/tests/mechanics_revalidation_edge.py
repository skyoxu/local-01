"""Pair isolated Edge to the real workbench with a staged legacy extraction."""
from pathlib import Path

from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_mechanics_revalidation import Revalidate


def run():
    case = Revalidate("test_read_only_reparse_across_workers")
    try:
        case.setUp()
        case.reject()
        case.server.execution.worker_id = "restart"
        result = harness(case.server, "revalidate", case.workspace.path / "profile", lambda *_: None,
                         script=Path(__file__).with_suffix(".cjs"), task=case.job["task_id"])
        assert case.sent == ["extraction", "review"]
        assert case.rows()[1]["dispatches"] == 1
        print(result)
    finally:
        case.doCleanups()


if __name__ == "__main__":
    run()
