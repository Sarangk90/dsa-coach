#!/usr/bin/env python3
"""DSA Coach entrypoint.

Usage:
    python coach.py                     - Start interactive AI coach (terminal)
    python coach.py web [--port 8000]   - Launch unified Socratic browser studio
    python coach.py dashboard           - Open legacy Streamlit progress dashboard
    python coach.py dashboard --daemon  - Start dashboard in background
    python coach.py dashboard --stop    - Stop background dashboard
"""

from __future__ import annotations

import sys


def cmd_web(port: int = 8000, open_browser: bool = True) -> None:
    """Launch the local-only FastAPI + React unified browser studio."""
    import threading
    import time
    import webbrowser

    import uvicorn

    from dsa_coach.api.app import DEFAULT_FRONTEND_DIST, create_app

    url = f"http://127.0.0.1:{port}"
    print(f"Starting DSA Coach Studio at {url}")
    if not (DEFAULT_FRONTEND_DIST / "index.html").exists():
        print(
            "Note: frontend/dist not built yet. Run `cd frontend && npm install && npm run build` "
            "or run Vite dev server (`npm run dev`)."
        )
    print("Press Ctrl+C to stop")

    if open_browser:

        def _open_when_ready() -> None:
            time.sleep(0.8)
            webbrowser.open(url)

        threading.Thread(target=_open_when_ready, daemon=True).start()

    app = create_app()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def cmd_dashboard(daemon: bool = False, stop: bool = False) -> None:
    """Launch the Streamlit progress dashboard."""
    import os
    import signal
    import subprocess
    from pathlib import Path

    pid_file = Path.home() / ".dsa-coach" / "dashboard.pid"
    log_file = Path.home() / ".dsa-coach" / "dashboard.log"

    pid_file.parent.mkdir(parents=True, exist_ok=True)

    if stop:
        if pid_file.exists():
            pid = int(pid_file.read_text().strip())
            try:
                os.kill(pid, signal.SIGTERM)
                pid_file.unlink()
                print(f"Dashboard server stopped (PID {pid})")
            except ProcessLookupError:
                pid_file.unlink()
                print("Dashboard server was not running")
        else:
            print("No dashboard server running")
        return

    if pid_file.exists():
        pid = int(pid_file.read_text().strip())
        try:
            os.kill(pid, 0)
            print(f"Dashboard already running (PID {pid})")
            print("Open: http://localhost:8501")
            print("Stop with: python coach.py dashboard --stop")
            return
        except ProcessLookupError:
            pid_file.unlink()

    project_root = Path(__file__).parent
    dashboard_path = project_root / "dsa_coach" / "web" / "dashboard.py"

    # Streamlit runs the script with sys.path[0] set to the script's own folder,
    # not the project root, so the `dsa_coach` package would not be importable
    # unless it happens to be installed. Put the project root on PYTHONPATH so the
    # dashboard works regardless of install state (e.g. a stale editable install
    # after the project folder is renamed).
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{project_root}{os.pathsep}{existing_pythonpath}"
        if existing_pythonpath
        else str(project_root)
    )

    if daemon:
        with log_file.open("w") as log:
            proc = subprocess.Popen(
                ["streamlit", "run", str(dashboard_path), "--server.port", "8501"],
                stdout=log,
                stderr=log,
                start_new_session=True,
                env=env,
            )
        pid_file.write_text(str(proc.pid))
        print(f"Dashboard started in background (PID {proc.pid})")
        print("Open: http://localhost:8501")
        print(f"Logs: {log_file}")
        print("Stop with: python coach.py dashboard --stop")
    else:
        print("Starting dashboard at http://localhost:8501")
        print("Press Ctrl+C to stop")
        subprocess.run(
            ["streamlit", "run", str(dashboard_path), "--server.port", "8501"],
            env=env,
        )


def run_agent_mode() -> None:
    """Run the interactive AI coach agent."""
    try:
        from dsa_coach.agent.loop import main as agent_main

        agent_main()
    except Exception as e:  # pragma: no cover - top-level fail-safe
        print(f"Error starting agent: {e}")
        sys.exit(1)


def main() -> None:
    """Main entrypoint."""
    if len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h"):
        print(__doc__)
        return

    if len(sys.argv) > 1 and sys.argv[1].lower() == "web":
        argv = sys.argv[2:]
        port = 8000
        open_browser = "--no-browser" not in argv
        if "--port" in argv:
            idx = argv.index("--port")
            if idx + 1 < len(argv):
                port = int(argv[idx + 1])
        cmd_web(port=port, open_browser=open_browser)
        return

    if len(sys.argv) > 1 and sys.argv[1].lower() == "dashboard":
        argv = sys.argv[2:]
        cmd_dashboard(daemon="--daemon" in argv or "-d" in argv, stop="--stop" in argv)
        return

    run_agent_mode()


if __name__ == "__main__":
    main()
