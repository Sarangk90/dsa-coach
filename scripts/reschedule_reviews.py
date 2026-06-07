"""One-time: pull spaced-repetition reviews into the interview run-up (Phase 1).

Usage:
    python scripts/reschedule_reviews.py                 # dry run (default)
    python scripts/reschedule_reviews.py --apply
    python scripts/reschedule_reviews.py --apply --interview-date 2026-06-29

Run with the coaching app / dashboard closed (SQLite write lock). A timestamped backup
of coach.db is written before any change.
"""

from __future__ import annotations

import argparse
import shutil
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from dsa_coach.curriculum import get_curriculum
from dsa_coach.domain.review_scheduling import (
    distribute_first_pass,
    next_review_interval,
)
from dsa_coach.storage.db import DEFAULT_DB_PATH
from dsa_coach.storage.models import QuestCompletion
from dsa_coach.storage.sync import SyncDatabase

DEFAULT_INTERVIEW_DATE = "2026-06-29"
FIRST_PASS_DAYS = 6
BUFFER_DAYS = 9  # keep in sync with constants.INTERVIEW_REVIEW_BUFFER_DAYS


def _pattern_order(mode: str = "fast_track") -> dict[str, int]:
    return {
        pid: i
        for i, p in enumerate(get_curriculum(mode))
        if (pid := p.get("pattern_id")) is not None
    }


def order_completions(
    completions: list[QuestCompletion], mode: str = "fast_track"
) -> list[QuestCompletion]:
    """Sort completions into curriculum pattern order, stable within a pattern."""
    order = _pattern_order(mode)
    fallback = len(order)
    return sorted(
        completions,
        key=lambda c: (order.get(c.pattern_id, fallback), c.completed_at, c.quest_id),
    )


def build_plan(
    db: SyncDatabase, today: date, n_days: int = FIRST_PASS_DAYS
) -> tuple[dict[str, date], dict[str, QuestCompletion]]:
    """Return (quest_id -> first_review_date, quest_id -> completion)."""
    ordered = order_completions(db.get_completed_quests())
    quest_ids = [c.quest_id for c in ordered]
    plan = distribute_first_pass(quest_ids, today + timedelta(days=1), n_days)
    return plan, {c.quest_id: c for c in ordered}


def apply_plan(
    db: SyncDatabase,
    plan: dict[str, date],
    comp_by_id: dict[str, QuestCompletion],
    today: date,
) -> None:
    """Set each completion's first-pass due date and reset its review cycle."""
    midnight = datetime.combine(today, datetime.min.time())
    for quest_id, day in plan.items():
        comp = comp_by_id[quest_id]
        comp.last_reviewed = midnight
        comp.next_review_in = (day - today).days
        comp.review_count = 0
        db.upsert_quest_completion(comp)


def _simulate_load(plan: dict[str, date], deadline: date) -> Counter:
    """Projected total daily reviews (first pass + on-time reappearances)."""
    load: Counter = Counter()
    for first_day in plan.values():
        cur, rc = first_day, 0
        load[cur] += 1
        while True:
            rc += 1
            interval = next_review_interval(rc, True, cur, deadline)
            nxt = cur + timedelta(days=interval)
            if nxt > deadline:
                break
            load[nxt] += 1
            cur = nxt
    return load


def _print_plan(
    plan: dict[str, date],
    comp_by_id: dict[str, QuestCompletion],
    today: date,
    deadline: date,
) -> None:
    by_day: dict[date, list[str]] = {}
    for qid, day in plan.items():
        by_day.setdefault(day, []).append(comp_by_id[qid].pattern_id)
    print(f"\nFirst-pass schedule (deadline {deadline}):")
    for day in sorted(by_day):
        cnt = Counter(by_day[day])
        desc = ", ".join(f"{k}x{v}" for k, v in cnt.items())
        print(f"  {day} {day.strftime('%a')}: {len(by_day[day]):2d}  [{desc}]")
    load = _simulate_load(plan, deadline)
    print("\nProjected total daily load (first pass + on-time reappearances):")
    d = today + timedelta(days=1)
    while d <= deadline:
        print(f"  {d} {d.strftime('%a')}: {load.get(d, 0)}")
        d += timedelta(days=1)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Reschedule spaced-repetition reviews into the interview run-up."
    )
    ap.add_argument(
        "--apply", action="store_true", help="write changes (default: dry run)"
    )
    ap.add_argument("--interview-date", default=DEFAULT_INTERVIEW_DATE)
    ap.add_argument("--db", default=str(DEFAULT_DB_PATH))
    args = ap.parse_args()

    today = date.today()
    deadline = date.fromisoformat(args.interview_date) - timedelta(days=BUFFER_DAYS)

    with SyncDatabase(args.db) as db:
        plan, comp_by_id = build_plan(db, today)
        if not plan:
            print("No completed quests to reschedule.")
            return
        _print_plan(plan, comp_by_id, today, deadline)

        if not args.apply:
            print("\n[dry run] no changes written. Re-run with --apply to commit.")
            return

        backup = Path(args.db).with_suffix(f".bak-{datetime.now():%Y%m%d-%H%M%S}.db")
        shutil.copy2(args.db, backup)
        print(f"\nBackup written: {backup}")

        db.set_interview_date("default", args.interview_date)
        apply_plan(db, plan, comp_by_id, today)
        print(
            f"Applied. Interview date set to {args.interview_date}. "
            f"{len(plan)} reviews rescheduled."
        )


if __name__ == "__main__":
    main()
