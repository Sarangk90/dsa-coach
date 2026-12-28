# CLAUDE.md

This file provides guidance when working with code in this repository.

## Project Overview

DSA Coach Studio is a local-first, single-interface **Socratic DSA Mastery Studio** (FastAPI + React/Vite/CodeMirror 6) built for busy working engineers preparing for senior/staff/principal interviews. Core DSA only (no System Design), modular coaching skills (`dsa_coach/ai/skills/`), evidence-based mastery (Explained and Coded proofs) with decay-aware memory, Blind Mode, spaced repetition, and a 15-minute sprint workflow.

## Development Commands

```bash
# Setup
uv venv && source .venv/bin/activate && uv sync

# Run the unified studio (http://127.0.0.1:8000)
python coach.py                      # Launch studio & open browser
python coach.py --port 8000 --no-browser
python coach.py --phone              # Also share it with the owner's phone (Tailscale Serve)

# Frontend build & Playwright functional E2E tests
cd frontend && npm run build         # Type-check & build React studio to frontend/dist/
cd frontend && npm run test:e2e      # Repeatable Playwright E2E suite (mocked LLM, one app + temp DB per spec file)

# Testing & Static Analysis
pytest                               # Full unit & API suite (skips @pytest.mark.integration)
ruff check . --fix                   # Lint + auto-fix
ruff format .                        # Format (88 char lines, double quotes)
mypy dsa_coach/                      # Type check
make check                           # lint + format + typecheck + test
```

## Core Development Principles

- **Single interface, zero clutter**: Everything lives in the Unified Browser Studio (`python coach.py` → FastAPI + React).
- **Data safety**: `coach.db` is live user progress — never manually edit or overwrite. `solutions/` and `notes/` are user files. Tests must use `tmp_path` fixtures and mock LLM calls.
- **Honest credit**: Callers report an outcome; `services/attempts.py` decides the credit from stored evidence. Questions and hints are never recorded as help. A state never goes down, and memory is separate. Problem states: `to_do`, `learning`, `explained`, `coded`, `verified`, `interview_ready`. `coach.py` turns `EXPLAINED_RELEASED` on only if the active model is in `CHECKED_COACHES` (`domain/credit.py`); `gpt-6-sol` passed `scripts/eval_explanations.py`. A new coach model, or a change to the explanation rules in `core.md` or `tools/evidence.py`, needs a new check (paid, ask first). Result cards are built from evidence on each read and are never stored.
- **TDD enforced**: Write failing reproducer/acceptance tests first, then implement minimal root-cause changes.
- **Storage**: Async `Database` (`dsa_coach/storage/db.py`, SQLite WAL v11) is the sole DB interface; every standalone write must acquire `self._write_guard()` and multi-table mutations must use `async with db.transaction():`.

## Architecture

- **`coach.py` / `dsa_coach/main.py`**: Thin entrypoint launching `uvicorn` on `127.0.0.1`.
- **`dsa_coach/api/`**: Hardened localhost FastAPI server (`LocalSecurityMiddleware` Host/Origin/CSRF, fetch-SSE streaming chat, ETag + atomic solution routes, progress mutations, dashboard/drill routes).
- **`dsa_coach/phone.py` / `dsa_coach/remote.py`**: `--phone` starts Tailscale Serve and stops it with the app. The middleware lets in one host for one Tailscale login. Call `require_local()` in any new function that runs code or changes a user's file.
- **`dsa_coach/agent/`**: `SDKCoachAgent` (`sdk_agent.py`), `SessionManager` (`session.py`), `WorkflowManager` (`workflows.py`). Enforces mode-aligned tool gating and Blind Mode isolation.
- **`dsa_coach/ai/`**:
  - `skills/core.md` + 7 composable situational skills (`learn_pattern`, `guided_practice`, `blind_review`, `sprint_15m`, `mock_interview`, `code_review`, `stuck_recovery`).
  - `skill_router.py`: Deterministic skill selection routed by session mode, Blind Mode, `time_budget_mins`, and friction signals.
  - `student_context.py`: Per-turn dynamic context (scaffolding tier, interview mode, time budget, no-guilt return calibration).
  - `client.py` / `formatting.py` / `tracing.py`: Async Anthropic/OpenAI streaming clients with prompt-cache breakpoints, adaptive thinking, `ANTHROPIC_WORKSPACE_ID` header support, and optional Langfuse tracing.
- **`dsa_coach/domain/`**: Pure zero-I/O domain logic (`credit.py` evidence rules and problem states, `result_card.py` the text after a session, `recommender.py` the one order for the next problem, `practice_focus.py` what to practise next, `mastery.py` pattern score, `memory_decay.py`, `readiness.py`, `review_scheduling.py`).
- **`dsa_coach/services/`**: `attempts.py` (open an attempt, record runs, explanations and shown solutions, finish), `progress_recorder.py` (the only writer of memory, dates and events), `mastery_service.py` (one source of problem states for every reader), `dashboard_service.py` (async dashboard/schedule/matrix/roadmaps), `drill_service.py` (curriculum-backed leak-proof Pattern Drill), `takeaway_service.py` (idempotent session distillation).
- **`dsa_coach/runner/`**: Hardened Python 3 subprocess runner (`executor.py`), Jedi autocomplete (`completer.py`), and curated `problem_specs/`.
- **`dsa_coach/tools/`**: 19 async agent tools (`registry.py`, `evidence.py`, `session_quest.py`, `pattern_learning.py`, `progress_review.py`, `curriculum_overview.py`, `visual_trace.py`).
- **`frontend/`**: React 19 + TypeScript + Tailwind v4 + CodeMirror 6 + TanStack Query + Mermaid/dsviz visualizations.
