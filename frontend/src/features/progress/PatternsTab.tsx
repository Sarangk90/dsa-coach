import { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Check,
  ChevronDown,
  ExternalLink,
  Plus,
  Trash2,
} from "lucide-react";
import type { PatternRoadmap } from "../../api/types";
import { MasteryBadge } from "./MasteryBadge";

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
                  <span
                    className="text-[0.75rem] tabular-nums"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {pat.solved}/{pat.total}
                  </span>
                  {pat.cold_verified > 0 && (
                    <span
                      className="text-[0.71rem] font-medium px-1.5 py-0.5 rounded tabular-nums"
                      style={{
                        backgroundColor: "var(--status-ok-bg)",
                        color: "var(--status-ok)",
                      }}
                    >
                      {pat.cold_verified} cold
                    </span>
                  )}
                  {pat.overdue_count > 0 && (
                    <span
                      className="text-[0.71rem] font-medium px-1.5 py-0.5 rounded tabular-nums"
                      style={{
                        backgroundColor: "var(--status-danger-bg)",
                        color: "var(--status-danger)",
                      }}
                    >
                      {pat.overdue_count} overdue
                    </span>
                  )}
                </div>
                <div className="mt-2 h-1.5 w-full max-w-md rounded-full overflow-hidden" style={{ backgroundColor: "var(--bg-subtle)" }}>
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

              <div className="flex items-center gap-3 shrink-0">
                <span className="text-[0.82rem] font-semibold tabular-nums" style={{ color: "var(--text-secondary)" }}>
                  {pat.progress}%
                </span>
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
                      backgroundColor: "var(--accent)",
                      color: "var(--accent-text)",
                    }}
                  >
                    <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
                    Learn Pattern with Coach
                  </button>
                </div>

                {/* 4-Dimension Mastery Breakdown */}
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
                        label: "Blind Signal",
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
                              backgroundColor: "var(--accent)",
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* 4-Stage Mastery Ladder */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  {pat.ladder.stages.map((st) => (
                    <div
                      key={st.key}
                      className="px-3 py-2 rounded-lg border"
                      style={{
                        backgroundColor: st.completed
                          ? "var(--status-ok-bg)"
                          : "var(--bg-subtle)",
                        borderColor: st.completed
                          ? "var(--status-ok)"
                          : "var(--border-hairline)",
                      }}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span
                          className="text-[0.74rem] font-semibold"
                          style={{
                            color: st.completed
                              ? "var(--status-ok)"
                              : "var(--text-primary)",
                          }}
                        >
                          {st.stage}. {st.label}
                        </span>
                        {st.completed && (
                          <Check
                            className="w-3.5 h-3.5"
                            style={{ color: "var(--status-ok)" }}
                            aria-hidden="true"
                          />
                        )}
                      </div>
                      <div
                        className="text-[0.72rem] mt-0.5 tabular-nums"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        {st.detail}
                      </div>
                    </div>
                  ))}
                </div>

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
                        className="px-3 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[0.84rem]"
                        style={{ borderColor: "var(--border-hairline)" }}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="font-medium truncate">{prob.title}</span>
                          <MasteryBadge state={prob.mastery_state} />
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
                              prob.mastery_state === "not_started" ? "Practice" : "Review"
                            } ${prob.title}`}
                            onClick={() =>
                              onPracticeProblem(
                                prob.problem_id,
                                pat.pattern_id,
                                prob.title,
                                prob.mastery_state !== "not_started"
                              )
                            }
                            className="px-2.5 py-1 rounded-md border text-[0.76rem] font-medium cursor-pointer"
                            style={{
                              borderColor: "var(--border-strong)",
                              color: "var(--text-primary)",
                            }}
                          >
                            {prob.mastery_state === "not_started" ? "Practice" : "Review"}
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
                            backgroundColor: "var(--accent)",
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
