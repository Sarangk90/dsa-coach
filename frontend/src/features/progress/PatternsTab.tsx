import { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  ExternalLink,
  Plus,
  Trash2,
} from "lucide-react";
import type { MemoryState, PatternRoadmap } from "../../api/types";
import { MasteryBadge } from "./MasteryBadge";

function MemoryStateBadge({ state, summary }: { state?: MemoryState; summary?: string | null }) {
  if (!state || state === "unseen") return null;
  const styles: Record<string, { label: string; bg: string; color: string }> = {
    fresh: { label: "Fresh", bg: "var(--status-ok-bg)", color: "var(--status-ok)" },
    fading: { label: "Fading", bg: "var(--status-warn-bg)", color: "var(--status-warn)" },
    rusty: { label: "Needs a refresh", bg: "var(--status-danger-bg)", color: "var(--status-danger)" },
  };
  const cfg = styles[state];
  if (!cfg) return null;
  return (
    <span
      title={summary || cfg.label}
      className="text-[0.7rem] font-medium px-1.5 py-0.5 rounded"
      style={{ backgroundColor: cfg.bg, color: cfg.color }}
    >
      {cfg.label}
    </span>
  );
}

/** What the learner has shown in this pattern. A zero is left out. */
function counts(pat: PatternRoadmap): string {
  return [
    `${pat.explored} of ${pat.total} explored`,
    pat.explained > 0 && `${pat.explained} explained`,
    pat.testable > 0 && `${pat.coded} of ${pat.testable} implemented`,
    pat.interview_ready > 0 && `${pat.interview_ready} interview-ready`,
  ]
    .filter(Boolean)
    .join(" · ");
}

interface PatternsTabProps {
  patterns: PatternRoadmap[];
  onLearnPattern: (patternId: string, patternName: string) => void;
  onPracticeProblem: (questId: string, patternId: string, title: string, blind?: boolean) => void;
  onAddTakeaway: (patternId: string, takeaway: string, pitfall?: string) => Promise<void>;
  onDeleteTakeaway: (patternId: string, takeawayId: string) => Promise<void>;
}

export function PatternsTab({
  patterns,
  onLearnPattern,
  onPracticeProblem,
  onAddTakeaway,
  onDeleteTakeaway,
}: PatternsTabProps) {
  const [expandedId, setExpandedId] = useState<string | null>(
    patterns[0]?.pattern_id || null
  );
  const initializedRef = useRef(patterns.length > 0);

  useEffect(() => {
    if (!initializedRef.current && patterns.length > 0) {
      initializedRef.current = true;
      setExpandedId(patterns[0].pattern_id);
    }
  }, [patterns]);
  const [addingFor, setAddingFor] = useState<string | null>(null);
  const [takeawayText, setTakeawayText] = useState("");
  const [pitfallText, setPitfallText] = useState("");

  const handleSaveTakeaway = async (patternId: string) => {
    if (!takeawayText.trim()) return;
    await onAddTakeaway(patternId, takeawayText.trim(), pitfallText.trim() || undefined);
    setTakeawayText("");
    setPitfallText("");
    setAddingFor(null);
  };

  return (
    <div className="space-y-2.5">
      {patterns.map((pat) => {
        const isOpen = expandedId === pat.pattern_id;
        return (
          <section
            key={pat.pattern_id}
            className="rounded-xl border overflow-hidden"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: isOpen ? "var(--border-strong)" : "var(--border-hairline)",
            }}
          >
            {/* Row Header */}
            <button
              type="button"
              onClick={() => setExpandedId(isOpen ? null : pat.pattern_id)}
              aria-expanded={isOpen}
              className="w-full px-4 py-3.5 flex items-center justify-between gap-4 text-left cursor-pointer"
            >
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2.5">
                  <span className="font-semibold text-[0.94rem] truncate">
                    {pat.pattern_name}
                  </span>
                  <MemoryStateBadge state={pat.memory_state} summary={pat.memory_summary} />
                  {pat.memory_summary && pat.solved > 0 && (
                    <span
                      className="hidden sm:inline text-[0.72rem]"
                      style={{ color: "var(--text-muted)" }}
                    >
                      · {pat.memory_summary}
                    </span>
                  )}
                </div>
                <p
                  data-testid="pattern-counts"
                  className="mt-1 text-[0.78rem] tabular-nums"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {counts(pat)}
                </p>
                {pat.practise_next && (
                  <p data-testid="practise-next" className="mt-1 text-[0.82rem]">
                    {pat.practise_next}
                  </p>
                )}
              </div>

              <div className="flex items-center gap-3 shrink-0">
                <ChevronDown
                  className={`w-4 h-4 transition-transform ${isOpen ? "rotate-180" : ""}`}
                  style={{ color: "var(--text-muted)" }}
                  aria-hidden="true"
                />
              </div>
            </button>

            {/* Expanded Inline Roadmap */}
            {isOpen && (
              <div
                className="px-4 pb-5 pt-3 border-t space-y-5"
                style={{ borderColor: "var(--border-hairline)" }}
              >
                {/* Top Row: Description + Learn CTA */}
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <p
                    className="text-[0.84rem] max-w-xl leading-relaxed"
                    style={{ color: "var(--text-secondary)" }}
                  >
                    {pat.description || "Master the underlying invariant, then verify with cold spaced-repetition recalls."}
                  </p>
                  <button
                    type="button"
                    onClick={() => onLearnPattern(pat.pattern_id, pat.pattern_name)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[0.78rem] font-medium cursor-pointer shrink-0"
                    style={{
                      backgroundColor: "var(--action)",
                      color: "var(--accent-text)",
                    }}
                  >
                    <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
                    Learn Pattern with Coach
                  </button>
                </div>

                <div className="flex items-center gap-3" data-testid="pattern-score">
                  <span className="text-[0.82rem] font-semibold tabular-nums" style={{ color: "var(--text-secondary)" }}>
                    {pat.progress}%
                  </span>
                  <div className="h-1.5 w-full max-w-md rounded-full overflow-hidden" style={{ backgroundColor: "var(--bg-subtle)" }}>
                  <div
                    className="h-full rounded-full transition-all"
                    style={{
                      width: `${Math.min(100, pat.progress)}%`,
                      backgroundColor: pat.mastered
                        ? "var(--status-ok)"
                        : "var(--accent)",
                    }}
                  />
                </div>
                </div>

                {/* Unified 4-Dimension Mastery Breakdown (replaces redundant 8-card stack) */}
                {pat.mastery_breakdown && (
                  <div
                    className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[0.74rem]"
                    aria-label="4-dimension mastery breakdown"
                  >
                    {[
                      {
                        label: "Derivation",
                        val: pat.mastery_breakdown.coverage,
                        max: 40,
                      },
                      {
                        label: "Retention",
                        val: pat.mastery_breakdown.retention,
                        max: 30,
                      },
                      {
                        label: "Pattern recognition",
                        val: pat.mastery_breakdown.recognition,
                        max: 20,
                      },
                      {
                        label: "Concepts",
                        val: pat.mastery_breakdown.concepts,
                        max: 10,
                      },
                    ].map((dim) => (
                      <div
                        key={dim.label}
                        className="px-2.5 py-1.5 rounded-lg border"
                        style={{
                          backgroundColor: "var(--bg-subtle)",
                          borderColor: "var(--border-hairline)",
                        }}
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span style={{ color: "var(--text-secondary)" }}>
                            {dim.label}
                          </span>
                          <span className="font-semibold tabular-nums">
                            {dim.val}/{dim.max}
                          </span>
                        </div>
                        <div
                          className="mt-1 h-1 rounded-full overflow-hidden"
                          style={{ backgroundColor: "var(--bg-surface)" }}
                        >
                          <div
                            className="h-full rounded-full"
                            style={{
                              width: `${Math.round((dim.val / dim.max) * 100)}%`,
                              backgroundColor: "var(--action)",
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Problems List */}
                <div className="space-y-1.5">
                  <h3
                    className="text-[0.76rem] font-semibold uppercase tracking-wider"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Problems ({pat.solved}/{pat.total})
                  </h3>
                  <div
                    className="rounded-lg border divide-y"
                    style={{ borderColor: "var(--border-hairline)" }}
                  >
                    {pat.problems.map((prob) => (
                      <div
                        key={prob.problem_id}
                        data-testid="problem-row"
                        className="px-3 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[0.84rem]"
                        style={{ borderColor: "var(--border-hairline)" }}
                      >
                        <div className="flex flex-wrap items-center gap-2 min-w-0">
                          <span className="font-medium">{prob.title}</span>
                          <MemoryStateBadge
                            state={prob.memory_state}
                            summary={prob.memory_summary}
                          />
                          <MasteryBadge state={prob.mastery_state} earlierSolve={prob.earlier_solve} />
                          <span
                            className="text-[0.72rem] uppercase"
                            style={{ color: "var(--text-muted)" }}
                          >
                            {prob.difficulty}
                          </span>
                          {prob.slice > 0 && (
                            <span
                              className="text-[0.7rem] font-mono px-1.5 py-0.2 rounded"
                              style={{
                                backgroundColor: "var(--bg-subtle)",
                                color: "var(--text-muted)",
                              }}
                            >
                              S{prob.slice}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          {prob.next_review_date && (
                            <span
                              className="text-[0.73rem] tabular-nums"
                              style={{ color: "var(--text-muted)" }}
                            >
                              Next {prob.next_review_date}
                            </span>
                          )}
                          {prob.leetcode_url && (
                            <a
                              href={prob.leetcode_url}
                              target="_blank"
                              rel="noreferrer"
                              aria-label={`Open ${prob.title} on LeetCode`}
                              className="p-1 rounded hover:opacity-75"
                              style={{ color: "var(--text-muted)" }}
                            >
                              <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                            </a>
                          )}
                          <button
                            type="button"
                            aria-label={`${
                              prob.solved ? "Review" : "Practice"
                            } ${prob.title}`}
                            onClick={() =>
                              onPracticeProblem(
                                prob.problem_id,
                                pat.pattern_id,
                                prob.title,
                                prob.solved
                              )
                            }
                            className="px-2.5 py-1 rounded-md border text-[0.76rem] font-medium cursor-pointer"
                            style={{
                              borderColor: "var(--border-strong)",
                              color: "var(--text-primary)",
                            }}
                          >
                            {prob.solved ? "Review" : "Practice"}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Native Key Takeaways & Pitfalls */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <h3
                      className="text-[0.76rem] font-semibold uppercase tracking-wider"
                      style={{ color: "var(--text-muted)" }}
                    >
                      Key Takeaways &amp; Pitfalls
                    </h3>
                    <button
                      type="button"
                      onClick={() =>
                        setAddingFor(addingFor === pat.pattern_id ? null : pat.pattern_id)
                      }
                      className="inline-flex items-center gap-1 text-[0.75rem] font-medium cursor-pointer"
                      style={{ color: "var(--accent)" }}
                    >
                      <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                      Add Takeaway
                    </button>
                  </div>

                  {addingFor === pat.pattern_id && (
                    <div
                      className="p-3 rounded-lg border space-y-2"
                      style={{
                        backgroundColor: "var(--bg-subtle)",
                        borderColor: "var(--border-hairline)",
                      }}
                    >
                      <input
                        type="text"
                        value={takeawayText}
                        onChange={(e) => setTakeawayText(e.target.value)}
                        placeholder="Core invariant or mental model…"
                        className="w-full px-2.5 py-1.5 rounded border text-[0.82rem]"
                        style={{
                          backgroundColor: "var(--bg-surface)",
                          borderColor: "var(--border-hairline)",
                          color: "var(--text-primary)",
                        }}
                      />
                      <input
                        type="text"
                        value={pitfallText}
                        onChange={(e) => setPitfallText(e.target.value)}
                        placeholder="Common pitfall to watch out for (optional)…"
                        className="w-full px-2.5 py-1.5 rounded border text-[0.82rem]"
                        style={{
                          backgroundColor: "var(--bg-surface)",
                          borderColor: "var(--border-hairline)",
                          color: "var(--text-primary)",
                        }}
                      />
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => setAddingFor(null)}
                          className="px-2.5 py-1 text-[0.76rem] cursor-pointer"
                          style={{ color: "var(--text-secondary)" }}
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleSaveTakeaway(pat.pattern_id)}
                          className="px-3 py-1 rounded text-[0.76rem] font-medium cursor-pointer"
                          style={{
                            backgroundColor: "var(--action)",
                            color: "var(--accent-text)",
                          }}
                        >
                          Save
                        </button>
                      </div>
                    </div>
                  )}

                  {pat.takeaways.length === 0 ? (
                    <p
                      className="text-[0.8rem] italic"
                      style={{ color: "var(--text-muted)" }}
                    >
                      No takeaways saved yet. Finish a Coach session or add one above.
                    </p>
                  ) : (
                    <div className="space-y-1.5">
                      {pat.takeaways.map((tk) => (
                        <div
                          key={tk.id}
                          className="px-3 py-2 rounded-lg border flex items-start justify-between gap-3 text-[0.82rem]"
                          style={{
                            backgroundColor: "var(--bg-subtle)",
                            borderColor: "var(--border-hairline)",
                          }}
                        >
                          <div>
                            <p className="font-medium">{tk.takeaway}</p>
                            {tk.pitfall && (
                              <p
                                className="text-[0.77rem] mt-0.5"
                                style={{ color: "var(--status-warn)" }}
                              >
                                Pitfall: {tk.pitfall}
                              </p>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() => void onDeleteTakeaway(pat.pattern_id, tk.id)}
                            aria-label="Delete takeaway"
                            className="p-1 opacity-60 hover:opacity-100 cursor-pointer"
                            style={{ color: "var(--text-muted)" }}
                          >
                            <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}
