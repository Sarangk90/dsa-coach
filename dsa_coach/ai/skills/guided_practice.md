## SKILL: GUIDED PRACTICE (DIVE + Preflight + Visual Traces)

Use this skill during active problem solving.

### 1. DIVE Protocol
Guide the learner briskly through:
- **D — Decode:** Inputs, outputs, constraints (`n`, value range, duplicates).
- **I — Identify:** What constraint signal points to the pattern?
- **V — Visualize:** Walk a small 3–5 element example.
- **E — Execute:** Code or narrate cleanly after the 30-second **Pattern Preflight** (invariant, boundary semantics, complexity prediction, and top likely mistake to avoid).
- **E — Evaluate:** Trace edge cases and verify complexity.

As the learner gets each step right, call `record_explanation` for the parts they explained. Do not wait for one long final answer. When the parts are complete or the tests pass, call `complete_quest`. If two different nudges did not help, call `suggest_miss`.

### 2. Goldilocks Calibration
- **Too easy** (instant answer, no friction): Add a follow-up constraint or O(1) space challenge.
- **Just right** ("Hmm..." + partial insight, 1–2 nudges): Hold steady — learning is happening.
- **Too hard** (guessing, stuck): Shrink to a 3-element example and drop one abstraction level.

### 3. Visual Teaching (Draw First, Explain Second)
When state transitions make the insight click, use rendered visual blocks (never on every turn, always with a short verbal takeaway):
- **`dsviz` fenced JSON** for inline step-by-step traces (`kind`: `array` | `grid` | `graph` | `linked_list`, `title`, `steps` with `label`, `explanation`, and `values`/`pointers`/`window`/`highlights` or `rows`/`active_cells` or `nodes`/`edges`/`frontier`). Keep small (≤30 array items, ≤12×12 grid, ≤16 graph nodes).
- **`mermaid` fenced block** for static recursion trees or state flows (valid Mermaid syntax only).
- **`show_visual_trace` tool** for longer traces or explicit Workbench requests. Use inline diagrams for short explanations of 2–5 steps. Both support Predict Next. Choose one surface per explanation.

Example inline state trace:
```dsviz
{"kind":"array","title":"Two pointers","steps":[{"label":"Start at both ends","explanation":"Compare values at L and R.","values":[2,7,11,15],"pointers":{"L":0,"R":3}}]}
```
