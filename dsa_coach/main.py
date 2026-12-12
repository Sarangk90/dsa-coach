"""Package CLI entrypoint for DSA Coach Studio.

Usage:
    dsa-coach [--port 8000] [--no-browser]
"""

from __future__ import annotations

import sys


def main() -> None:
    """Main package entrypoint."""
    if len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h"):
        print(__doc__)
        return

    from coach import main as studio_main

    studio_main()


if __name__ == "__main__":
    main()
