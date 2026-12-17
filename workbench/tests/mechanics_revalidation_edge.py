"""Pair isolated Edge to the real workbench with a staged legacy extraction."""
from pathlib import Path
from unittest.mock import patch

from workbench import save_evidence
from workbench.tests.test_mechanics_feedback import TEXT
from workbench.tests.test_rule_check_lineage import _TEXT

from workbench.tests.studio_workflow_edge import harness
from workbench.tests.test_mechanics_revalidation import Revalidate


def run():
    case = Revalidate("test_read_only_reparse_across_workers")
    try:
        case.setUp()
        with patch("workbench.tests.test_mechanics_revalidation.TEXT", TEXT + "\n" + _TEXT):
            case.reject(save_evidence.CADENCE_RULES)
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
