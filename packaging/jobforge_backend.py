"""Entry point of the packaged backend (the desktop app's sidecar): `jobforge-backend serve ...`, no Python needed."""

import multiprocessing
import os
import sys


def main() -> None:
    multiprocessing.freeze_support()
    from jobforge.config import home

    # A one-file build unpacks into a temporary folder that's deleted on exit: keep a downloaded browser in the
    # user's JobForge folder instead (only used when Google Chrome isn't installed).
    if os.environ.get("PLAYWRIGHT_BROWSERS_PATH") in (None, "", "0"):
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(home() / "browsers")
    from jobforge.cli import main as cli

    sys.exit(cli())


if __name__ == "__main__":
    main()
