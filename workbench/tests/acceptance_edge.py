"""Run the isolated invitation page in two fresh Edge contexts (ADR-0035)."""

import json
from pathlib import Path
import subprocess

from workbench.invited_tests import InvitedTests


def main():
    InvitedTests.setUpClass()
    fixture = InvitedTests()
    try:
        fixture.setUp()
        data = dict(port=fixture.port, origin=fixture.origin, first=fixture.token, second=fixture.signed(sub="second"))
        subprocess.run(["node", str(Path(__file__).with_suffix(".cjs"))], input=json.dumps(data),
                       text=True, timeout=45, check=True)
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
