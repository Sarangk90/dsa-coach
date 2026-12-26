import { useState } from "react";
import { CalendarClock, EyeOff, Play, Sparkles } from "lucide-react";
import type {
  CurriculumSource,
  DashboardSummary,
  MemoryState,
  ReviewItem,
  ScheduleResponse,
} from "../../api/types";
import { MasteryBadge } from "./MasteryBadge";
import { PatternDrillCard } from "./PatternDrillCard";

interface UpNextTabProps {
  dashboard: DashboardSummary;
  schedule: ScheduleResponse | undefined;
  source: CurriculumSource;
  onStartReview: (item: ReviewItem, blind: boolean, batch?: boolean) => void;
  onStartQuest: (questId: string, patternId: string, title: string, blind?: boolean) => void;
  onReschedule: (questId: string, days: number) => Promise<void>;
  onDrillRecorded?: () => void;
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

function MemoryPill({ state }: { state?: MemoryState }) {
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
      className="text-[0.69rem] font-medium px-1.5 py-0.5 rounded"
      style={{ backgroundColor: cfg.bg, color: cfg.color }}
    >
      {cfg.label}
    </span>
  );
}

export function UpNextTab({
  dashboard,
  schedule,
  source,
  onStartReview,
  onStartQuest,
  onReschedule,
  onDrillRecorded,
  onNotify,
}: UpNextTabProps) {
  const [drillOpen, setDrillOpen] = useState(false);

  const plan = dashboard.smart_review_plan;
  const displayBatch = plan && plan.items.length > 0 ? plan.items : dashboard.review_batch.today;
  const mem = dashboard.stats.memory_health || { fresh: 0, fading: 0, rusty: 0 };
  const memTotal = mem.fresh + mem.fading + mem.rusty;

  const focusHeading = dashboard.warmup_closed
    ? "Done for today"
    : plan?.mode === "rusty_pattern" && plan.pattern_name
      ? `Pattern Refresh · ${plan.pattern_name}`
      : plan?.mode === "yesterday"
        ? `Recent Consolidation (${plan.time_phrase || "yesterday"})`
        : "Today's Focus";

  const focusSubtext = dashboard.warmup_closed
    ? (dashboard.profile.days_to_interview ?? 0) > 0 &&
      (dashboard.profile.days_to_interview ?? 0) < 7
      ? "Try a timed mock or a targeted review."
      : "Choose what to practice next."
    : plan?.mode === "rusty_pattern"
      ? "These questions use the same pattern. Try recalling each approach first."
      : `Start with a short recall before moving on to something new.`;

  return (
    <div className="space-y-8">
      {/* Memory Health Bar & Proof That Learning Is Sticking */}
      {memTotal > 0 && (
        <section
          data-testid="memory-health-bar"
          className="rounded-xl border p-4 space-y-3"
          style={{
            backgroundColor: "var(--bg-surface)",
            borderColor: "var(--border-hairline)",
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[0.94rem] font-semibold tracking-[-0.01em]">Memory Health</h2>
              <p className="text-[0.78rem]" style={{ color: "var(--text-secondary)" }}>
                How well you may remember the {memTotal} problems you’ve practiced.
              </p>
            </div>
            <div
              className="flex flex-wrap items-center gap-3 text-[0.78rem] tabular-nums"
              style={{ color: "var(--text-secondary)" }}
            >
              {typeof dashboard.stats.weekly_reps === "number" && (
                <span>
                  <strong style={{ color: "var(--text-primary)" }}>
                    {dashboard.stats.weekly_reps}
                  </strong>{" "}
                  reps in the last seven days
                </span>
              )}
              {typeof dashboard.stats.cold_recall_rate === "number" && (
                <span>
                  <strong style={{ color: "var(--status-ok)" }}>
                    {dashboard.stats.cold_recall_rate}%
                  </strong>{" "}
                  cold recall across all tracks
                </span>
              )}
            </div>
          </div>

          <div
            className="h-2.5 w-full rounded-full overflow-hidden flex"
            style={{ backgroundColor: "var(--bg-subtle)" }}
            aria-label="Memory health distribution"
          >
            {mem.fresh > 0 && (
              <div
                style={{
                  width: `${(mem.fresh / memTotal) * 100}%`,
                  backgroundColor: "var(--status-ok)",
                }}
                title={`${mem.fresh} Fresh`}
              />
            )}
            {mem.fading > 0 && (
              <div
                style={{
                  width: `${(mem.fading / memTotal) * 100}%`,
                  backgroundColor: "var(--status-warn)",
                }}
                title={`${mem.fading} Fading`}
              />
            )}
            {mem.rusty > 0 && (
              <div
                style={{
                  width: `${(mem.rusty / memTotal) * 100}%`,
                  backgroundColor: "var(--status-danger)",
                }}
                title={`${mem.rusty} Needs a refresh`}
              />
            )}
          </div>

          <div className="flex flex-wrap items-center gap-4 text-[0.78rem] tabular-nums">
            <span className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: "var(--status-ok)" }}
              />
              <strong>{mem.fresh}</strong> Fresh{" "}
              <span style={{ color: "var(--text-muted)" }}>(likely to recall)</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: "var(--status-warn)" }}
              />
              <strong>{mem.fading}</strong> Fading{" "}
              <span style={{ color: "var(--text-muted)" }}>(review soon)</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: "var(--status-danger)" }}
              />
              <strong>{mem.rusty}</strong> Needs a refresh{" "}
              <span style={{ color: "var(--text-muted)" }}>(revisit the idea)</span>
            </span>
          </div>
        </section>
      )}

      <details className="text-sm">
        <summary>Practice details</summary>
        <p>Average stability · {dashboard.stats.avg_stability_days ?? "—"} days</p>
        <p>
          Blind recall this week ·{" "}
          {dashboard.stats.cold_recall_rate == null
            ? "No tracked attempts"
            : dashboard.stats.cold_recall_rate + "%"}
        </p>
        <p>Days since practice · {dashboard.stats.days_since_last_practice ?? "—"}</p>
        <p>Interview · {dashboard.profile.interview_date || "Not set"}</p>
      </details>
      {dashboard.warmup_closed && dashboard.extra_review && (
        <button
          className="studio-primary"
          onClick={() => onStartReview(dashboard.extra_review!, true)}
        >
          More reviews ({dashboard.review_batch.all_due_count} due)
        </button>
      )}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-[1rem] font-semibold tracking-[-0.01em]">{focusHeading}</h2>
            <p className="text-[0.82rem]" style={{ color: "var(--text-secondary)" }}>
              {focusSubtext}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setDrillOpen(true)}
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

            {displayBatch.length > 0 && (
              <button
                type="button"
                onClick={() => onStartReview(displayBatch[0], true, true)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[0.8rem] font-medium cursor-pointer"
                style={{
                  backgroundColor: "var(--action)",
                  color: "var(--accent-text)",
                }}
              >
                <EyeOff className="w-3.5 h-3.5" aria-hidden="true" />
                Start Blind Review ({displayBatch.length})
              </button>
            )}
          </div>
        </div>

        {/* Shared Instant Pattern Recognition Drill */}
        {drillOpen && (
          <PatternDrillCard
            source={source}
            onClose={() => setDrillOpen(false)}
            onPracticeBlind={(qid, pid, title) => onStartQuest(qid, pid, title, true)}
            onRecorded={onDrillRecorded}
            onNotify={onNotify}
          />
        )}

        {/* Today's review list OR recommended next new problem */}
        {displayBatch.length > 0 ? (
          <div
            className="rounded-xl border divide-y"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-hairline)",
            }}
          >
            {displayBatch.map((item) => (
              <div
                key={item.quest_id}
                className="px-4 py-3 flex flex-wrap items-center justify-between gap-3"
                style={{ borderColor: "var(--border-hairline)" }}
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-[0.9rem]">{item.title}</span>
                    <MemoryPill state={item.memory_state} />
                    <MasteryBadge state={item.mastery_state} earlierSolve={item.earlier_solve} />
                  </div>
                  <div className="text-[0.78rem] mt-0.5" style={{ color: "var(--text-muted)" }}>
                    {item.pattern_name} · {item.difficulty}
                    {item.memory_summary ? ` · ${item.memory_summary}` : ""}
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
              <div className="text-[0.96rem] font-semibold mt-0.5">{dashboard.next_up.title}</div>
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
                backgroundColor: "var(--action)",
                color: "var(--accent-text)",
              }}
            >
              <Play className="w-3.5 h-3.5" aria-hidden="true" />
              Practice with Coach
            </button>
          </div>
        ) : null}
      </section>

      {/* Upcoming 7-Day Decay Forecast */}
      <section className="space-y-3">
        <h2 className="text-[1rem] font-semibold tracking-[-0.01em]">
          7-Day Decay Forecast{" "}
          {schedule?.unplaced_overflow_count
            ? " · " + schedule.unplaced_overflow_count + " more beyond this preview"
            : ""}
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
                    color: day.is_today ? "var(--accent)" : "var(--text-secondary)",
                  }}
                >
                  {formatDayLabel(day.date, day.is_today)}
                </span>
              </div>
              <div className="flex-1 flex flex-wrap gap-1.5">
                {day.items.length === 0 ? (
                  <span className="text-[0.8rem]" style={{ color: "var(--text-muted)" }}>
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
                          queued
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
