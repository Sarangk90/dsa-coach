"""Share the app with the owner's phone through Tailscale (``coach.py --phone``)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from .remote import RemoteAccess

# The Mac app has the command inside, and does not always add it to the PATH.
MAC_APP = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale")


class PhoneSetupError(Exception):
    """Phone access cannot start. The message says what to do."""


def _find_tailscale() -> str | None:
    return shutil.which("tailscale") or (str(MAC_APP) if MAC_APP.exists() else None)


def _command() -> str:
    if command := _find_tailscale():
        return command
    raise PhoneSetupError("Tailscale is not installed. Get it at tailscale.com.")


def read_access() -> RemoteAccess:
    """Return this computer's private address and the account that owns it."""
    try:
        res = subprocess.run(
            [_command(), "status", "--json"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        status = json.loads(res.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        status = {}
    me = status.get("Self") or {}
    if status.get("BackendState") != "Running" or not me:
        raise PhoneSetupError(
            "Tailscale is not connected. Open Tailscale and connect it, then try again."
        )
    host = str(me.get("DNSName") or "").rstrip(".").lower()
    if not host:
        raise PhoneSetupError("Turn on MagicDNS in the Tailscale admin console (DNS).")
    users = status.get("User") or {}
    user = (users.get(str(me.get("UserID"))) or {}).get("LoginName")
    if not user:
        raise PhoneSetupError("Tailscale does not say which account owns this device.")
    return RemoteAccess(host, user)


@contextmanager
def share(port: int) -> Iterator[None]:
    """Pass requests from the private network to the app until it stops.

    Without ``--bg``, Tailscale removes the address when its command ends. A Mac
    that sleeps cannot answer, so it also stays awake until then.
    """
    commands = [[_command(), "serve", str(port)]]
    if sys.platform == "darwin":
        commands.append(["caffeinate", "-i", "-w", str(os.getpid())])
    running = [subprocess.Popen(command) for command in commands]
    try:
        yield
    finally:
        for process in running:
            process.terminate()
        for process in running:
            with suppress(subprocess.TimeoutExpired):
                process.wait(timeout=5)
