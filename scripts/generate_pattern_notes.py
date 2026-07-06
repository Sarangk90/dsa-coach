#!/usr/bin/env python
"""Generate Obsidian pattern notes from coaching session history.

Reads coach.db, synthesizes one note per pattern (Revision + Reference),
and writes Obsidian Flavored Markdown to notes/Patterns/.

Usage:
    python scripts/generate_pattern_notes.py                  # dry run, all patterns
    python scripts/generate_pattern_notes.py --apply          # generate all patterns
    python scripts/generate_pattern_notes.py --apply --limit 10
    python scripts/generate_pattern_notes.py --apply --force  # overwrite existing
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

# ── project root on sys.path ─────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dsa_coach.curriculum import get_pattern_by_id, get_pattern_name
from dsa_coach.notes.context import load_pattern_learning_context
from dsa_coach.notes.generator import (
    assemble_pattern_note,
    build_frontmatter,
    extract_session_digest,
    pattern_note_filename,
    synthesize_reference_section,
    synthesize_revision_section,
    write_pattern_note,
)
from dsa_coach.notes.transcript import (
    format_session_transcript,
    group_sessions_by_pattern,
    rank_patterns_by_recency,
)
from dsa_coach.storage.sync import SyncDatabase

NOTES_DIR = ROOT / "notes" / "Patterns"
MIN_TURNS = 4  # skip sessions with fewer user+assistant turns
COST_CHECKPOINT = 10  # print cost summary after every N patterns


# ── cost estimation ───────────────────────────────────────────────────────────

# claude-sonnet-4-6 pricing ($/1M tokens)
_IN_PRICE = 3.0
_OUT_PRICE = 15.0


def _cost_usd(in_tokens: int, out_tokens: int) -> float:
    return (in_tokens / 1_000_000) * _IN_PRICE + (out_tokens / 1_000_000) * _OUT_PRICE


def _print_cost_summary(label: str, in_tokens: int, out_tokens: int) -> None:
    cost = _cost_usd(in_tokens, out_tokens)
    print(
        f"\n  [{label}] tokens: {in_tokens:,} in + {out_tokens:,} out"
        f"  ≈ ${cost:.3f} (claude-sonnet-4-6 pricing)"
    )


# ── per-pattern generation ────────────────────────────────────────────────────


def generate_note_for_pattern(
    db: SyncDatabase,
    pattern_id: str,
    sessions: list[dict],
    *,
    apply: bool,
    force: bool,
    today: str,
) -> tuple[bool, int, int]:
    """Generate and optionally write one pattern note.

    Returns (was_written, input_tokens, output_tokens).
    """
    pattern_name = get_pattern_name(pattern_id)
    filename = pattern_note_filename(pattern_id)
    out_path = NOTES_DIR / filename

    if not force and out_path.exists():
        print(f"  skip  {pattern_name} (exists — use --force to overwrite)")
        return False, 0, 0

    print(f"  {'gen ' if apply else 'dry '} {pattern_name}  ({len(sessions)} sessions)")

    if not apply:
        return False, 0, 0

    total_in = total_out = 0

    # Pass 1: extract a digest per qualifying session
    digests: list[str] = []
    for s in sessions:
        messages = db.get_messages(s["id"])
        dialogue = [m for m in messages if m.role in ("user", "assistant")]
        if len(dialogue) < MIN_TURNS:
            continue
        transcript = format_session_transcript(messages)
        session_meta = {
            "date": s.get("updated_at", "")[:10],
            "quest": s.get("current_quest") or "unknown",
        }
        digest, inp, out = extract_session_digest(
            transcript, session_meta, pattern_name
        )
        digests.append(digest)
        total_in += inp
        total_out += out

    if not digests:
        print(f"    no qualifying sessions for {pattern_name} — skipping")
        return False, total_in, total_out

    # Pass 2: revision section
    learning_ctx = load_pattern_learning_context(db, "default", pattern_id)
    revision, inp, out = synthesize_revision_section(
        digests, learning_ctx, pattern_name
    )
    total_in += inp
    total_out += out

    # Pass 3: reference section (extracted facts only — lightweight)
    pattern_meta = get_pattern_by_id(pattern_id, "fast_track") or {
        "pattern_name": pattern_name,
        "description": "",
    }
    reference, inp, out = synthesize_reference_section(
        digests, pattern_meta, pattern_name
    )
    total_in += inp
    total_out += out

    # Assemble and write
    frontmatter = build_frontmatter(
        pattern_id=pattern_id,
        pattern_name=pattern_name,
        source_session_count=len(digests),
        date=today,
    )
    note = assemble_pattern_note(frontmatter, revision, reference)
    write_pattern_note(out_path, note)
    print(f"    wrote {out_path.relative_to(ROOT)}")

    return True, total_in, total_out


# ── main ──────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate Obsidian pattern notes from coach.db"
    )
    parser.add_argument(
        "--apply", action="store_true", help="Write files (default: dry run)"
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing notes")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        metavar="N",
        help="Max patterns to process (0 = all, default: 0)",
    )
    args = parser.parse_args()

    today = date.today().isoformat()

    with SyncDatabase() as db:
        all_sessions = db.list_sessions()  # limit=None → all
        pattern_sessions = group_sessions_by_pattern(all_sessions)
        ordered_patterns = rank_patterns_by_recency(all_sessions)

    if args.limit > 0:
        ordered_patterns = ordered_patterns[: args.limit]

    total_patterns = len(ordered_patterns)
    if total_patterns == 0:
        print("No patterns found with session data.")
        return

    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"\n{mode} — {total_patterns} patterns\n")

    run_in = run_out = 0
    written = 0

    with SyncDatabase() as db:
        for i, pattern_id in enumerate(ordered_patterns, 1):
            sessions = pattern_sessions.get(pattern_id, [])
            was_written, pat_in, pat_out = generate_note_for_pattern(
                db,
                pattern_id,
                sessions,
                apply=args.apply,
                force=args.force,
                today=today,
            )
            run_in += pat_in
            run_out += pat_out
            if was_written:
                written += 1

            # Cost checkpoint after every COST_CHECKPOINT patterns
            if args.apply and i % COST_CHECKPOINT == 0 and i < total_patterns:
                _print_cost_summary(f"after {i} patterns", run_in, run_out)
                remaining = total_patterns - i
                projected_in = int(run_in / i * total_patterns)
                projected_out = int(run_out / i * total_patterns)
                print(
                    f"  projected total ({remaining} remaining):"
                    f" ${_cost_usd(projected_in, projected_out):.3f}"
                )

    if args.apply:
        print(f"\nDone. {written}/{total_patterns} notes written.")
        _print_cost_summary("total", run_in, run_out)
    else:
        print(f"\nDry run complete. {total_patterns} notes would be generated.")
        print("Re-run with --apply to write files.")


if __name__ == "__main__":
    main()
