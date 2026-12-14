"""Open Local 01 owner_access without a console (ADR-0035)."""

import sys

sys.dont_write_bytecode = True

from workbench.remote_runtime import launch


if __name__ == "__main__":
    launch("workbench.owner_access")
