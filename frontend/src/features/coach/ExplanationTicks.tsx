import type { ExplanationPoint } from "../../api/types";

const LABELS: [ExplanationPoint, string][] = [
  ["approach", "Approach"],
  ["why", "Why it works"],
  ["edge_cases", "Edge cases"],
  ["complexity", "Time and space"],
];

/** Which parts of the open problem the learner has explained. */
export function ExplanationTicks({ points }: { points: ExplanationPoint[] }) {
  if (!points.length) return null;
  return (
    <div className="explanation-ticks" data-testid="explanation-ticks">
      <span>Your explanation</span>
      <ul>
        {LABELS.map(([point, label]) => {
          const accepted = points.includes(point);
          return (
            <li key={point} data-accepted={accepted}>
              <span aria-hidden>{accepted ? "✓" : "○"}</span> {label}
              <span className="sr-only">{accepted ? ", accepted" : ", still open"}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
