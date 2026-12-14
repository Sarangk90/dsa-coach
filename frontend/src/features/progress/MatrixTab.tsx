import { useState } from "react";
import { X } from "lucide-react";
import type { MatrixResponse } from "../../api/types";
import { MasteryBadge } from "./MasteryBadge";

interface MatrixTabProps {
  matrix: MatrixResponse | undefined;
  onPracticeProblem: (questId: string, patternId: string, title: string, blind?: boolean) => void;
}

const CELL_STYLES: Record<string, { bg: string; label: string }> = {
  first: { bg: "var(--accent)", label: "Solved" },
  review_pass: { bg: "var(--status-ok)", label: "Review passed" },
  review_fail: { bg: "var(--status-danger)", label: "Review missed" },
};

export function MatrixTab({ matrix, onPracticeProblem }: MatrixTabProps) {
  const [selected, setSelected] = useState<{
    patternId: string;
    problemId: string;
    name: string;
    day: string;
    marker: string;
    hints?: number;
    time?: number | null;
  } | null>(null);

  if (!matrix) {
    return (
      <p className="text-[0.86rem]" style={{ color: "var(--text-muted)" }}>
        Loading practice matrix…
      </p>
    );
  }

  return (
    <div className="space-y-4">
      {/* Quiet Legend */}
      <div
        className="flex flex-wrap items-center gap-4 text-[0.76rem]"
        style={{ color: "var(--text-secondary)" }}
      >
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: "var(--accent)" }} />
          First solve
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: "var(--status-ok)" }} />
          Review pass
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: "var(--status-danger)" }} />
          Review miss
        </span>
      </div>

      {/* Selected Cell Inspector */}
      {selected && (
        <div
          className="px-4 py-3 rounded-xl border flex flex-wrap items-center justify-between gap-3 text-[0.82rem]"
          style={{
            backgroundColor: "var(--bg-surface)",
            borderColor: "var(--accent)",
          }}
        >
          <div>
            <span className="font-semibold">{selected.name}</span>
            <span className="mx-2" style={{ color: "var(--text-muted)" }}>·</span>
            <span className="tabular-nums">{selected.day}</span>
            <span className="mx-2" style={{ color: "var(--text-muted)" }}>·</span>
            <span>{CELL_STYLES[selected.marker]?.label || selected.marker}</span>
            {selected.hints !== undefined && (
              <span className="ml-2 tabular-nums" style={{ color: "var(--text-muted)" }}>
                ({selected.hints} hints{selected.time ? `, ${selected.time}m` : ""})
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() =>
                onPracticeProblem(selected.problemId, selected.patternId, selected.name, true)
              }
              className="px-2.5 py-1 rounded-md text-[0.76rem] font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--action)",
                color: "var(--accent-text)",
              }}
            >
              Review in Coach
            </button>
            <button
              type="button"
              onClick={() => setSelected(null)}
              aria-label="Close cell details"
              className="p-1 cursor-pointer"
              style={{ color: "var(--text-muted)" }}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {/* Accessible Matrix Table */}
      <div
        className="rounded-xl border overflow-x-auto scroll-contain"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border-hairline)",
        }}
      >
        <table className="w-full border-collapse text-[0.8rem]">
          <thead>
            <tr
              className="border-b"
              style={{
                backgroundColor: "var(--bg-subtle)",
                borderColor: "var(--border-hairline)",
              }}
            >
              <th className="sticky left-0 z-10 text-left px-3 py-2 font-semibold min-w-[230px]" style={{ backgroundColor: "var(--bg-subtle)" }}>
                Problem
              </th>
              <th className="text-left px-2 py-2 font-semibold">State</th>
              {matrix.days.map((d) => {
                const isToday = d === matrix.today;
                return (
                  <th
                    key={d}
                    className="px-1 py-2 font-mono text-[0.68rem] font-medium text-center tabular-nums"
                    style={{
                      color: isToday ? "var(--accent)" : "var(--text-muted)",
                    }}
                  >
                    {d.slice(5)}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {matrix.patterns.map((pat) => (
              <FragmentPatternRows
                key={pat.pattern_id}
                pattern={pat}
                days={matrix.days}
                today={matrix.today}
                onSelectCell={setSelected}
                onPracticeProblem={onPracticeProblem}
              />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function FragmentPatternRows({
  pattern,
  days,
  today,
  onSelectCell,
  onPracticeProblem,
}: {
  pattern: MatrixResponse["patterns"][number];
  days: string[];
  today: string;
  onSelectCell: (sel: {
    patternId: string;
    problemId: string;
    name: string;
    day: string;
    marker: string;
    hints?: number;
    time?: number | null;
  }) => void;
  onPracticeProblem: (questId: string, patternId: string, title: string, blind?: boolean) => void;
}) {
  return (
    <>
      <tr
        className="border-t"
        style={{
          backgroundColor: "var(--bg-subtle)",
          borderColor: "var(--border-hairline)",
        }}
      >
        <td
          colSpan={days.length + 2}
          className="px-3 py-1.5 text-[0.74rem] font-semibold uppercase tracking-wider"
          style={{ color: "var(--text-secondary)" }}
        >
          {pattern.pattern_name}{" "}
          <span className="tabular-nums font-normal" style={{ color: "var(--text-muted)" }}>
            ({pattern.done}/{pattern.total})
          </span>
        </td>
      </tr>
      {pattern.problems.map((prob) => (
        <tr
          key={prob.problem_id}
          className="border-t"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <td
            className="sticky left-0 z-10 px-3 py-1.5"
            style={{ backgroundColor: "var(--bg-surface)" }}
          >
            <button
              type="button"
              onClick={() =>
                onPracticeProblem(
                  prob.problem_id,
                  pattern.pattern_id,
                  prob.name,
                  prob.status !== "todo"
                )
              }
              className="text-left font-medium hover:underline cursor-pointer truncate max-w-[210px] block"
            >
              {prob.name}
            </button>
          </td>
          <td className="px-2 py-1.5">
            <MasteryBadge state={prob.mastery_state} />
          </td>
          {days.map((d) => {
            const marker = prob.cells[d];
            const ev = prob.cell_events[d];
            const isDue = prob.next_review_date === d;
            return (
              <td
                key={d}
                className="px-1 py-1.5 text-center"
                style={
                  d === today
                    ? { backgroundColor: "color-mix(in srgb, var(--accent) 6%, transparent)" }
                    : undefined
                }
              >
                {marker ? (
                  <button
                    type="button"
                    aria-label={`${prob.name} on ${d}: ${CELL_STYLES[marker]?.label || marker}`}
                    onClick={() =>
                      onSelectCell({
                        patternId: pattern.pattern_id,
                        problemId: prob.problem_id,
                        name: prob.name,
                        day: d,
                        marker,
                        hints: ev?.hints_used,
                        time: ev?.time_minutes,
                      })
                    }
                    className="w-3.5 h-3.5 rounded-[3px] inline-block cursor-pointer transition-transform hover:scale-125"
                    style={{ backgroundColor: CELL_STYLES[marker]?.bg || "var(--accent)" }}
                  />
                ) : isDue ? (
                  <span
                    title={`Review due ${d}`}
                    className="w-2 h-2 rounded-full inline-block"
                    style={{
                      border: "1.5px solid var(--status-warn)",
                    }}
                  />
                ) : (
                  <span
                    className="w-1 h-1 rounded-full inline-block opacity-20"
                    style={{ backgroundColor: "var(--text-muted)" }}
                  />
                )}
              </td>
            );
          })}
        </tr>
      ))}
    </>
  );
}
