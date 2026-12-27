#!/usr/bin/env python3
"""DSA Coach Studio entrypoint.

Usage:
    python coach.py [--port 8000] [--no-browser]
    python coach.py web [--port 8000] [--no-browser]
"""

from __future__ import annotations

import sys


def cmd_web(port: int = 8000, open_browser: bool = True) -> None:
    """Launch the local-only FastAPI + React DSA Mastery Studio."""
    import threading
    import time
    import webbrowser

    import uvicorn

    from dsa_coach.ai.client import active_model
    from dsa_coach.api.app import DEFAULT_FRONTEND_DIST, create_app
    from dsa_coach.domain import credit

    url = f"http://127.0.0.1:{port}"
    print(f"Starting DSA Coach Studio at {url}")
    if not (DEFAULT_FRONTEND_DIST / "index.html").exists():
        print(
            "Note: frontend/dist not built yet. Run `cd frontend && npm install && npm run build` "
            "or run Vite dev server (`npm run dev`)."
        )
    model = active_model()
    credit.EXPLAINED_RELEASED = model in credit.CHECKED_COACHES
    if not credit.EXPLAINED_RELEASED:
        print(
            f"Note: the Explained label is off. {model or 'No coach model'} has not "
            "passed the accuracy check (see README). Your explanations are still saved."
        )
    print("Press Ctrl+C to stop")

    if open_browser:

        def _open_when_ready() -> None:
            time.sleep(0.8)
            webbrowser.open(url)

        threading.Thread(target=_open_when_ready, daemon=True).start()

    app = create_app()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def main() -> None:
    """Main entrypoint — launches the unified browser studio."""
    argv = sys.argv[1:]
    if argv and argv[0] in ("--help", "-h"):
        print(__doc__)
        return

    if argv and argv[0].lower() == "web":
        argv = argv[1:]

    port = 8000
    open_browser = "--no-browser" not in argv
    if "--port" in argv:
        idx = argv.index("--port")
        if idx + 1 < len(argv):
            port = int(argv[idx + 1])

    cmd_web(port=port, open_browser=open_browser)


if __name__ == "__main__":
    main()
