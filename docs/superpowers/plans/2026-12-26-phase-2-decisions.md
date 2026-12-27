# Decisions made while Phase 2 was built

Plan: [Coaching experience](2026-12-26-phase-2-coaching-experience.md). These are choices where the plan was silent, or where the code showed that the plan was not correct.

| # | Part | Decision | Reason | Cost if wrong |
|---|---|---|---|---|
| 1 | Setup | The baseline has 1 ruff finding (UP042) and 9 unformatted files. Leave them | Formatting must not mix with real changes | None |
| 2 | Setup | Tests run with PYTHON_DOTENV_DISABLED=1 and a dummy key | The worktree is inside the main checkout, so its .env would load real keys | None |
| 3 | Task 1 | In a review, messages_ago counts only the messages of this question (the plan counts all) | The coach sees only those in a review, so the count must match its view | None known |
| 4 | Task 2 | The D4 sentence needs an independent result and a shown solution on a day after the last independent result and before this proof; the plan's third condition (the result before it was learning or a miss) is dropped | A learner who reads a solution and closes the app without Finish has no such result, and the sentence is still true | None known, "read a better solution after solving alone" stays silent (tested) |
| 5 | Task 3 | The test server with the Explained label is a second Playwright project ("explained") on its own port, and it starts with two reviews that are due | A problem practised today is never due, so the browser cannot prepare one | None |
| 6 | Task 3 | The card stands at the end of the conversation, not above the message box, and has a Close button | A full card above the box leaves no room for the conversation on a phone | Move one element |
| 7 | Task 3 | "Continue" shows only after the dashboard has loaded the new result | The older suggestion can be the problem that was just finished | The button appears a moment later |
| 8 | Task 4 | `suggest_miss` also returns attempt_id, not only reason and label | The screen needs the ID of exactly the attempt that the coach meant | None, it is already public |
| 9 | Task 4 | The editor opens the next attempt for every recorded result (its buttons, the prompt, and also a coach result) in one effect | Before, a run after a coach result was not saved | One extra open attempt, which is empty |
| 10 | Task 5 | `next_problem` receives the problems of both tracks plus a source filter, not only the track's problems | "solved counts all tracks" is impossible from the ids of one track | None, the walk through 93 and 80 problems passes |
| 11 | Task 5 | `days_since_last_practice` is removed from the dashboard data, not only from the screen | Nothing else read it | None |
| 12 | Task 5 | "2 days ago we worked on X" stays in the warm-up text (changed by 23) | It says what was learned recently, not how many days were missed | One sentence |
| 13 | Task 6 | `practise_next` treats every point explained in an earlier practice attempt as known, also after a complete explanation (known_points restarts there) | Else a learner who only codes again is told "you often leave out why it works" | The sentence appears a little less often |
| 14 | Task 6 | Coded and explained counts come from the problem states, also before Finish | The badge already shows Coded then, and the count did not | None |
| 15 | Task 6 | `alone_after_help` counts all tracks | The sentence names no track, like "Problems solved" | One number |
| 16 | Task 6 | Zero counts for explained and interview-ready are left out of the pattern row | "0 explained" would show while the label is off | None |
| 17 | Task 6 | `stats.explained_count` is null while the label is off; the screen uses it to choose the three texts | No new endpoint or flag | None |
| 18 | Task 7 | The check runs with the Explained label on | It then measures what learners would get after the release | None, the script restores the flag |
| 19 | Task 7 | A single pass uses the same share as the release limit (1 of 15), and "failed in every run" applies only with repeats | The plan gives limits for 3 repeats only | One more or one less prompt round |
| 20 | Task 7 | A case has 240 seconds, then it counts as not run | Else one hanging call blocks the whole paid run | Run that case again |
| 21 | Task 7 | `blind_review.md` calls suggest_miss instead of naming the Miss button | The question on the screen has the button | One sentence |
| 22 | Task 9 | Task 9 runs before Task 8 with the label off, and the scenario tests switch the label on themselves | The paid run needs the user, everything else does not | After a prompt change in Task 8, the changed prompt is not in the final review |
| 23 | Review | The Task 5 ruling "2 days ago we worked on X stays" is reversed, it now says "Recently" | The design says never to mention missed days | The opening is a little less exact |
| 24 | Review | A message sent during problem A never counts for problem B, even if it really explains B | A false proof cannot be undone, a repeated sentence can | The learner sometimes says an idea again |
| 25 | Review | Finish on an empty attempt repeats today's result, also after a miss | The learner must not think that work was lost | Finish after a miss shows the miss card again |
| 26 | Review | `suggest_miss` may create an empty attempt | An empty attempt is no evidence and the answer needs an ID | Some empty rows in the table |
| 27 | Review | In the accuracy check a refused or failed wrong decision counts as a failure | It measures the judgement of the coach | The check is stricter than real use |
| 28 | Review | The reviewer's "declined to judge" items stand (older behaviour, or decided in the plan). The raw tool results in the event stream are not shown on any screen | I read each item, and none changes stored data or misleads the learner | Small, no stored data is affected |
| 29 | Task 8 | No example conversation was changed. All 3 failures of the first run were mistakes of the coach | In each one, the coach broke the idea in its reply but recorded it | None known |
| 30 | Task 8 | A loosely worded or short part counts, and the coach then asks about the missing detail | The stricter rule of round 1 refused 2 of 15 correct explanations | Some explanations count a little too early |
| 31 | Task 8 | In a review, `record_review` without `success` means true, as the tool describes | The coach left it out and could not save a complete review. The server still needs evidence before it saves | None known |
| 32 | Task 8 | The final run started after 2 correction rounds, not 3 | Round 2 was inside all limits, and more changes would only fit these 40 examples | A third round could have fixed the 2 refused examples |
| 33 | Task 8 | The instruction changes of Task 8 have tests and the paid check, but no second reviewer | The plan has one reviewer, and that review was before Task 8 | A small mistake in 6 files could be missed |
| 34 | After the merge | The label is on only for a model in `CHECKED_COACHES`. The user chose this after a review of the last two commits | The default coach, `claude-sonnet-5`, was never checked | Evidence has no model name: after a change to a checked model, older explanations count too |
| 35 | After the merge | A brute force does not earn Explained, and all four parts must be about one solution. The user chose the first rule. An approach need not be the fastest one | Interviews test an efficient solution. The old rule accepted any correct idea | "Efficient" is a judgement of the coach. Older points for a brute force stay accepted |
| 36 | After the merge | 8 new example conversations (48 in total): 5 wrong, 3 correct | No conversation tested a brute force or parts of two solutions | The paid check costs about 20% more |
| 37 | After the merge | The `get_hint` tool is removed. The coach writes its own hints | No problem has stored hints, so each call failed | Stored hints would need the tool again |
| 38 | After the merge | Blank Slate text that was not run stays in this browser until it is run, saved or replaced by the saved file | "Done for today" lost it | It is not on other devices |
| 39 | After the merge | On a small and short screen, an open result card hides the problem text and the run output | Run and Finish were off the screen | The learner closes the card to see them again |
| 40 | After the merge | Each browser test file has its own app and database (ports 8765 to 8769) | Four tests passed or failed with the order of the files | Five small servers during a test run |

## Small problems that are not fixed

None are known. Both earlier ones (Blank Slate changes, the card on a very small phone) are fixed in 38 and 39.
