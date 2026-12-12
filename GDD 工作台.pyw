"""Open the GDD workbench without a Windows console."""

import sys

sys.dont_write_bytecode = True

from workbench.launcher import main


if __name__ == "__main__":
    raise SystemExit(main())
