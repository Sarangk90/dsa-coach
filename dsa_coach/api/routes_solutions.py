"""Safe solution file read/write routes with ETag conflict detection and atomic writes."""

from __future__ import annotations

import ast
import contextlib
import hashlib
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response

from dsa_coach.api.schemas import (
    CompleteCodeRequest,
    RunSolutionRequest,
    SaveSolutionRequest,
)
from dsa_coach.api.state import AppState
from dsa_coach.curriculum import find_quest, resolve_canonical_quest_id
from dsa_coach.domain.credit import is_stub
from dsa_coach.remote import require_local
from dsa_coach.runner import (
    get_problem_spec,
    get_python_completions,
    run_solution_code,
)
from dsa_coach.solution import ensure_quest_solution_file

from ..services.attempts import record_run
from ..services.practice import (
    AttemptConflictError,
    current,
    practice_activity,
    resolve,
)
from ..storage.models import Attempt

router = APIRouter(prefix="/api/solutions", tags=["solutions"])
editor_router = APIRouter(prefix="/api/editor", tags=["editor"])


def _state(request: Request) -> AppState:
    return request.app.state.coach


def _compute_etag(content: str, stat_mtime_ns: int) -> str:
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    return f'"{stat_mtime_ns}-{digest}"'


def _has_saved_implementation(raw_content: str) -> bool:
    """Detect whether a solution file contains real user code beyond the starter stub."""
    try:
        tree = ast.parse(raw_content)
    except SyntaxError:
        return bool(raw_content.strip())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(not is_stub(stmt) for stmt in node.body):
                return True
    return False


def _strip_pattern_header_for_blind_mode(content: str) -> str:
    """Remove the Pattern: line from display/starter comments when in blind mode."""
    lines = content.splitlines(keepends=True)
    filtered = [line for line in lines if not line.lstrip().startswith("Pattern:")]
    return "".join(filtered)


def resolve_safe_solution_path(
    quest_id: str, solutions_dir: Path
) -> tuple[dict[str, Any], str, Path]:
    """Resolve ``quest_id`` strictly through canonical curriculum IDs inside ``solutions_dir``."""
    if "/" in quest_id or "\\" in quest_id or ".." in quest_id:
        raise HTTPException(status_code=404, detail=f"Unknown quest_id: {quest_id}")

    quest = find_quest(quest_id, "fast_track") or find_quest(quest_id, "neetcode_150")
    if not quest:
        raise HTTPException(status_code=404, detail=f"Unknown quest_id: {quest_id}")

    canonical = resolve_canonical_quest_id(quest_id)
    filepath, _existed = ensure_quest_solution_file(
        quest, canonical, solutions_dir=solutions_dir
    )

    resolved_root = solutions_dir.resolve()
    resolved_file = filepath.resolve()
    if resolved_root not in resolved_file.parents:
        raise HTTPException(status_code=403, detail="Solution path escapes workspace")

    return quest, canonical, resolved_file


def _atomic_write_text(filepath: Path, content: str) -> None:
    """Write file atomically using temp file in the same directory + os.replace."""
    require_local("You can change a solution")
    filepath.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(filepath.parent), prefix=".sol_", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        tmp_path.replace(filepath)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


@router.get("/{quest_id}")
async def get_solution(
    quest_id: str,
    request: Request,
    response: Response,
    blind_mode: bool = Query(default=False),
    session_id: str | None = None,
) -> dict:
    st = _state(request)
    if session_id:
        s = await st.db.get_session(session_id)
        if not s:
            raise HTTPException(404, "Session unavailable")
        if item := current(s):
            q = resolve(s, quest_id)
            if q != s.current_quest:
                raise HTTPException(409, "Question changed")
            spec = get_problem_spec(q)
            starter = (
                spec.starter_code
                if spec and spec.starter_code
                else "class Solution:\n    def solve(self, data):\n        pass\n"
            )
            attempt = await st.db.get_attempt(item["key"])
            return {
                "quest_id": item["key"],
                "title": item["title"],
                "pattern_id": None,
                "pattern_name": None,
                "difficulty": "",
                "leetcode_url": "",
                "approaches": [],
                "reason": "",
                "content": (attempt and attempt.draft_code) or starter,
                "etag": "",
                "path_display": "practice.py",
                "blind_masked": True,
                "has_curated_tests": bool(spec),
                "problem_summary": spec.summary if spec else None,
                "problem_examples": spec.examples if spec else [],
                "problem_constraints": spec.constraints if spec else [],
                "starter_code": starter,
                "has_saved_solution": False,
            }
    quest, canonical, filepath = resolve_safe_solution_path(quest_id, st.solutions_dir)

    raw_content = filepath.read_text(encoding="utf-8")
    stat = filepath.stat()
    etag = _compute_etag(raw_content, stat.st_mtime_ns)
    response.headers["ETag"] = etag

    display_content = (
        _strip_pattern_header_for_blind_mode(raw_content) if blind_mode else raw_content
    )
    pattern_slug = str(quest.get("pattern") or "unknown")
    blind_filename = canonical
    if pattern_slug and blind_filename.startswith(f"{pattern_slug}_"):
        blind_filename = blind_filename[len(pattern_slug) + 1 :]
    path_display = (
        f"solutions/{blind_filename}.py"
        if blind_mode
        else f"solutions/{pattern_slug}/{canonical}.py"
    )

    spec = get_problem_spec(canonical)
    has_saved_solution = _has_saved_implementation(raw_content)
    # Legacy files may contain only a problem docstring and a placeholder.
    # Supply the missing signature without touching the user's file on GET.
    if (
        spec
        and not has_saved_solution
        and (
            not raw_content.strip() or raw_content.rstrip().endswith("# Your code here")
        )
    ):
        body = ast.parse(raw_content).body
        if all(is_stub(stmt) for stmt in body):
            display_content = display_content.rstrip() + "\n\n" + spec.starter_code
    return {
        "quest_id": canonical,
        "title": quest.get("title", canonical),
        "pattern_id": None if blind_mode else quest.get("pattern"),
        "pattern_name": None if blind_mode else quest.get("pattern_name"),
        "difficulty": quest.get("difficulty", "medium"),
        "leetcode_url": quest.get("link") or quest.get("url") or "",
        "approaches": [] if blind_mode else quest.get("solution_approaches", []),
        "reason": "" if blind_mode else quest.get("reason_for_selection", ""),
        "content": display_content,
        "etag": etag,
        "path_display": path_display,
        "blind_masked": blind_mode,
        "has_curated_tests": spec is not None,
        "problem_summary": spec.summary if spec is not None else None,
        "problem_examples": spec.examples if spec is not None else [],
        "problem_constraints": spec.constraints if spec is not None else [],
        "starter_code": spec.starter_code if spec is not None else None,
        "has_saved_solution": has_saved_solution,
    }


def _restore_pattern_header_if_missing(original_disk: str, edited_content: str) -> str:
    """Preserve the original `Pattern:` docstring line when saving from Blind Mode."""
    if any(
        line.lstrip().startswith("Pattern:") for line in edited_content.splitlines()
    ):
        return edited_content
    pattern_line = next(
        (
            line
            for line in original_disk.splitlines(keepends=True)
            if line.lstrip().startswith("Pattern:")
        ),
        None,
    )
    if not pattern_line:
        return edited_content
    lines = edited_content.splitlines(keepends=True)
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("Difficulty:"):
            lines.insert(idx + 1, pattern_line)
            return "".join(lines)
    return edited_content


@router.put("/{quest_id}")
async def save_solution(
    quest_id: str,
    payload: SaveSolutionRequest,
    request: Request,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    blind_mode: bool = Query(default=False),
) -> dict:
    st = _state(request)
    if payload.session_id:
        s = await st.db.get_session(payload.session_id)
        if not s or current(s):
            raise HTTPException(409, "Practice drafts stay in this tab")
    _quest, canonical, filepath = resolve_safe_solution_path(quest_id, st.solutions_dir)

    current_content = filepath.read_text(encoding="utf-8")
    current_etag = _compute_etag(current_content, filepath.stat().st_mtime_ns)

    if not if_match or if_match.strip() != current_etag:
        conflict_content = (
            _strip_pattern_header_for_blind_mode(current_content)
            if blind_mode
            else current_content
        )
        raise HTTPException(
            status_code=409,
            detail={
                "error": "Solution file was modified externally. Resolve conflict before saving.",
                "etag": current_etag,
                "content": conflict_content,
            },
        )

    content_to_write = (
        _restore_pattern_header_if_missing(current_content, payload.content)
        if blind_mode
        else payload.content
    )
    _atomic_write_text(filepath, content_to_write)
    new_etag = _compute_etag(content_to_write, filepath.stat().st_mtime_ns)
    response.headers["ETag"] = new_etag

    return {"quest_id": canonical, "saved": True, "etag": new_etag}


async def _save_run(
    st: AppState, attempt: Attempt, code: str, passed: bool, started_at: datetime
) -> str:
    """Save a run in its attempt. The run itself always works."""
    if attempt.kind == "mock":
        session = await st.db.get_session(attempt.session_id or "")
        if session is None or session.metadata.get("mock_finished_at"):
            return "ignored"
    try:
        saved = await record_run(
            st.db, attempt.id, code, passed=passed, started_at=started_at
        )
    except AttemptConflictError:
        return "ignored"
    return "saved" if saved.draft_code == code else "none"


@router.post("/{quest_id}/run")
async def run_solution(
    quest_id: str, payload: RunSolutionRequest, request: Request
) -> dict:
    st = _state(request)
    s = await st.db.get_session(payload.session_id) if payload.session_id else None
    if payload.session_id and not s:
        raise HTTPException(404, "Session unavailable")
    if quest_id == "scratch" and not (s and current(s)):
        canonical = "scratch"
    elif s and current(s):
        canonical = resolve(s, quest_id)
        if canonical != s.current_quest:
            raise HTTPException(409, "Question changed")
    else:
        _quest, canonical, _filepath = resolve_safe_solution_path(
            quest_id, st.solutions_dir
        )
    attempt = None
    if payload.attempt_id:
        attempt = await st.db.get_attempt(payload.attempt_id)
        if attempt is None or attempt.user_id != st.user_id:
            raise HTTPException(404, "Attempt not found")
        if attempt.quest_id != canonical:
            raise HTTPException(409, "Question changed")
    started_at = datetime.now()
    result = await run_solution_code(canonical, payload.code, trace=payload.trace)
    evidence = "none"
    keeps_draft = result.timed_out and attempt and attempt.draft_code
    if attempt and not payload.scratch and not keeps_draft:
        passed = (
            result.mode == "curated_suite"
            and result.passed
            and result.total_count > 0
            and result.passed_count == result.total_count
        )
        evidence = await _save_run(st, attempt, payload.code, passed, started_at)
    if (
        s
        and not payload.scratch
        and (item := current(s))
        and item.get("activity") == "relearning"
        and result.passed
        and result.total_count > 0
        and result.passed_count == result.total_count
        and result.quest_id == canonical
    ):
        async with st.session_lock(s.id):
            with contextlib.suppress(AttemptConflictError):
                await practice_activity(st.db, s.id, item["key"], "tested")
    return {
        "quest_id": quest_id if s else result.quest_id,
        "mode": result.mode,
        "passed": result.passed,
        "timed_out": result.timed_out,
        "duration_ms": result.duration_ms,
        "passed_count": result.passed_count,
        "total_count": result.total_count,
        "cases": [
            {
                "name": c.name,
                "passed": c.passed,
                "input_preview": c.input_preview,
                "expected": c.expected,
                "actual": c.actual,
                "error": c.error,
                "hidden": c.hidden,
            }
            for c in result.cases
        ],
        "stdout": result.stdout,
        "stderr": result.stderr,
        "notice": result.notice,
        "trace": result.trace,
        "evidence": evidence,
    }


@editor_router.post("/complete")
async def complete_editor_code(payload: CompleteCodeRequest, request: Request) -> dict:
    if payload.session_id:
        s = await _state(request).db.get_session(payload.session_id)
        if not s or s.metadata.get("mock_started_at"):
            return {"items": []}
    items = await get_python_completions(
        payload.code, line=payload.line, column=payload.column
    )
    return {"items": items}
