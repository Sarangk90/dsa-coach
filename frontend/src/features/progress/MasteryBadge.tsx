import { createContext, useContext } from "react";
import type { MasteryState } from "../../api/types";

/** True when the Explained label is on, so the texts may offer it. */
export const ExplainedLabel = createContext(false);

const CONFIG: Record<MasteryState, { label: string; bg: string; color: string; title: string }> = {
  to_do: {
    label: "To do",
    bg: "transparent",
    color: "var(--text-muted)",
    title: "Not started yet",
  },
  learning: {
    label: "Learning",
    bg: "var(--status-neutral-bg)",
    color: "var(--status-neutral)",
    title: "You worked on this problem. Next, do it on your own.",
  },
  explained: {
    label: "Explained",
    bg: "var(--status-ok-bg)",
    color: "var(--status-ok)",
    title: "You explained the solution on your own",
  },
  coded: {
    label: "Coded",
    bg: "var(--status-ok-bg)",
    color: "var(--status-ok)",
    title: "You coded it on your own and all tests passed",
  },
  verified: {
    label: "Verified",
    bg: "var(--status-ok-bg)",
    color: "var(--status-ok)",
    title: "You explained it and coded it on your own",
  },
  interview_ready: {
    label: "Interview-ready",
    bg: "var(--accent-soft)",
    color: "var(--accent)",
    title: "You recalled it on your own at least 5 days later",
  },
};

export const stateLabel = (state: MasteryState) => CONFIG[state].label;

export function MasteryBadge({
  state,
  earlierSolve = false,
}: {
  state: MasteryState;
  earlierSolve?: boolean;
}) {
  const cfg = CONFIG[state];
  const how = useContext(ExplainedLabel) ? "Explain it or code it again" : "Code it again";
  const earlier = earlierSolve && state === "learning";
  return (
    <span
      title={earlier ? `Your earlier solve is kept. ${how} to move it up.` : cfg.title}
      className="inline-flex items-center px-2 py-0.5 rounded text-[0.71rem] font-medium whitespace-nowrap"
      style={{
        backgroundColor: cfg.bg,
        color: cfg.color,
        border: state === "to_do" ? "1px solid var(--border-hairline)" : "1px solid transparent",
      }}
    >
      {cfg.label}
      {earlier && " · solved earlier"}
    </span>
  );
}
