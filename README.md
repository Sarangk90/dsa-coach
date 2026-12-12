# DSA Coach Studio

A local-first, single-interface **Socratic DSA Mastery Studio** designed for busy working engineers preparing for senior/staff/principal interviews.

## Philosophy

- **Core DSA Mastery (Zero Clutter):** Pattern-first intuition, invariant reasoning, blind cold recall, and spaced repetition — no bloated menus or scattered surfaces.
- **Built for Real Schedules:** Jump into a **15-minute Sprint**, **45-minute Deep Rep**, or **45-minute Mock Interview** in one click with zero decision fatigue.
- **One Clean Interface:** FastAPI + React studio with SSE streaming, collapsible Python 3 CodeMirror 6 workbench, curated test runner, inline visual traces (`dsviz` / `mermaid` / interactive Trace drawer), and honest mastery tracking.

## Quick Start

```bash
# Create virtual environment and install Python dependencies
uv venv && source .venv/bin/activate && uv sync

# Build the React studio once
cd frontend && npm install && npm run build && cd ..

# Configure your LLM API key
cp env.example .env
# Edit .env with ANTHROPIC_API_KEY (and ANTHROPIC_WORKSPACE_ID if unscoped) or OPENAI_API_KEY

# Launch the studio at http://127.0.0.1:8000
python coach.py
```

Options:
- `python coach.py --port 8000` — run on a custom localhost port
- `python coach.py --no-browser` — start without auto-opening a browser tab

## Development & Verification

```bash
make check           # ruff lint + format + mypy + pytest
make frontend-build  # tsc --noEmit + vite build
make test-e2e        # Playwright functional E2E suite (mocked LLM, isolated temp DB)
```

## Environment Variables

- `LLM_PROVIDER`: `"anthropic"` (default) or `"openai"`
- `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`: API keys
- `ANTHROPIC_WORKSPACE_ID`: Required for unscoped Anthropic API keys
- `OPENAI_MODEL`: OpenAI model (default: `gpt-6-sol`; also supports `gpt-6.2-sol` with `OPENAI_REASONING_EFFORT=low`)
- `OPENAI_API_MODE`: `"auto"` (default: `/v1/responses` on `api.openai.com`, `/v1/chat/completions` for compatible proxies)
- `OPENAI_REASONING_EFFORT`: `"none"` (default for `gpt-6-sol` / `gpt-5.6-terra`), `"low"` / `"medium"` / `"high"` (for `gpt-6.2-sol` / `gpt-6.1-sol`), or `"off"`
- `THINKING_BUDGET`: Extended thinking toggle & token buffer (default: `10000`, `0` to disable)
- `THINKING_EFFORT`: Adaptive thinking depth (`low` / `medium` / `high` / `xhigh` / `max`)
- `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`: Optional LLM call tracing

## License

MIT
