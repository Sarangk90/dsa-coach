import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUp,
  BookmarkCheck,
  CheckCircle2,
  Clock,
  Flame,
  Play,
  Square,
  Zap,
} from "lucide-react";
import type {
  BriefingResponse,
  ChatMessage,
  DashboardSummary,
  ReviewItem,
  RunSolutionResponse,
  SessionMode,
  StudyBudget,
  VisualTracePayload,
} from "../../api/types";
import { CodeDrawer } from "./CodeDrawer";
import { MessageTurn } from "./MessageTurn";

export interface RepClosureBanner {
  headline: string;
  detail: string;
  nextReview: ReviewItem | null;
}

interface CoachViewProps {
  messages: ChatMessage[];
  briefing: BriefingResponse | null;
  dashboard?: DashboardSummary;
  streaming: boolean;
  streamingText: string;
  streamingThinking: string;
  streamingTools: string[];
  onSendMessage: (text: string) => void;
  onStopStreaming: () => void;
  onQuickAction: (action: BriefingResponse["suggested_actions"][number]) => void;
  onLaunchBudgetSession: (budget: StudyBudget) => void;
  onFinishSession: () => void;
  finishing: boolean;
  repClosure: RepClosureBanner | null;
  onDismissRepClosure: () => void;
  onChainNextReview: (item: ReviewItem) => void;
  drawerOpen: boolean;
  onCloseDrawer: () => void;
  activeQuestId: string | null;
  blindMode: boolean;
  onRevealPattern: () => void;
  mode: SessionMode;
  canPassRecall: boolean;
  theme: "light" | "dark";
  drawerTab: "code" | "trace";
  onChangeDrawerTab: (tab: "code" | "trace") => void;
  visualTrace: VisualTracePayload | null;
  renderTrace?: (trace: VisualTracePayload) => React.ReactNode;
  onReviewCode: (questTitle: string, code: string) => void;
  onDebugWithCoach: (questTitle: string, code: string, run: RunSolutionResponse) => void;
  onMarkSolved: (questId: string, hintsUsed: number) => Promise<void>;
  onRecordReview: (questId: string, success: boolean, hintsUsed: number, days?: number) => Promise<void>;
  onNotify: (msg: string, tone?: "info" | "success" | "error") => void;
  onRunPassed?: () => void;
}

export function CoachView({
  messages,
  briefing,
  dashboard,
  streaming,
  streamingText,
  streamingThinking,
  streamingTools,
  onSendMessage,
  onStopStreaming,
  onQuickAction,
  onLaunchBudgetSession,
  onFinishSession,
  finishing,
  repClosure,
  onDismissRepClosure,
  onChainNextReview,
  drawerOpen,
  onCloseDrawer,
  activeQuestId,
  blindMode,
  onRevealPattern,
  mode,
  canPassRecall,
  theme,
  drawerTab,
  onChangeDrawerTab,
  visualTrace,
  renderTrace,
  onReviewCode,
  onDebugWithCoach,
  onMarkSolved,
  onRecordReview,
  onNotify,
  onRunPassed,
}: CoachViewProps) {
  const [draft, setDraft] = useState("");
  const [selectedBudget, setSelectedBudget] = useState<StudyBudget>("sprint_15");
  const endRef = useRef<HTMLDivElement | null>(null);

  const dueToday = dashboard?.review_batch.today || [];
  const primaryDue = dueToday[0] || null;
  const nextUp = dashboard?.next_up || null;
  const daysAway = dashboard?.stats.days_since_last_practice ?? null;

  const budgetPlans: Record<
    StudyBudget,
    { label: string; tagline: string; headline: string; subtext: string; cta: string }
  > = {
    sprint_15: {
      label: "15m Sprint",
      tagline: "Fast verbal recall · zero setup",
      headline: primaryDue
        ? `Blind Cold Recall: ${primaryDue.title}`
        : nextUp
        ? `15-min Pattern & Invariant Rep: ${nextUp.title}`
        : "15-min Blind Pattern Recognition Sprint",
      subtext: primaryDue
        ? "Walk through pattern trigger, invariant, and Big-O verbally — no boilerplate code needed."
        : "Lock in one sharp mental model before standup or right after work.",
      cta: "Start 15m Sprint",
    },
    deep_45: {
      label: "45m Deep",
      tagline: "Full DIVE solve + Code Workbench",
      headline: nextUp
        ? `Deep Practice: ${nextUp.title}`
        : primaryDue
        ? `Full Re-Solve: ${primaryDue.title}`
        : "45-min Focused DSA Block",
      subtext:
        "Code in the Python workbench, run edge cases, and distill a lasting takeaway.",
      cta: "Start 45m Deep Rep",
    },
    mock_45: {
      label: "45m Mock",
      tagline: "Blind · timed · HIRE/NO-HIRE debrief",
      headline: primaryDue
        ? `Blind Mock Interview (${primaryDue.difficulty})`
        : nextUp
        ? `Blind Mock Interview (${nextUp.kind === "review" ? "recall" : "unseen"})`
        : "45-min Senior/Staff Mock Interview",
      subtext:
        "Pattern hidden, realistic interviewer pacing with 5/15/30m checkpoints and candid rubric debrief.",
      cta: "Start 45m Mock",
    },
  };
  const activePlan = budgetPlans[selectedBudget];

  const visibleMessages = messages.filter(
    (m) => m.role === "user" || m.role === "assistant"
  );
  const turnCount = visibleMessages.length;

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [visibleMessages.length, streamingText, streamingThinking]);

  const handleSubmit = () => {
    const trimmed = draft.trim();
    if (!trimmed || streaming) return;
    setDraft("");
    onSendMessage(trimmed);
  };

  return (
    <div className="flex-1 min-h-0 flex overflow-hidden">
      {/* Main Centered Socratic Stream */}
      <div className="flex-1 min-w-0 flex flex-col">
        <div className="flex-1 overflow-y-auto scroll-contain px-4 sm:px-6 py-8">
          <div className="mx-auto w-full max-w-[660px] space-y-6">
            {/* Opening Study Launcher (shown when conversation is empty) */}
            {visibleMessages.length === 0 && !streaming && (
              <section className="space-y-5 pt-2" data-testid="study-launcher">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p
                      className="text-[0.76rem] font-medium uppercase tracking-wider"
                      style={{ color: "var(--text-muted)" }}
                    >
                      Socratic Study Session
                    </p>
                    {dashboard && (
                      <div
                        className="flex items-center gap-3 text-[0.76rem] tabular-nums"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        {dashboard.stats.streak_days > 0 && (
                          <span className="inline-flex items-center gap-1 font-medium">
                            <Flame
                              className="w-3.5 h-3.5"
                              style={{ color: "var(--accent)" }}
                              aria-hidden="true"
                            />
                            {dashboard.stats.streak_days}d streak
                          </span>
                        )}
                        {typeof dashboard.stats.readiness_score === "number" && (
                          <span>Readiness {dashboard.stats.readiness_score}%</span>
                        )}
                        {dashboard.profile.days_to_interview !== null && (
                          <span>{dashboard.profile.days_to_interview}d to interview</span>
                        )}
                      </div>
                    )}
                  </div>

                  <h1 className="text-[1.4rem] font-semibold tracking-[-0.02em] leading-snug">
                    {daysAway !== null && daysAway >= 3
                      ? "Welcome back — let's grab a quick, zero-pressure win."
                      : briefing?.greeting || "What would you like to master today?"}
                  </h1>
                </div>

                {/* Working-Pro Time-Budget Selector */}
                <div
                  role="tablist"
                  aria-label="Study time budget"
                  className="grid grid-cols-3 gap-2"
                >
                  {(["sprint_15", "deep_45", "mock_45"] as StudyBudget[]).map((key) => {
                    const active = selectedBudget === key;
                    return (
                      <button
                        key={key}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        onClick={() => setSelectedBudget(key)}
                        className="px-3 py-2.5 rounded-xl border text-left transition-colors cursor-pointer"
                        style={
                          active
                            ? {
                                backgroundColor: "var(--accent-soft)",
                                borderColor: "var(--accent)",
                                color: "var(--text-primary)",
                              }
                            : {
                                backgroundColor: "var(--bg-surface)",
                                borderColor: "var(--border-hairline)",
                                color: "var(--text-secondary)",
                              }
                        }
                      >
                        <div className="flex items-center gap-1.5 text-[0.84rem] font-semibold">
                          {key === "sprint_15" ? (
                            <Zap className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} aria-hidden="true" />
                          ) : (
                            <Clock className="w-3.5 h-3.5" style={{ color: active ? "var(--accent)" : "var(--text-muted)" }} aria-hidden="true" />
                          )}
                          <span>{budgetPlans[key].label}</span>
                        </div>
                        <p
                          className="text-[0.72rem] mt-0.5 leading-snug"
                          style={{ color: "var(--text-muted)" }}
                        >
                          {budgetPlans[key].tagline}
                        </p>
                      </button>
                    );
                  })}
                </div>

                {/* Single Zero-Decision Hero Launch Card */}
                <div
                  className="rounded-xl border p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-strong)",
                    boxShadow: "var(--shadow-subtle)",
                  }}
                >
                  <div className="space-y-1 min-w-0">
                    <span
                      className="text-[0.71rem] font-semibold uppercase tracking-wider"
                      style={{ color: "var(--accent)" }}
                    >
                      Recommended right now
                    </span>
                    <h2 className="text-[1rem] font-semibold leading-snug">
                      {activePlan.headline}
                    </h2>
                    <p
                      className="text-[0.82rem] leading-relaxed"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {activePlan.subtext}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onLaunchBudgetSession(selectedBudget)}
                    className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-lg text-[0.84rem] font-semibold cursor-pointer shrink-0 transition-opacity hover:opacity-90"
                    style={{
                      backgroundColor: "var(--accent)",
                      color: "var(--accent-text)",
                    }}
                  >
                    <Play className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
                    {activePlan.cta}
                  </button>
                </div>

                {/* Secondary quick actions */}
                {briefing && briefing.suggested_actions.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {briefing.suggested_actions.map((action) => (
                      <button
                        key={action.id}
                        type="button"
                        onClick={() => onQuickAction(action)}
                        className="px-3 py-1.5 rounded-lg border text-[0.8rem] font-medium transition-colors cursor-pointer text-left"
                        style={{
                          backgroundColor: "var(--bg-surface)",
                          borderColor: "var(--border-hairline)",
                          color: "var(--text-secondary)",
                        }}
                      >
                        {action.label}
                      </button>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* Persisted conversation turns */}
            {visibleMessages.map((msg) => (
              <MessageTurn
                key={msg.id}
                role={msg.role === "user" ? "user" : "assistant"}
                content={msg.content || ""}
                thinking={msg.thinking}
              />
            ))}

            {/* Live streaming turn */}
            {streaming && (
              <MessageTurn
                role="assistant"
                content={streamingText}
                thinking={streamingThinking}
                toolsUsed={streamingTools}
                isStreaming
              />
            )}

            <div ref={endRef} />
          </div>
        </div>

        {/* Quiet Bottom Composer */}
        <div
          className="px-4 sm:px-6 pb-4 pt-2 shrink-0"
          style={{ backgroundColor: "var(--bg-canvas)" }}
        >
          <div className="mx-auto w-full max-w-[660px] space-y-2">
            {/* Rewarding Rep Closure & Zero-Friction Queue Chaining Banner */}
            {repClosure && !streaming && (
              <div
                data-testid="rep-closure-banner"
                className="rounded-xl border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[0.82rem]"
                style={{
                  backgroundColor: "var(--status-ok-bg)",
                  borderColor: "var(--status-ok)",
                }}
              >
                <div className="flex items-center gap-2 min-w-0">
                  <CheckCircle2
                    className="w-4 h-4 shrink-0"
                    style={{ color: "var(--status-ok)" }}
                    aria-hidden="true"
                  />
                  <div className="min-w-0">
                    <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
                      {repClosure.headline}
                    </span>
                    <span className="ml-1.5" style={{ color: "var(--text-secondary)" }}>
                      · {repClosure.detail}
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {repClosure.nextReview && (
                    <button
                      type="button"
                      onClick={() => onChainNextReview(repClosure.nextReview!)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[0.76rem] font-semibold cursor-pointer"
                      style={{
                        backgroundColor: "var(--accent)",
                        color: "var(--accent-text)",
                      }}
                    >
                      Next: {repClosure.nextReview.title}
                      <ArrowRight className="w-3 h-3" aria-hidden="true" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={onDismissRepClosure}
                    className="px-2 py-1 rounded-md text-[0.75rem] font-medium cursor-pointer"
                    style={{ color: "var(--text-secondary)" }}
                  >
                    Done
                  </button>
                </div>
              </div>
            )}

            {turnCount >= 4 && !streaming && (
              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={finishing}
                  onClick={onFinishSession}
                  className="inline-flex items-center gap-1.5 text-[0.76rem] font-medium px-2.5 py-1 rounded-md border cursor-pointer disabled:opacity-50"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-hairline)",
                    color: "var(--text-secondary)",
                  }}
                >
                  <BookmarkCheck className="w-3.5 h-3.5" aria-hidden="true" />
                  {finishing ? "Distilling takeaways…" : "Finish & Save Takeaways"}
                </button>
              </div>
            )}

            <div
              className="rounded-xl border p-2 flex items-end gap-2 transition-colors"
              style={{
                backgroundColor: "var(--bg-surface)",
                borderColor: "var(--border-strong)",
                boxShadow: "var(--shadow-subtle)",
              }}
            >
              <textarea
                rows={2}
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSubmit();
                  }
                }}
                placeholder={
                  blindMode
                    ? "Blind Mode: share your pattern hypothesis and invariant… (Enter to send)"
                    : "Explain your intuition, ask why, or talk through an edge case… (Enter to send)"
                }
                aria-label="Message DSA Coach"
                className="flex-1 resize-none bg-transparent px-2 py-1 text-[0.92rem] leading-relaxed focus:outline-none"
                style={{ color: "var(--text-primary)" }}
              />

              {streaming ? (
                <button
                  type="button"
                  onClick={onStopStreaming}
                  aria-label="Stop response"
                  className="shrink-0 inline-flex items-center gap-1 px-3 py-2 rounded-lg text-[0.8rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--status-danger-bg)",
                    color: "var(--status-danger)",
                  }}
                >
                  <Square className="w-3.5 h-3.5 fill-current" aria-hidden="true" />
                  Stop
                </button>
              ) : (
                <button
                  type="button"
                  onClick={handleSubmit}
                  disabled={!draft.trim()}
                  aria-label="Send message"
                  className="shrink-0 p-2 rounded-lg transition-opacity cursor-pointer disabled:opacity-35 disabled:cursor-not-allowed"
                  style={{
                    backgroundColor: "var(--accent)",
                    color: "var(--accent-text)",
                  }}
                >
                  <ArrowUp className="w-4 h-4" aria-hidden="true" />
                </button>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Collapsible Right Workbench Drawer (Code | Trace) */}
      <CodeDrawer
        open={drawerOpen}
        onClose={onCloseDrawer}
        questId={activeQuestId}
        blindMode={blindMode}
        onRevealPattern={onRevealPattern}
        mode={mode}
        canPassRecall={canPassRecall}
        theme={theme}
        activeTab={drawerTab}
        onChangeTab={onChangeDrawerTab}
        visualTrace={visualTrace}
        renderTrace={renderTrace}
        onReviewCode={onReviewCode}
        onDebugWithCoach={onDebugWithCoach}
        onMarkSolved={onMarkSolved}
        onRecordReview={onRecordReview}
        onNotify={onNotify}
        onRunPassed={onRunPassed}
      />
    </div>
  );
}
