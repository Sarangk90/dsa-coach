import { useState } from "react";
import { CalendarClock, CheckCircle2, EyeOff, Play, Sparkles, XCircle } from "lucide-react";
import { api } from "../../api/client";
import type {
  DashboardSummary,
  PatternDrillItem,
  ReviewItem,
  ScheduleResponse,
} from "../../api/types";
import { MasteryBadge } from "./MasteryBadge";

interface UpNextTabProps {
  dashboard: DashboardSummary;
  schedule: ScheduleResponse | undefined;
  onStartReview: (item: ReviewItem, blind: boolean) => void;
  onStartQuest: (questId: string, patternId: string, title: string, blind?: boolean) => void;
  onReschedule: (questId: string, days: number) => Promise<void>;
  onNotify: (msg: string, tone?: "info" | "success" | "error") => void;
}

const dayFormatter = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  month: "short",
  day: "numeric",
});

function formatDayLabel(isoDate: string, isToday: boolean): string {
  if (isToday) return "Today";
  try {
    return dayFormatter.format(new Date(`${isoDate}T12:00:00`));
  } catch {
    return isoDate;
  }
}

export function UpNextTab({
  dashboard,
  schedule,
  onStartReview,
  onStartQuest,
  onReschedule,
  onNotify,
}: UpNextTabProps) {
  const [drillOpen, setDrillOpen] = useState(false);
  const [drillLoading, setDrillLoading] = useState(false);
  const [drillItems, setDrillItems] = useState<PatternDrillItem[]>([]);
  const [drillIdx, setDrillIdx] = useState(0);
  const [selectedChoice, setSelectedChoice] = useState<string | null>(null);
  const [drillScore, setDrillScore] = useState(0);

  const startPatternDrill = async () => {
    setDrillOpen(true);
    setDrillLoading(true);
    setDrillIdx(0);
    setSelectedChoice(null);
    setDrillScore(0);
    try {
      const res = await api.getPatternDrill(5);
      setDrillItems(res.items);
    } catch (err) {
      onNotify(
        err instanceof Error ? err.message : "Could not load pattern drill",
        "error"
      );
      setDrillOpen(false);
    } finally {
      setDrillLoading(false);
    }
  };

  const todayBatch = dashboard.review_batch.today;
  const overflowCount = dashboard.review_batch.overflow_count;

  const activeDrill = drillItems[drillIdx];

  return (
    <div className="space-y-8">
      {/* Today's Action Card */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[1rem] font-semibold tracking-[-0.01em]">
              Today&apos;s Focus
            </h2>
            <p className="text-[0.82rem]" style={{ color: "var(--text-secondary)" }}>
              Capped at {dashboard.review_batch.cap} reviews per day to keep retention sharp without burnout.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={startPatternDrill}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-[0.8rem] font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--bg-surface)",
                borderColor: "var(--border-strong)",
                color: "var(--text-primary)",
              }}
            >
              <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
              3-min Pattern Drill
            </button>

            {todayBatch.length > 0 && (
              <button
                type="button"
                onClick={() => onStartReview(todayBatch[0], true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[0.8rem] font-medium cursor-pointer"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-text)",
                }}
              >
                <EyeOff className="w-3.5 h-3.5" aria-hidden="true" />
                Start Blind Review ({todayBatch.length})
              </button>
            )}
          </div>
        </div>

        {/* Inline 3-Minute Pattern Recognition Drill */}
        {drillOpen && (
          <div
            className="rounded-xl border p-5 space-y-4"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--accent)",
              boxShadow: "var(--shadow-subtle)",
            }}
          >
            <div className="flex items-center justify-between">
              <span
                className="text-[0.74rem] font-semibold uppercase tracking-wider"
                style={{ color: "var(--accent)" }}
              >
                Pattern Recognition Drill ·{" "}
                {drillItems.length > 0
                  ? `${Math.min(drillIdx + 1, drillItems.length)}/${drillItems.length}`
                  : "Loading…"}
              </span>
              <button
                type="button"
                onClick={() => setDrillOpen(false)}
                className="text-[0.76rem] cursor-pointer"
                style={{ color: "var(--text-muted)" }}
              >
                Close
              </button>
            </div>

            {drillLoading ? (
              <p className="text-[0.86rem]" style={{ color: "var(--text-muted)" }}>
                Preparing unlabeled problem snippets…
              </p>
            ) : !activeDrill ? (
              <div className="space-y-2">
                <p className="text-[0.95rem] font-semibold">
                  Drill complete — {drillScore}/{drillItems.length} recognized cold.
                </p>
                <button
                  type="button"
                  onClick={startPatternDrill}
                  className="px-3 py-1.5 rounded-md text-[0.8rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--accent)",
                    color: "var(--accent-text)",
                  }}
                >
                  Run Another Set
                </button>
              </div>
            ) : (
              <div className="space-y-3">
                <div>
                  <h3 className="text-[0.96rem] font-semibold">{activeDrill.title}</h3>
                  <p
                    className="text-[0.86rem] mt-1 leading-relaxed"
                    style={{ color: "var(--text-secondary)" }}
                  >
                    {activeDrill.prompt_snippet}
                  </p>
                  {activeDrill.constraints && (
                    <p
                      className="text-[0.76rem] font-mono mt-1.5"
                      style={{ color: "var(--text-muted)" }}
                    >
                      Constraints: {activeDrill.constraints}
                    </p>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {activeDrill.choices.map((ch) => {
                    const isPicked = selectedChoice === ch.pattern_id;
                    const isCorrect = ch.pattern_id === activeDrill.correct_pattern_id;
                    const showResult = selectedChoice !== null;
                    let borderColor = "var(--border-hairline)";
                    let bg = "var(--bg-subtle)";
                    if (showResult && isCorrect) {
                      borderColor = "var(--status-ok)";
                      bg = "var(--status-ok-bg)";
                    } else if (showResult && isPicked && !isCorrect) {
                      borderColor = "var(--status-danger)";
                      bg = "var(--status-danger-bg)";
                    }
                    return (
                      <button
                        key={ch.pattern_id}
                        type="button"
                        disabled={showResult}
                        onClick={() => {
                          setSelectedChoice(ch.pattern_id);
                          if (isCorrect) setDrillScore((s) => s + 1);
                        }}
                        className="px-3 py-2 rounded-lg border text-left text-[0.83rem] font-medium flex items-center justify-between cursor-pointer disabled:cursor-default"
                        style={{ backgroundColor: bg, borderColor }}
                      >
                        <span>{ch.pattern_name}</span>
                        {showResult && isCorrect && (
                          <CheckCircle2
                            className="w-4 h-4"
                            style={{ color: "var(--status-ok)" }}
                            aria-hidden="true"
                          />
                        )}
                        {showResult && isPicked && !isCorrect && (
                          <XCircle
                            className="w-4 h-4"
                            style={{ color: "var(--status-danger)" }}
                            aria-hidden="true"
                          />
                        )}
                      </button>
                    );
                  })}
                </div>

                {selectedChoice && (
                  <div
                    className="p-3 rounded-lg border text-[0.82rem] flex flex-wrap items-center justify-between gap-2"
                    style={{
                      backgroundColor: "var(--bg-subtle)",
                      borderColor: "var(--border-hairline)",
                    }}
                  >
                    <p style={{ color: "var(--text-secondary)" }}>
                      {activeDrill.signal_explanation}
                    </p>
                    <div className="flex items-center gap-2 shrink-0">
                      {selectedChoice !== activeDrill.correct_pattern_id && (
                        <button
                          type="button"
                          onClick={() => {
                            setDrillOpen(false);
                            onStartQuest(
                              activeDrill.quest_id,
                              activeDrill.correct_pattern_id,
                              activeDrill.title,
                              true
                            );
                          }}
                          className="px-2.5 py-1 rounded-md border text-[0.76rem] font-medium cursor-pointer"
                          style={{
                            borderColor: "var(--border-strong)",
                            color: "var(--text-primary)",
                            backgroundColor: "var(--bg-surface)",
                          }}
                        >
                          Practice Blind →
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedChoice(null);
                          setDrillIdx((i) => i + 1);
                        }}
                        className="px-3 py-1 rounded-md text-[0.78rem] font-medium cursor-pointer"
                        style={{
                          backgroundColor: "var(--accent)",
                          color: "var(--accent-text)",
                        }}
                      >
                        Next →
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {/* Today's review list OR recommended next new problem */}
        {todayBatch.length > 0 ? (
          <div
            className="rounded-xl border divide-y"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-hairline)",
            }}
          >
            {todayBatch.map((item) => (
              <div
                key={item.quest_id}
                className="px-4 py-3 flex flex-wrap items-center justify-between gap-3"
                style={{ borderColor: "var(--border-hairline)" }}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-[0.9rem]">{item.title}</span>
                    <MasteryBadge state={item.mastery_state} />
                    {item.days_overdue > 0 && (
                      <span
                        className="text-[0.72rem] tabular-nums font-medium"
                        style={{ color: "var(--status-danger)" }}
                      >
                        {item.days_overdue}d overdue
                      </span>
                    )}
                  </div>
                  <div
                    className="text-[0.78rem] mt-0.5"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {item.pattern_name} · {item.difficulty}
                    {item.slice > 0 ? ` · Slice ${item.slice}` : ""}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void onReschedule(item.quest_id, 2)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[0.76rem] cursor-pointer"
                    style={{
                      borderColor: "var(--border-hairline)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    <CalendarClock className="w-3.5 h-3.5" aria-hidden="true" />
                    +2d
                  </button>
                  <button
                    type="button"
                    onClick={() => onStartReview(item, true)}
                    className="inline-flex items-center gap-1 px-3 py-1 rounded-md text-[0.78rem] font-medium cursor-pointer"
                    style={{
                      backgroundColor: "var(--accent-soft)",
                      color: "var(--accent)",
                    }}
                  >
                    <Play className="w-3 h-3" aria-hidden="true" />
                    Review
                  </button>
                </div>
              </div>
            ))}
            {overflowCount > 0 && (
              <div
                className="px-4 py-2.5 text-[0.78rem]"
                style={{
                  backgroundColor: "var(--bg-subtle)",
                  color: "var(--text-secondary)",
                }}
              >
                +{overflowCount} additional due reviews automatically distributed across upcoming days below.
              </div>
            )}
          </div>
        ) : dashboard.next_up ? (
          <div
            className="rounded-xl border px-4 py-4 flex flex-wrap items-center justify-between gap-4"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-hairline)",
            }}
          >
            <div>
              <div
                className="text-[0.73rem] font-medium uppercase tracking-wider"
                style={{ color: "var(--status-ok)" }}
              >
                All caught up on reviews · Next recommended
              </div>
              <div className="text-[0.96rem] font-semibold mt-0.5">
                {dashboard.next_up.title}
              </div>
              <div className="text-[0.8rem] mt-0.5" style={{ color: "var(--text-secondary)" }}>
                {dashboard.next_up.pattern_name} · {dashboard.next_up.reason}
              </div>
            </div>
            <button
              type="button"
              onClick={() =>
                onStartQuest(
                  dashboard.next_up!.quest_id,
                  dashboard.next_up!.pattern_id,
                  dashboard.next_up!.title,
                  dashboard.next_up!.blind_recommended
                )
              }
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-[0.82rem] font-medium cursor-pointer"
              style={{
                backgroundColor: "var(--accent)",
                color: "var(--accent-text)",
              }}
            >
              <Play className="w-3.5 h-3.5" aria-hidden="true" />
              Practice with Coach
            </button>
          </div>
        ) : null}
      </section>

      {/* Upcoming 7-Day Schedule */}
      <section className="space-y-3">
        <h2 className="text-[1rem] font-semibold tracking-[-0.01em]">
          Next 7 Days
        </h2>
        <div
          className="rounded-xl border divide-y"
          style={{
            backgroundColor: "var(--bg-surface)",
            borderColor: "var(--border-hairline)",
          }}
        >
          {(schedule?.days || []).map((day) => (
            <div
              key={day.date}
              className="px-4 py-3 flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-4"
              style={{ borderColor: "var(--border-hairline)" }}
            >
              <div className="w-28 shrink-0">
                <span
                  className="text-[0.82rem] font-semibold tabular-nums"
                  style={{
                    color: day.is_today
                      ? "var(--accent)"
                      : "var(--text-secondary)",
                  }}
                >
                  {formatDayLabel(day.date, day.is_today)}
                </span>
              </div>
              <div className="flex-1 flex flex-wrap gap-1.5">
                {day.items.length === 0 ? (
                  <span
                    className="text-[0.8rem]"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Open for new pattern learning
                  </span>
                ) : (
                  day.items.map((item) => (
                    <button
                      key={`${day.date}-${item.quest_id}`}
                      type="button"
                      onClick={() => onStartReview(item, true)}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[0.78rem] cursor-pointer transition-colors"
                      style={{
                        backgroundColor: item.deferred
                          ? "var(--status-warn-bg)"
                          : "var(--bg-subtle)",
                        borderColor: "var(--border-hairline)",
                        color: "var(--text-primary)",
                      }}
                    >
                      <span>{item.title}</span>
                      {item.deferred && (
                        <span
                          className="text-[0.68rem] font-medium"
                          style={{ color: "var(--status-warn)" }}
                        >
                          deferred
                        </span>
                      )}
                    </button>
                  ))
                )}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
