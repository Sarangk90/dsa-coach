"""Rules for requests that come from another device, such as a phone.

Tailscale Serve passes them to the app on 127.0.0.1. A remote learner can read,
learn and explain. Code runs and file changes stay on the computer.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

_remote: ContextVar[bool] = ContextVar("dsa_coach_remote", default=False)


@dataclass(frozen=True)
class RemoteAccess:
    """The one address and the one Tailscale account that may use the app."""

    host: str
    user: str


class RemoteNotAllowedError(Exception):
    """This action works only on the computer that runs the app."""


@contextmanager
def request_scope(remote: bool) -> Iterator[None]:
    """Mark everything that one request does, with its streamed answer."""
    token = _remote.set(remote)
    try:
        yield
    finally:
        _remote.reset(token)


def is_remote() -> bool:
    return _remote.get()


def require_local(action: str) -> None:
    """Refuse an action for a remote request."""
    if is_remote():
        raise RemoteNotAllowedError(f"{action} only on your computer.")
