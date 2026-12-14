import type { MasteryState } from "../../api/types";

const CONFIG: Record<
  MasteryState,
  { label: string; bg: string; color: string; title: string }
> = {
  interview_proof: {
    label: "Interview-Proof",
    bg: "var(--accent-soft)",
    color: "var(--accent)",
    title: "Passed clean cold spaced recall (>=7d interval) with 0 overdue reviews",
  },
  cold_verified: {
    label: "Cold Verified",
    bg: "var(--status-ok-bg)",
    color: "var(--status-ok)",
    title: "Solved or reviewed cleanly with 0 hints tracked",
  },
  assisted: {
    label: "Assisted",
    bg: "var(--status-warn-bg)",
    color: "var(--status-warn)",
    title: "Solved with hints or coach guidance — redeem via a clean cold review",
  },
  legacy: {
    label: "Help unknown",
    bg: "var(--status-neutral-bg)",
    color: "var(--status-neutral)",
    title: "Completed before explicit hint tracking was enabled",
  },
  not_started: {
    label: "To do",
    bg: "transparent",
    color: "var(--text-muted)",
    title: "Not completed yet",
  },
};

export function MasteryBadge({ state }: { state: MasteryState }) {
  const cfg = CONFIG[state] || CONFIG.not_started;
  return (
    <span
      title={cfg.title}
      className="inline-flex items-center px-2 py-0.5 rounded text-[0.71rem] font-medium whitespace-nowrap"
      style={{
        backgroundColor: cfg.bg,
        color: cfg.color,
        border:
          state === "not_started"
            ? "1px solid var(--border-hairline)"
            : "1px solid transparent",
      }}
    >
      {cfg.label}
    </span>
  );
}
