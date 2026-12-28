# Phone learning and visible progress: design for Phases 3 to 5

Date: 2026-12-26
Status: revision 3, waiting for approval. No product code is written.
Needs: [Learning evidence and coaching](2026-12-26-attempt-record-and-honest-credit-design.md), Phases 1 and 2.

## Aim

A learner can have a useful session on a phone, with no keyboard and no code editor. The same
progress continues on the computer. The strongest reward is to understand something that
was difficult before.

## What happens today

I ran the app at 375 × 812 with a mocked model, and read the code.

| Finding | Effect |
|---|---|
| The server accepts only `127.0.0.1` and local host names | A phone cannot open the app |
| Practice and mock open the code editor over the full screen | The coach is hidden |
| A lost connection cancels the reply. The Stop button uses the same signal. | A locked phone loses the answer |
| A repeated turn ID gets "Turn already received. Reload to continue." | No real recovery |
| The learner's message is saved before the model starts | Good base: the learner's words are safe |
| 6 of 9 visible buttons on Progress are less than 40 px high | Hard to tap |
| Home, chat and drill fit the screen | The base layout is good |

---

# Phase 3: Phone learning

## Private access

**Built on 2026-12-27**, with these differences. `python coach.py --phone` replaces
`COACH_REMOTE_HOST`: it reads the address from Tailscale. Only the Tailscale account that owns
the computer gets in. A remote session can still create a missing starter file, which never
replaces a file. The guided session and rewards below are not built.

The app stays on `127.0.0.1`. Tailscale Serve passes requests to it over HTTPS. A setting,
`COACH_REMOTE_HOST`, allows one exact host name. It is empty by default.

| Choice | Decision |
|---|---|
| Private network (Tailscale) | **Yes.** It is already installed on this computer. |
| Home Wi-Fi address | No. There is no encryption and no login, and the app can run Python. |
| Hosting for other people | Separate project: accounts, separate data, safe code execution |

### Remote limits

A request is remote if its host is not local or it has a forwarding header. The middleware
stores this in one request-scoped value (a Python `ContextVar`). The lowest functions check
it, so API routes and coach tools follow the same rule:

| Operation | Function to guard | Reached by |
|---|---|---|
| Run code | `run_solution_code` | Run route |
| Autocomplete | `get_python_completions` | Editor route |
| Write a solution | `_atomic_write_text` | Save route |
| Create a starter file | `ensure_quest_solution_file` | `start_quest` and `manage_solution` tools |
| Open a browser on the computer | `webbrowser.open` | `start_quest` tool |

On a remote request, `start_quest` returns the problem without creating a file. The learner can
read a saved solution. For a problem that is not blind, this is `show_solution`.

There is no login. Any device in the private network can read progress and use the model.
The setup guide must say this.

Not tested: which host and forwarding headers Tailscale Serve sends, and if the request value
reaches streamed coach tools. Both are the first tests of this phase.

## The session

**Think → Learn → Explain → Result**

| Step | What happens | Can skip? |
|---|---|---|
| Think | Read the problem and say a first idea | Yes |
| Learn | One small example, step by step, with "Predict Next" | Yes |
| Explain | Fill the gaps in the four points in conversation | No, but earlier answers count |
| Result | The result card from Phase 2 | - |

A learner who already understands says the full explanation in the first message and goes
to the result. The steps are guidance for the coach, not screens that the learner must pass.

- Below 768 px, the editor does not open by itself. A "Code" link opens it for reading.
- The message box says "Type or dictate your idea". Phone keyboards have dictation, so the
  app needs no speech feature.
- Main buttons are at least 44 px high.
- Mock interview says "Best on a computer".

## Interrupted sessions

| Case | New behavior |
|---|---|
| The phone locks or loses signal during a reply | The server finishes the reply and saves it |
| The learner returns | The app reads the saved turn and shows it |
| The learner taps Stop | A new explicit stop request cancels. A lost connection does not. |
| The server stopped during the turn | "Try again" uses the saved message again, without a copy |
| A point was recorded before the interruption | It stays. Finish still gives one result. |
| Text was typed but not sent | The phone keeps the draft |

The route `GET /api/sessions/{id}/turns/{turn_id}` already returns status and messages. The new
parts are the stop request, the reply that continues, and the retry of a saved message.
A reply that continues has the same tool limits and a time limit.

## Continue learning

Home shows at most three items, on the phone and the computer:

```text
Continue learning
Two Sum                  Ready to code
Group Anagrams           Try it independently
Longest Substring        Continue explanation
```

| Label | Rule | On a phone |
|---|---|---|
| Continue explanation | Some points are missing | Same |
| Ready to code | Explained, not Coded, has tests | "Code on your computer" |
| Try it independently | A solution was shown before today, no complete proof | Same |

This is a query on `attempts`. There is no device column and no second progress system.
Order on home: an open session, then due reviews, then Continue learning, then one new problem.

**Same-day path:** open on the phone, discuss with the coach, explain, then code on the computer
that evening. If no solution was shown, the problem is Verified. If one was shown, the
learner still codes it for practice, and the independent proof comes in a later review.

---

# Visible progress

This small part ships with Phase 2 and uses its result card. It has no new data.

```text
Arrays & Hashing
8 of 12 problems explored
6 explained
5 implemented
3 interview-ready
Practise next: when to shrink the window
```

One line answers "Am I becoming more independent?":
"4 problems that you learned with the coach, you now do alone." It is a query, not a score.
It appears only when the number is more than zero.

# Phase 4: Revision and depth

- **My Explanations.** The learner's own messages for each point, grouped by pattern. It is
  a read-only view of Phase 1 data. It is hidden during blind reviews. Opening one for a
  problem on the day of its review counts as a shown solution.
- **Better drills.** 85 of 93 cards show only a title and a study note. Build them from the 93
  full statements. Check each card for text that shows the pattern.
- **Sibling problems.** After Verified, offer a different problem with the same idea.
- **Unfamiliar problems.** Regularly offer one with no pattern label. This tests the final
  aim: to solve new problems alone.

Sibling and unfamiliar problems need content: statements, tests and links between problems.
They need their own short design before the build. Start with Sliding Window, Backtracking
and Dynamic Programming.

# Phase 5: Optional

- Mock debrief with the final code and test result, after consent and a preview.
- More rewards, only if usage shows a need. Any schema change for them is a separate migration.

**Deferred:** weekly goals, permanent wins, achievement collections, phone badges, comeback
rewards. The 12 old milestones stay in the database and are not shown.

**Not planned:** XP, levels, leaderboards, streaks, daily obligations.

---

## Tests

All use temporary databases and a mocked model.

- Access: closed by default. The exact host works. Others get `403`.
- Remote limits: each row of the table, through the route **and** through a coach tool. Also a
  request that pretends to be `localhost`.
- Phone screen, 375 × 812: a full session without the editor. A learner who explains at once
  skips Learn.
- Scenario 6: explain at phone size, code at computer size on the same day, get Verified.
- Scenario 11: drop the connection in a reply, return, see the reply, and get one result.
- Stop still cancels.
- My Explanations and Continue learning show nothing about a problem in a blind review.

## Done when

**Phase 3:** a real phone completes a session, loses its connection once without lost work, and the
computer then shows "Ready to code". The phone cannot run code or write files.

**Phase 4:** a learner can revise from their own words, and each pattern offers at least one
problem that the learner has not seen.

## Left to the builder

Component boundaries, exact labels within the current visual style, and the time limit for a
reply that continues.
