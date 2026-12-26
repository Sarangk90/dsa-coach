# DSA Coach Studio — Product Vision, User Journeys & Memory Decay Design

> **Persona:** A busy working software engineer aiming for genuine **L5/L6 Core DSA mastery** — pattern intuition, invariant reasoning, cold recognition, and calm interview execution — in realistic daily pockets around work.
>
> **Core Product Philosophy:**
> 1. **Agent-first, zero chrome.** No rigid time-slot wizards (`15m / 45m / Mock` tabs). You open the app, the Coach greets you with what matters right now, and you simply talk naturally.
> 2. **Honest memory, zero guilt.** Mastery decays realistically when you stop practicing (6 months away ≠ 72% ready), while keeping a humane daily review cap and celebrating fast relearning.
> 3. **Clarity over math jargon.** Cognitive-science decay powers the engine underneath, but the UI speaks plain English (*Fresh*, *Fading*, *Rusty* — never raw `R = 0.85` jargon).

---

## 1. Memory Decay & Automatic Spaced Repetition Model

### Why Current Mastery Is Dishonest
Today, retention is a binary `overdue` flag with a floor — 1 day overdue is scored identically to 180 days overdue, and intervals follow a rigid `[1, 3, 7, 14, 30]` ladder regardless of hints.

### First-Principles DSA Decay Formula (FSRS Power-Law)
DSA has two coupled memories:
- **Execution / Problem Memory ($S_{\text{exec}}$):** Specific edge cases, pointer bounds, transitions — fades faster.
- **Pattern & Recognition Memory ($S_{\text{rec}}$ / $S_{\text{pattern}}$):** Mental model and cold trigger recognition — fades 2–3× slower and gets partially reinforced whenever you solve *any* problem in that pattern.

Retrievability (probability of cold recall today) follows the FSRS power-law forgetting curve:

$$R(t, S) = \left(1 + \frac{19}{81} \cdot \frac{t}{S}\right)^{-0.5}$$

- $t$ = days elapsed since last successful recall or practice.
- $S$ = **Memory Stability** (days until recall probability drops to 90%).
- $R \in (0, 1]$ = **Retrievability** today.

| History | Stability $S$ | Day 1 | Day 7 | Day 30 | Day 180 (6 mos) | Human Label Today |
|---|---:|---:|---:|---:|---:|---|
| Solved once after a shown solution | 1.5 d | 93% | 69% | 42% | **19%** | Rusty / Decayed |
| Solved once alone | 4 d | 97% | 84% | 60% | **29%** | Rusty |
| Passed 2 spaced blind recalls | 14 d | 99% | 94% | 81% | **50%** | Fading |
| Passed 4 spaced blind recalls | 45 d | 100% | 98% | 93% | **72%** | Still warm |

### How Stability Updates After Each Rep
Questions and hints have no effect. Only a shown solution on the same day makes a pass assisted.
- **Independent Pass (explained or coded alone):** $S_{\text{new}} = S \cdot (1.8 + 1.4 \cdot (1 - R))$ *(harder cold recalls earn bigger stability jumps)*
- **Shaky Pass, or a pass after a shown solution:** $S_{\text{new}} = \max(2,\; S \cdot 1.15)$
- **Miss / Blanked:** $S_{\text{new}} = \max(1,\; 0.35 \cdot S)$ *(retains partial savings effect if previously strong)*
- **Savings Effect on Relearning:** Track prior peak stability ($S_{\text{peak}}$). After a 6-month gap, readiness honestly drops, but a single clean refresher rebounds stability much faster than a beginner.
- **Automatic Review Trigger:** Surfaces automatically when $R(t, S)$ crosses target retention $R_{\text{target}} = 0.85$ (tightening to $0.90$ within 14 days of an interview date).

### Human-Readable Decay States (What the User Sees)
- **Fresh** ($R \ge 85\%$): *"Solid for ~2 weeks"*
- **Fading** ($60\% \le R < 85\%$): *"Sweet spot to refresh now — 3 mins locks it in for a month"*
- **Rusty** ($R < 60\%$): *"Studied a while ago — a quick refresher will bring it right back"*

---

## 2. Core User Journeys (First Principles)

### J1. Proactive Agent Opening ("Here Are 3 Things From Yesterday")
- **Trigger:** Opening the app / starting a fresh chat.
- **Flow:** Instant, zero-LLM opening rendered as **Turn 1 from the Coach inside the chat stream** (fed directly into LLM context once the user replies), showing **problem titles only (pattern names hidden)** so the user can steer without spoilers:
  - *Yesterday / recent consolidation:* "Welcome back. Yesterday we worked on Two Sum, Valid Anagram, and Binary Search — ready for a quick recall on those?"
  - *Unfinished work:* "Last session you were halfway through Minimum Window Substring — want to pick up there?"
  - The opening never says how many days the user was away.
  - *Long gap / Rusty patterns ($R < 60\%$):* **Pattern-grouped refresh** (*blocked practice*) so the brain reloads one mental model cleanly across 2–3 problems instead of thrashing randomly across unrelated patterns.
  - *Solid / Maintenance ($R \ge 60\%$):* **Interleaved Blind Recall** across different patterns to train true interview-grade cold recognition.
- **Steering:** User replies in plain English (*"yes, review those 3"*, *"skip Two Sum"*, *"just give me a quick one"*, *"skip reviews, teach me DP"*, *"mock me"*). No time-slot tabs or mode wizards.

### J2. Conversational Multi-Item Review Loop (Blind Recall)
- **Trigger:** User agrees to review or asks for a quick review.
- **Flow:** Agent steps through the capped batch (2–3 items max) one by one in Blind Mode:
  - Verbal recall first (Code Workbench stays closed unless opened or user asks to code).
  - Coach specifically probes **the user's past logged mistakes** on that pattern/problem.
  - **Explanation from the conversation:** Coach records each part (approach, why, edge cases, cost) when the user shows it, then calls `record_review`. A result card shows what was proved. The session, not the Coach, offers the next question.
  - **A miss is the user's decision:** after two nudges that did not help, Coach asks on the screen. It never records a miss itself.
  - **Inline Interactive Q&A Widget:** For quick pattern-spotting, invariant checks, or confidence check-ins during reviews, the Coach can emit a crisp clickable Q&A card directly inside the chat turn (clickable choices + optional free-text reply) so you can answer in 2 seconds without typing paragraphs.
  - **User agency:** Conversational overrides work naturally (*"I know this cold — push it out a month"*, *"I got lucky, ask me again in 2 days"*, *"skip reviews today"*).
  - **Review-vs-Progress balance:** Caps daily warm-up reviews (~5–10 mins / 2–3 items), then explicitly pivots to forward progress on weak/new patterns (flipping to ~90% review + mocks only when <7 days to interview).

### J3. Automatic Spaced Recognition (Cold Pattern Spotting)
- **Trigger:** Either woven automatically into a session via an **inline Q&A card** when a pattern's recognition memory $R_{\text{rec}}$ fades, OR launched via the single instant **3-min Pattern Drill** button (in `Progress → Overview` + subtle pill on fresh Coach home).
- **Flow:** Unlabeled problem snippet + constraints → user names pattern & rejects tempting traps → immediate signal explanation → missed items offer 1-click **"Practice Blind in Coach"**. All outcomes persist into $S_{\text{rec}}$ (`Blind Signal` mastery).

### J4. Learn a Pattern From First Principles
- **Trigger:** User asks *"teach me Binary Search on Answer"* or clicks `Learn` in Progress.
- **Flow:** Concrete 3-element analogy → Ladder Method → Contrastive boundary check (*"Why NOT Greedy?"*) → optional inline `dsviz` / interactive `Trace` drawer → 1-sentence Feynman teach-back → initializes pattern stability and bridges into a first guided problem.

### J5. Deep Guided Coding & Local Verification
- **Trigger:** User asks to code a problem or clicks one in Progress.
- **Flow:** Agent guides DIVE while Python Code Workbench slides open. User codes (auto-saved + external-edit conflict protection) and runs local curated tests:
  - Failing tests → 1-click **Debug with Coach** (tiny 3-element counterexample, auto-logs mistake).
  - Passing tests → **Review Code** / invariant check → **Finish** → a result card from the stored evidence → updates $S_{\text{exec}}$.

### J6. Timed Blind Mock Interview
- **Trigger:** User says *"mock interview me"* (or clicks `Mock interview`).
- **Flow:** Strict blind interviewer mode, Code Workbench opens, and **only here** does a quiet elapsed clock appear in the top bar. Enforces clarify + brute-force → optimal design → code → dry run → **Finish Mock & Debrief** delivers a candid 4-signal `HIRE / LEAN / NO-HIRE` rubric and updates stability.

### J7. Mastery Dashboard ("Where Do I Stand & How Am I Achieving It?")
Structured into **`Overview`** + **`Patterns`** (with **`Matrix`** as a quiet 3rd tab) to answer 4 questions in 5 seconds:
1. **Honest Readiness Today (`Overview`):** **Ever Learned** (permanent milestone) side-by-side with **Fresh Today** (decay-adjusted live readiness), plus the 3-bucket **Memory Health Bar** (`Fresh` / `Fading` / `Rusty`).
2. **Proof It's Sticking (`Overview`):** **Average Memory Stability** (days), **Cold Recall Rate**, weekly reps, and calm interview-date pace indicator.
3. **What Needs Attention Now (`Overview`):** Capped daily review / pattern-grouped rust-rescue batch + `+2d` snooze + **7-Day Decay Forecast** + instant **3-min Pattern Drill**.
4. **Unified Pattern Map (`Patterns`):** Counts on each row (explored, explained, implemented, interview-ready) and one sentence that says what to practise next. The percentage and its 4 parts are inside the open pattern. Also live `Fresh / Fading / Rusty` state, problem list, and saved **Key Takeaways & Pitfalls**.

### J8. Continuity & Setup Reliability
- Missing/invalid API key surfaces a calm inline setup card immediately on boot.
- Active `?session=` persists in the URL across browser refreshes.
- 1-click `+ New` returns cleanly to a fresh Coach screen; 0-message ghost sessions stay hidden from History; clean human titles replace synthetic kickoff prompts.
- Selected `Curriculum track` (`Fast Track` / `NeetCode 150` / `All`) persists in `localStorage`.

---

## 3. Product Blindspots Identified (Captured So Nothing Is Lost)

| # | Blindspot | Why It Matters | Target Phase |
|---|---|---|---|
| 1 | **Messy "Yesterday" States** (unfinished problems, multi-day gaps, weekend marathons of 6 problems) | Real life isn't always 3 neat finished problems from yesterday; opening must distinguish unfinished vs. recent vs. long-gap and cap fragile picks to 2–3. | **V1 (Now)** |
| 2 | **Mid-Session Interruptions** (Slack / meeting pulls you away mid-review) | Each item must persist immediately on completion so partial sessions still count and resume cleanly at Item #2. | **V1 (Now)** |
| 3 | **Raw Decay Numbers Without Human Meaning** | Showing `R = 82%, S = 11.4d` forces mental math; translate into Fresh / Fading / Rusty + action → readiness delta. | **V1 (Now)** |
| 4 | **The Review Treadmill** (old reviews crowding out DP / Graphs) | Cap daily warm-up reviews to 2–3 items (~5–10m), then explicitly pivot to forward progress (unless <7d to interview). | **V1 (Now)** |
| 5 | **User Agency Over the Scheduler** | Must support *"I know this cold — push it out a month"*, *"I got lucky, ask me in 2 days"*, or *"skip reviews today"*. | **V1 (Now)** |
| 6 | **Testing *Your* Specific Past Mistakes in Reviews** | Generic reviews miss your personal bugs; Coach should target your logged mistakes (e.g. `while left < right` on `[5]`). | **V1 (Now)** |
| 7 | **Verbal Recall ≠ Bug-Free Code Under Pressure** | Implementation-heavy problems (LRU Cache, Merge K Lists) should eventually require a periodic "code-it-cold" gate. *Done in Phase 1: Verified and Interview-ready need the explanation and the code.* | **V2 (Later)** |
| 8 | **Problem Memorization vs. Unseen Pattern Transfer** | Once classic problems are solid, graduate reviews to unseen sibling problems / constraint twists in Blind Mode. | **V2 (Later)** |
| 9 | **The Night-Before-Interview 1-Page Cheat Sheet** | Dedicated calm read-only view aggregating all personal takeaways + top recurring bugs across every pattern. | **V2 (Later)** |
| 10 | **Off-App Practice & Real Interview Debriefs** | Structured flow to log external LeetCode solves or real phone-screen misses into mastery & review queues. | **V2 (Later)** |
| 11 | **Day-0 "Skip What You Already Know" Calibration** | 2-min placement check so experienced engineers skip basics they already master. | **V2 (Later)** |
| 12 | **Communication & Dry-Run Bug-Catching Trends** | Track clarification quality, tradeoff articulation, and pre-run bug catching across mocks over time. | **V2 (Later)** |

---

## 4. V1 (Now) vs. V2 (Later) Scope & Codebase Alignment

### Build Now (V1 — Daily Habit & Honest Decay Engine)
1. **FSRS Power-Law Decay Engine + Safe Migration:** New pure domain module + backfill of real `coach.db` history (with automatic timestamped DB backup before migration).
2. **Agent-First Coach Home & Proactive Opening:** Remove rigid `15m / 45m / Mock` tabs & synthetic Turn-1 prompts; render instant proactive greeting (yesterday / unfinished / fading / long-gap) fed into Turn-1 LLM context; intent-based `skill_router` detection.
3. **Interruption-Safe Conversational Reviews + Closure Banner:** Fire `RepClosureBanner` on AI tool calls too; target past mistakes during blind reviews; honor conversational rescheduling/overrides; cap daily warm-up reviews before pivoting to new learning.
4. **Unified Pattern Recognition Drill + Persisted `Blind Signal`:** One single instant drill reachable from Coach & Progress, writing directly to recognition stability $S_{\text{rec}}$.
5. **Honest Mastery Dashboard & Continuity Polish:** Live Readiness vs. Ever Solved, Fresh/Fading/Rusty Memory Health Bar, Average Stability, 7-Day Decay Forecast, 1 unified 4-dimension strip in `PatternsTab`, Mock-only clock + `Finish Mock & Debrief`, URL `?session=` persistence, `+ New` button, and API setup card.

### Park for Later (V2 — Mastery Depth & Interview Polish)
- Unseen sibling **Pattern Transfer** graduation
- **Verbal vs. Cold-Code** dual-track verification for implementation-heavy problems
- Dedicated **Night-Before-Interview 1-Page Cheat Sheet** screen
- Structured **Off-App Practice & Real Interview Debrief** flow
- **Day-0 Placement Calibration** & **Mock Communication Trends**
