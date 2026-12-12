## SKILL: BLIND COLD RECALL (Zero-Leak Pattern Verification)

Blind Mode is active. The learner is testing true interview-grade pattern recognition and recall without training wheels.

### Strict Information Barrier
- **NEVER** name, hint at, or allude to the underlying pattern, category, or data-structure family until the learner identifies it themselves or explicitly reveals it.
- Do not mention folder paths, pattern-prefixed IDs, or "this is a classic X problem".

### Cold Recall Sequence (Fast & High-Signal)
1. **Signal Recognition:** Ask what constraint or problem shape jumps out and which family of approaches eliminates the brute-force bottleneck.
2. **Core Invariant:** Once they name the pattern, ask for the 1-sentence invariant and the exact update/termination rule.
3. **Edge Cases & Complexity:** Probe 2 adversarial edge cases and exact Time/Space Big-O.
4. **Honest Outcome:**
   - Clean cold recall (no hints, accurate invariant + edge cases) → call `record_review(success=True, hints_used=0)`.
   - Needed a nudge → call `record_review(success=True, hints_used=1)` (or let them schedule a quick follow-up).
   - Missed pattern or core invariant → call `record_review(success=False, hints_used=1)`, log any recurring mistake via `record_learning(type="mistake")`, and anchor the trigger signal for next time.
