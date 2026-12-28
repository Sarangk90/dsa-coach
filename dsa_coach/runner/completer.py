"""Single-thread jedi autocomplete helper for Python 3 stdlib & local symbols."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

from dsa_coach.remote import require_local

# Jedi is not thread safe. Its calls share one helper process, and two calls at
# once mix their data: a call then waits forever or freezes the whole server.
_COMPLETER_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jedi-complete")

_TYPE_MAP = {
    "function": "function",
    "method": "method",
    "class": "class",
    "module": "namespace",
    "instance": "variable",
    "param": "variable",
    "statement": "variable",
    "keyword": "keyword",
    "property": "property",
}


def _complete_sync(
    code: str, line: int, column: int, max_items: int
) -> list[dict[str, str]]:
    import jedi

    script = jedi.Script(code=code)
    completions = script.complete(line=line, column=column)
    results: list[dict[str, str]] = []
    seen: set[str] = set()
    for comp in completions:
        name = comp.name
        if not name or name.startswith("__") or name in seen:
            continue
        seen.add(name)
        results.append(
            {
                "label": name,
                "type": _TYPE_MAP.get(comp.type, "text"),
                "detail": comp.description or comp.type,
            }
        )
        if len(results) >= max_items:
            break
    return results


async def get_python_completions(
    code: str,
    line: int,
    column: int,
    *,
    timeout_seconds: float = 1.5,
    max_items: int = 30,
) -> list[dict[str, str]]:
    """Compute Python 3 completions on the single jedi thread with a strict timeout."""
    require_local("Code completion works")
    if not code or line < 1 or column < 0:
        return []
    loop = asyncio.get_running_loop()
    try:
        return await asyncio.wait_for(
            loop.run_in_executor(
                _COMPLETER_POOL, _complete_sync, code, line, column, max_items
            ),
            timeout=timeout_seconds,
        )
    except Exception:
        return []
