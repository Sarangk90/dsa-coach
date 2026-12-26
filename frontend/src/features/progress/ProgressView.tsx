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
import { ExplainedLabel } from "./MasteryBadge";
import { MatrixTab } from "./MatrixTab";
import { PatternsTab } from "./PatternsTab";
import { UpNextTab } from "./UpNextTab";

const NOTE_KEY = "earlier-solves-note";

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
  onStartReview: (item: ReviewItem, blind: boolean, batch?: boolean) => void;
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

  const [noteRead, setNoteRead] = useState(() => {
    try {
      return localStorage.getItem(NOTE_KEY) === "read";
    } catch {
      return false;
    }
  });
  const dismissNote = () => {
    setNoteRead(true);
    try {
      localStorage.setItem(NOTE_KEY, "read");
    } catch {}
  };

  const explained = dashboard?.stats.explained_count ?? null;
  const alone = dashboard?.stats.alone_after_help ?? 0;

  const days = dashboard?.profile.days_to_interview;
  const dateLabel =
    days == null
      ? "Set interview date"
      : days < 0
        ? "Date passed · Update"
        : days === 0
          ? "Interview today"
          : days === 1
            ? "Interview tomorrow"
            : days + " days to interview";

  const saveInterviewDate = async () => {
    await onUpdateInterviewDate(dateDraft.trim() || null);
    setEditingDate(false);
  };

  return (
    <div className="flex-1 min-h-0 overflow-y-auto scroll-contain px-4 sm:px-8 py-6">
      <div className="mx-auto w-full max-w-[980px] space-y-6">
        <section className="studio-overview">
          <div className="flex items-center gap-4 flex-wrap justify-between">
            <h1 className="studio-title">Your progress</h1>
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
          </div>
          <div className="studio-stats">
            <div data-testid="ever-learned-stat">
              <strong>{dashboard?.stats.total_solved ?? "—"}</strong>
              Problems solved
            </div>
            <div>
              <strong>{dashboard?.stats.coded_count ?? "—"}</strong>
              Coded on your own
            </div>
            {explained != null && (
              <div data-testid="explained-stat">
                <strong>{explained}</strong>
                Explained
              </div>
            )}
            <div data-testid="fresh-today-stat">
              <strong>
                {dashboard?.stats.readiness_score != null
                  ? dashboard.stats.readiness_score + "%"
                  : "—"}
              </strong>
              Estimated recall
            </div>
          </div>
          {dashboard && (
            <p data-testid="track-stat" className="text-sm text-[var(--text-secondary)]">
              {dashboard.stats.completed} of {dashboard.stats.total_problems} in{" "}
              {source === "all" ? "all tracks" : "this track"}
            </p>
          )}
          {alone > 0 && (
            <p data-testid="alone-after-help" className="text-sm">
              {alone === 1
                ? "1 problem that you learned with the coach, you now do alone."
                : `${alone} problems that you learned with the coach, you now do alone.`}
            </p>
          )}
          {!!dashboard?.stats.earlier_solves && !noteRead && (
            <p className="studio-note">
              <span>
                Your {dashboard.stats.earlier_solves} earlier solves are kept. Each one moves up
                when you {explained != null ? "explain it or code it" : "code it"} again on your own.
              </span>
              <button type="button" onClick={dismissNote}>
                OK
              </button>
            </p>
          )}
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-[var(--text-secondary)]">
            {!!dashboard?.stats.avg_stability_days && (
              <span>
                Average memory stability · {Math.round(dashboard.stats.avg_stability_days)} days
              </span>
            )}
            {!!dashboard?.stats.streak_days && (
              <span>{dashboard.stats.streak_days}-day streak</span>
            )}
            <div className="text-[0.86rem]">
              {editingDate ? (
                <span className="inline-flex flex-wrap items-center gap-1.5">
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
                      backgroundColor: "var(--action)",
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
                  {dateLabel}
                </button>
              )}
            </div>
          </div>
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
        <ExplainedLabel.Provider value={explained != null}>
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

        {subTab === "matrix" && <MatrixTab matrix={matrix} onPracticeProblem={onStartQuest} />}
        </ExplainedLabel.Provider>
      </div>
    </div>
  );
}
