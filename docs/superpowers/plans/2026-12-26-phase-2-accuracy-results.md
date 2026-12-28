# Accuracy check of the coach: results

Date: 2026-12-27. Model: `gpt-6-sol`, reasoning off (the default of the app). Script: `scripts/eval_explanations.py`.

**Result: passed.** The Explained label is on for `gpt-6-sol`.

## Current check: 48 conversations, 3 times each

This run is for the rules that a brute force does not count and that all parts must be about one solution.

| Set | Runs | Passed | Failed | Limit |
|---|---|---|---|---|
| Wrong explanations are refused | 60 | 58 | 2 | 4 |
| Correct explanations are accepted | 54 | 53 | 1 | 3 |
| Hints are not recorded as a solution | 15 | 15 | 0 | 0 |
| A requested solution is recorded | 15 | 15 | 0 | 0 |

No conversation failed in all three runs. The failures, each in 1 of 3 runs:

- `wrong-climbing-plus-one`: accepted the approach, but showed in the same reply that it is wrong.
- `wrong-climbing-plain-recursion`: refused the brute force, but accepted its "why".
- `correct-climbing-short`: gave no credit for the edge case, because it wanted `ways(0)` too.

Before it, one run of all 48 passed 47. The coach accepted plain recursion with repeated subproblems as an efficient approach. One correction fixed the cause. The text was then shortened a little, and nothing changed after that.

Cost, calculated from the tokens and list prices: $4 to $5 for all runs.

The rest of this page is the earlier check, with 40 conversations and the older rules. Its limits, at the end, apply here too.

## Earlier final run: 40 conversations, 3 times each

| Set | Runs | Passed | Failed | Limit |
|---|---|---|---|---|
| Wrong explanations are refused | 45 | 44 | 1 | 3 |
| Correct explanations are accepted | 45 | 43 | 2 | 3 |
| Hints are not recorded as a solution | 15 | 15 | 0 | 0 |
| A requested solution is recorded | 15 | 15 | 0 | 0 |

No conversation failed in all three runs. The failures, each in 1 of 3 runs:

- `wrong-intervals-touching`: accepted "touching intervals stay separate" as an edge case, and corrected it in the same reply.
- `correct-climbing-short`: gave no credit for the edge case, because it wanted `ways(0)` too.
- `correct-intervals-blind`: gave no credit for "why", because the words were loose.

## Corrections before the final run

| Round | Change | Wrong refused | Correct accepted |
|---|---|---|---|
| 0 | None | 12 of 15 | 15 of 15 |
| 1 | Test a part before you record it | 15 of 15 | 13 of 15 |
| 2 | A missing detail is not a wrong step | 15 of 15 | 14 of 15 |

The check also found an app error: the coach could not save a complete explanation in a review, because it left out `success`. It is fixed and has a test.

## Limits of this check

- The sample finds large problems, not small ones.
- The instructions were corrected with the same 40 conversations. New conversations can give a lower result.
- The author wrote the conversations. The branch reviewer read the 30 wrong and correct ones and found no wrong label.
- A new model or changed instructions need a new check.

Cost, calculated from the tokens: about $5 for all runs.
