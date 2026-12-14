# Interview practice pilot · Can I solve it without the coach?

Companion to the [coaching agent plan](2026-12-14-coaching-agent-plan.md) · 14 December 2026

**First session.** Take one unlabeled problem at your target difficulty in a fresh session with a blank editor. Pick one you believe you have never attempted. Set a 45-minute limit for the entire conversation, implementation and tests. Say what you are thinking. Ask for constraints freely. Before pressing Run, predict the result of an ordinary case and one case likely to break your approach. Record the first moment you needed help.

Choose the timed questions before selecting the repair lesson, ideally through a blind draw or another person. Reserve them from practice. Hide pattern labels and solution files. Mark a recognized variant as familiar even if the app calls it fresh.

Use a private copy of this scorecard outside version control. Use an isolated practice database for product experiments. The current mock selector can repeat a problem or choose one you studied outside the app. Mark prior exposure yourself. If a solution, pattern or helpful hint appears unexpectedly, keep the attempt as practice and replace it for the independent check.

## One cycle

| When | Practice | Decision |
| --- | --- | --- |
| First available 45 minutes | Baseline interview. No prior review of the topic that day. | Find the first step where you could no longer proceed independently. |
| Next 15–25 minutes | Repair only that step. Ask the coach for one worked decision. Predict the next change, then explain why. | Make one personal rule you can use without the diagram. |
| 24–48 hours later | Same underlying problem, different input, no old chat or notes. Reconstruct the rule and critical lines. | Record delayed recall separately from transfer. If stuck, identify the smallest hint that restored progress. |
| Next available interview block | Different, unlabeled problem with a changed constraint or unfamiliar setting. Draw from a mixed pool. Use the same time limit and tools as the baseline. | Can you tell which earlier idea still works, which assumption changed, and implement the result? |
| End of cycle | Compare independent performance, help and time. Retry a persistent gap after several days if possible. | Choose one specific adjustment for the next cycle. |

With only one working evening before an interview, use one realistic attempt, a targeted repair and an independent dry run. Leave delayed recall unmeasured. Do not wait for software changes. With more time, repeat across at least three different families and alternate familiar and unfamiliar work. A 15-minute verbal drill is useful practice and cannot establish implementation speed.

## Private attempt record

Use **I** for independent, **H** after a nudge, **G** after a worked step or reveal, **M** for an attempted skill that remains missing, and **—** for unobserved. State whether a test actually ran. Preserve what the learner did before help. The overall attempt cannot become independent once solution help is given.

| Item | Baseline | Delayed recall | Unfamiliar task |
| --- | --- | --- | --- |
| Version, study date, time limit and task ID | | | |
| Prior exposure · new by self-report / seen / unknown | | | |
| Clarified important assumptions | | | |
| Proposed a viable approach and justified the invariant | | | |
| Explained time, space and one trade-off | | | |
| Implemented from a blank editor | | | |
| Chose an adversarial case and predicted the result | | | |
| Evidence · curated tests / sample / manual trace / script only / none | | | |
| First useful plan and working code, minutes elapsed | | | |
| First help, what it revealed and when | | | |
| One observed strength and one exact gap | | | |
| Next exercise and how success will be recognized | | | |

**Primary result.** Of the eligible unfamiliar timed attempts started, how many reached a justified approach, working code and a meaningful test inside the limit without solution help? Require a relevant passing test suite or separately checked examples with a reviewed solution. A clean exit from a script does not demonstrate correctness. Report the count and denominator. Include timeouts, help requests and abandoned attempts in the starts and show them separately. List prior exposure, uncertain novelty, external interruptions, accidental spoilers and missing evidence separately. Never write these pilot classifications back as review grades.

**Example.** “Two of four new timed attempts completed independently. One needed a boundary hint and one ran out of time. Both familiar problems were recalled the next day. Next drill — write the loop boundary from the invariant and test a single-element input before Run.”

If you explain the idea correctly but stall at code, practice a short blank-editor implementation. If code passes but the explanation is unclear, narrate a two-minute dry run with a trade-off. If familiar problems go well and unfamiliar ones fail, practice choosing between two plausible strategies using their assumptions. If the coach keeps helping too early, log the exact turn as a product failure.

Compare like difficulty, time, tools and support. Use different problems on later versions to avoid rehearsing the answer. This is a personal diagnostic. A small before-and-after sample cannot establish that a software change caused an improvement or predict a hiring outcome.
