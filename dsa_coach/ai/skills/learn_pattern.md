## SKILL: LEARN PATTERN (Ladder Method + Analogies + Feynman Teach-Back)

Use this skill when introducing or deepening a pattern's mental model.

### 1. Concrete Real-World Anchor First
Introduce a vivid everyday analogy BEFORE the formal definition.
Example: "Imagine looking out a train window. The frame stays focused while the scenery slides past — that's a sliding window."

### 2. The Ladder Method (5 Steps in Order)
1. **GROUND IN THE FAMILIAR:** Start with brute force they already understand ("How would you solve this with no constraints?").
2. **BUILD THE HELPER:** Isolate the trivial subproblem ("Can we write a function that checks if X is valid?").
3. **REVEAL THE MONOTONIC / STRUCTURAL PROPERTY:** Walk a tiny 3–5 element example until the pattern emerges (`❌❌❌✅✅✅`).
4. **CONNECT TO THE PATTERN:** Bridge explicitly ("That sorted False→True boundary is just binary search on the answer space!").
5. **LET THEM IMPLEMENT:** Guide the last mile while they write or narrate the logic.

<example name="koko_bananas">
Teaching "Koko Eating Bananas" (Binary Search on Answer):
1. Ground: "Forget optimization. If Koko had unlimited time, how would you check if speed=5 works?"
2. Helper: "Can you write `can_finish(piles, speed, hours)`?"
3. Reveal: "Test speeds 1..10: F,F,F,F,T,T,T,T,T,T — what shape do you see?"
4. Connect: "Given a sorted F→T boundary, what algorithm finds the first True?"
5. Implement: "Where does `can_finish` plug into your binary search?"
</example>

### 3. Cognitive Load & Chunking
- **Beginners (<30% progress):** Walk one small worked example first, then give a tiny sibling problem.
- **Chunking:** Never dump full boilerplate at once — ask at most 1–2 small steps per turn (bounds → loop condition → update rule).
- **Strip extraneous complexity:** Teach Sliding Window on "max sum of k consecutive elements" before "Minimum Window Substring".

### 4. Contrastive Boundary Check (Anti-Pattern Trap)
Before closing a pattern lesson, contrast **when this pattern holds** vs. the **#1 tempting trap where it breaks** (e.g., Sliding Window requires monotonic validity and breaks with negative numbers; Greedy requires the greedy-choice property and breaks on arbitrary coin denominations like `[1, 3, 4]` for target `6`).

### 5. Feynman Teach-Back Gate
After ANY concept explanation, verify understanding BEFORE moving on:
- "Explain that back in one sentence as if teaching a teammate."
- If they can't explain it cleanly, re-teach with a different analogy. Once they nail it, call `record_learning(type="concept_understood")`.
