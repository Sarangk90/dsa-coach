import { useState } from "react";
import { Calendar } from "lucide-react";
import type {
  CurriculumSource,
  DashboardSummary,
  MatrixResponse,
  PatternRoadmap,
  ProgressSubTab,
  ReviewItem,
  ScheduleResponse,
} from "../../api/types";
import { MatrixTab } from "./MatrixTab";
import { PatternsTab } from "./PatternsTab";
import { UpNextTab } from "./UpNextTab";

interface ProgressViewProps {
  subTab: ProgressSubTab;
  onChangeSubTab: (tab: ProgressSubTab) => void;
  source: CurriculumSource;
  onChangeSource: (src: CurriculumSource) => void;
  dashboard: DashboardSummary | undefined;
  schedule: ScheduleResponse | undefined;
  patterns: PatternRoadmap[];
  matrix: MatrixResponse | undefined;
  onUpdateInterviewDate: (isoDate: string | null) => Promise<void>;
  onStartReview: (item: ReviewItem, blind: boolean) => void;
  onStartQuest: (questId: string, patternId: string, title: string, blind?: boolean) => void;
  onLearnPattern: (patternId: string, patternName: string) => void;
  onReschedule: (questId: string, days: number) => Promise<void>;
  onAddTakeaway: (patternId: string, takeaway: string, pitfall?: string) => Promise<void>;
  onDeleteTakeaway: (patternId: string, takeawayId: string) => Promise<void>;
  onDrillRecorded?: () => void;
  onNotify: (msg: string, tone?: "info" | "success" | "error") => void;
}

export function ProgressView({
  subTab,
  onChangeSubTab,
  source,
  onChangeSource,
  dashboard,
  schedule,
  patterns,
  matrix,
  onUpdateInterviewDate,
  onStartReview,
  onStartQuest,
  onLearnPattern,
  onReschedule,
  onAddTakeaway,
  onDeleteTakeaway,
  onDrillRecorded,
  onNotify,
}: ProgressViewProps) {
  const [editingDate, setEditingDate] = useState(false);
  const [dateDraft, setDateDraft] = useState(dashboard?.profile.interview_date || "");

  const saveInterviewDate = async () => {
    await onUpdateInterviewDate(dateDraft.trim() || null);
    setEditingDate(false);
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto scroll-contain px-4 sm:px-8 py-6">
      <div className="mx-auto w-full max-w-[980px] space-y-6">
        {/* Compact Stat Strip + Source Lens + Interview Date */}
        <section
          className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <div className="flex flex-wrap items-baseline gap-x-6 gap-y-2">
            <div data-testid="fresh-today-stat">
              <span
                className="text-[1.4rem] font-semibold tabular-nums"
                style={{ color: "var(--accent)" }}
              >
                {dashboard?.stats.readiness_score ?? 0}%
              </span>
              <span className="text-[0.82rem] ml-1.5" style={{ color: "var(--text-muted)" }}>
                Fresh Today
              </span>
            </div>
            <div data-testid="ever-learned-stat">
              <span className="text-[1.1rem] font-semibold tabular-nums">
                {dashboard?.stats.completed ?? 0}
              </span>
              <span className="text-[0.84rem] tabular-nums" style={{ color: "var(--text-muted)" }}>
                /{dashboard?.stats.total_problems ?? 0} Ever Learned
              </span>
            </div>
            {typeof dashboard?.stats.avg_stability_days === "number" &&
              dashboard.stats.avg_stability_days > 0 && (
                <div
                  className="text-[0.84rem] tabular-nums"
                  style={{ color: "var(--text-secondary)" }}
                  title="Average memory stability across solved problems"
                >
                  <strong>~{Math.round(dashboard.stats.avg_stability_days)}d</strong> avg memory
                </div>
              )}
            <div className="text-[0.84rem] tabular-nums" style={{ color: "var(--text-secondary)" }}>
              <strong>{dashboard?.stats.streak_days ?? 0}d</strong> streak
            </div>
            <div className="text-[0.86rem]">
              {editingDate ? (
                <span className="inline-flex items-center gap-1.5">
                  <input
                    type="date"
                    aria-label="Interview date"
                    value={dateDraft}
                    onChange={(e) => setDateDraft(e.target.value)}
                    className="px-2 py-0.5 rounded border text-[0.78rem]"
                    style={{
                      backgroundColor: "var(--bg-surface)",
                      borderColor: "var(--border-strong)",
                      color: "var(--text-primary)",
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => void saveInterviewDate()}
                    className="px-2 py-0.5 rounded text-[0.74rem] font-medium cursor-pointer"
                    style={{
                      backgroundColor: "var(--accent)",
                      color: "var(--accent-text)",
                    }}
                  >
                    Save
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingDate(false)}
                    className="text-[0.74rem] cursor-pointer"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Cancel
                  </button>
                </span>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setDateDraft(dashboard?.profile.interview_date || "");
                    setEditingDate(true);
                  }}
                  className="inline-flex items-center gap-1.5 cursor-pointer hover:underline"
                  style={{ color: "var(--text-secondary)" }}
                >
                  <Calendar className="w-3.5 h-3.5" aria-hidden="true" />
                  {dashboard?.profile.days_to_interview !== null &&
                  dashboard?.profile.days_to_interview !== undefined
                    ? `${dashboard.profile.days_to_interview}d to interview`
                    : "Set interview date"}
                </button>
              )}
            </div>
          </div>

          <select
            aria-label="Curriculum track"
            value={source}
            onChange={(e) => onChangeSource(e.target.value as CurriculumSource)}
            className="px-2.5 py-1 rounded-md border text-[0.78rem] font-medium"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-hairline)",
              color: "var(--text-primary)",
            }}
          >
            <option value="fast_track">Fast Track</option>
            <option value="neetcode_150">NeetCode 150</option>
            <option value="all">All Problems</option>
          </select>
        </section>

        {/* Quiet Underline Sub-Tabs */}
        <div
          role="tablist"
          aria-label="Progress sections"
          className="flex items-center gap-6 border-b"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          {(
            [
              { key: "up_next", label: "Overview" },
              { key: "patterns", label: "Patterns" },
              { key: "matrix", label: "Matrix" },
            ] as const
          ).map((tab) => {
            const active = subTab === tab.key;
            return (
              <button
                key={tab.key}
                role="tab"
                type="button"
                aria-selected={active}
                onClick={() => onChangeSubTab(tab.key)}
                className="pb-2.5 text-[0.86rem] font-medium -mb-px border-b-2 transition-colors cursor-pointer"
                style={{
                  borderColor: active ? "var(--accent)" : "transparent",
                  color: active ? "var(--text-primary)" : "var(--text-muted)",
                }}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {/* Active Sub-Tab Body */}
        {subTab === "up_next" && dashboard && (
          <UpNextTab
            dashboard={dashboard}
            schedule={schedule}
            source={source}
            onStartReview={onStartReview}
            onStartQuest={onStartQuest}
            onReschedule={onReschedule}
            onDrillRecorded={onDrillRecorded}
            onNotify={onNotify}
          />
        )}

        {subTab === "patterns" && (
          <PatternsTab
            patterns={patterns}
            onLearnPattern={onLearnPattern}
            onPracticeProblem={onStartQuest}
            onAddTakeaway={onAddTakeaway}
            onDeleteTakeaway={onDeleteTakeaway}
          />
        )}

        {subTab === "matrix" && (
          <MatrixTab matrix={matrix} onPracticeProblem={onStartQuest} />
        )}
      </div>
    </div>
  );
}
