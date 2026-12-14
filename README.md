# DSA Coach Studio

A local-first, single-interface **Socratic DSA Mastery Studio** designed for busy working engineers preparing for senior/staff/principal interviews.

## Philosophy

- **Core DSA Mastery (Zero Clutter):** Pattern-first intuition, invariant reasoning, blind cold recall, and spaced repetition — no bloated menus or scattered surfaces.
- **Flexible practice** lets you choose a single question, a warm-up of up to three due questions, a pattern drill or a timed 45-minute interview.

## Learn by tracing

Open **Visual lab** from Coach to explore a sliding window, an LRU cache, breadth-first search or grid paths. Predict the next state, change the input and open the same example in the editor. **Visualize this** asks Coach for a walkthrough of a conversation.

Use **Open in editor** on a Python block to try a separate scratch draft. The transfer never runs code or edits a solution automatically. Review the code before running it. Local Python runs as your user and is intended for trusted code.

**Run** (Cmd/Ctrl + Enter) accepts scripts, functions and common LeetCode methods. With an active problem it can also wrap a function body containing a return statement using the starter signature. In a scratchpad without a problem, a unique matching definition can trigger local tests. Script output and scratch runs never grant practice credit.

**Run & visualize** captures up to 60 steps from a script or the first failing visible test with recorded steps, falling back to the first visible replay. The replay shows selected locals before each line and on exit, with the first 30 elements of a sequence. Hidden tests are excluded from replay. No code is sent to Coach by these local actions.

## Review and interview sessions

Coach saves a review after you or the coach record it. The receipt shows the outcome. Only the session queue offers a next question. Pause keeps your place. Finishing early or skipping today leaves unresolved due dates unchanged. Extra practice remains available in Progress.

Run and pattern drills stay local. Review Code and Debug send the snippet to the configured coach. Practice drafts in a blank workbench recover on reload in the same tab. Closing the tab can lose them. They never replace the reference solution. During a timed interview, asking for a hint marks the attempt assisted. Finish freezes the clock even if the debrief needs a retry.

The local database migrates to schema 10 at startup after a backup of the previous schema. Restart the Python server after building the updated frontend. Historical reviews without blind-mode evidence remain unclassified for blind recall.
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
