import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  ArrowUp,
  BookmarkCheck,
  CheckCircle2,
  Flame,
  Sparkles,
  Square,
} from "lucide-react";
import type {
  BriefingResponse,
  ChatMessage,
  CurriculumSource,
  DashboardSummary,
  ReviewItem,
  RunSolutionResponse,
  SessionMode,
  VisualTracePayload,
} from "../../api/types";
import { PatternDrillCard } from "../progress/PatternDrillCard";
import { CodeDrawer } from "./CodeDrawer";
import { MessageTurn } from "./MessageTurn";
import type { QnaSubmissionMeta } from "./MessageVisualizations";

export interface RepClosureBanner {
  headline: string;
  detail: string;
  nextReview: ReviewItem | null;
}

interface CoachViewProps {
  messages: ChatMessage[];
  briefing: BriefingResponse | null;
  dashboard?: DashboardSummary;
  source: CurriculumSource;
  aiStatus: { available: boolean; provider: string; message: string } | null;
  streaming: boolean;
  streamingText: string;
  streamingThinking: string;
  streamingTools: string[];
  onSendMessage: (text: string) => void;
  onQnaAnswer: (answer: string, meta?: QnaSubmissionMeta) => void;
  onStopStreaming: () => void;
  onStartSuggestedReview: () => void;
  onStartMock: () => void;
  onPracticeFromDrill: (questId: string, patternId: string, title: string) => void;
  onDrillRecorded: () => void;
  onFinishSession: () => void;
  onFinishMock: () => void;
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
  source,
  aiStatus,
  streaming,
  streamingText,
  streamingThinking,
  streamingTools,
  onSendMessage,
  onQnaAnswer,
  onStopStreaming,
  onStartSuggestedReview,
  onStartMock,
  onPracticeFromDrill,
  onDrillRecorded,
  onFinishSession,
  onFinishMock,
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
  const [drillOpen, setDrillOpen] = useState(false);
  const [answeredQna, setAnsweredQna] = useState<Record<string, string>>({});
  const endRef = useRef<HTMLDivElement | null>(null);

  const handleQnaAnswerLocal = (answer: string, meta?: QnaSubmissionMeta) => {
    if (meta?.question) {
      setAnsweredQna((prev) => ({ ...prev, [meta.question!]: answer }));
    }
    onQnaAnswer(answer, meta);
  };

  const visibleMessages = messages.filter(
    (m) => m.role === "user" || m.role === "assistant"
  );
  const turnCount = visibleMessages.length;
  const isFreshChat = visibleMessages.length === 0 && !streaming;

  const reviewItems = briefing?.review_plan?.items || [];
  const openingText =
    briefing?.opening_message ||
    briefing?.greeting ||
    "Ready when you are — tell me what you feel like working on today.";

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [visibleMessages.length, streamingText, streamingThinking]);

  const handleSubmit = () => {
    const trimmed = draft.trim();
    if (!trimmed || streaming) return;
    setDraft("");
    setDrillOpen(false);
    onSendMessage(trimmed);
  };

  return (
    <div className="flex-1 min-h-0 flex overflow-hidden">
      {/* Main Centered Socratic Stream */}
      <div className="flex-1 min-w-0 flex flex-col">
        <div className="flex-1 overflow-y-auto scroll-contain px-4 sm:px-6 py-8">
          <div className="mx-auto w-full max-w-[660px] space-y-6">
            {/* Calm AI Setup Card when API key is missing/unconfigured */}
            {aiStatus && !aiStatus.available && (
              <div
                data-testid="ai-setup-banner"
                className="rounded-xl border p-4 flex items-start gap-3 text-[0.84rem]"
                style={{
                  backgroundColor: "var(--status-warn-bg)",
                  borderColor: "var(--status-warn)",
                  color: "var(--text-primary)",
                }}
              >
                <AlertTriangle
                  className="w-4 h-4 shrink-0 mt-0.5"
                  style={{ color: "var(--status-warn)" }}
                  aria-hidden="true"
                />
                <div className="space-y-1">
                  <div className="font-semibold">LLM API key not configured</div>
                  <p style={{ color: "var(--text-secondary)" }}>
                    Add <code>OPENAI_API_KEY</code> (with <code>LLM_PROVIDER=openai</code>) or{" "}
                    <code>ANTHROPIC_API_KEY</code> to your <code>.env</code> file and restart{" "}
                    <code>python coach.py</code>.
                  </p>
                </div>
              </div>
            )}

            {/* Quiet Top Status Strip + Proactive Turn-1 Coach Opening */}
            {isFreshChat && (
              <section className="space-y-5 pt-2" data-testid="proactive-opening">
                {dashboard && (
                  <div
                    className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.76rem] tabular-nums"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {typeof dashboard.stats.readiness_score === "number" && (
                      <span>
                        Fresh Today{" "}
                        <strong style={{ color: "var(--text-primary)" }}>
                          {dashboard.stats.readiness_score}%
                        </strong>
                      </span>
                    )}
                    <span>
                      Ever Learned{" "}
                      <strong style={{ color: "var(--text-secondary)" }}>
                        {dashboard.stats.completed}/{dashboard.stats.total_problems}
                      </strong>
                    </span>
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
                    {dashboard.profile.days_to_interview !== null && (
                      <span>{dashboard.profile.days_to_interview}d to interview</span>
                    )}
                  </div>
                )}

                {/* Coach speaks first as Turn 1 directly in the stream */}
                <MessageTurn
                  role="assistant"
                  content={openingText}
                  onQnaAnswer={handleQnaAnswerLocal}
                  answeredQna={answeredQna}
                />

                {/* Inline Instant Pattern Drill when toggled from Coach */}
                {drillOpen && (
                  <PatternDrillCard
                    source={source}
                    onClose={() => setDrillOpen(false)}
                    onPracticeBlind={(qid, pid, title) => {
                      setDrillOpen(false);
                      onPracticeFromDrill(qid, pid, title);
                    }}
                    onRecorded={onDrillRecorded}
                    onNotify={onNotify}
                  />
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
                onQnaAnswer={handleQnaAnswerLocal}
                answeredQna={answeredQna}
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
                onQnaAnswer={handleQnaAnswerLocal}
                answeredQna={answeredQna}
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
                    {repClosure.detail && (
                      <span className="ml-1.5" style={{ color: "var(--text-secondary)" }}>
                        · {repClosure.detail}
                      </span>
                    )}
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

            {/* Whisper-quiet starter pills (fresh screen only — zero mode-tab chrome) */}
            {isFreshChat && !drillOpen && (
              <div className="flex flex-wrap items-center gap-1.5" data-testid="starter-pills">
                {reviewItems.length > 0 && (
                  <button
                    type="button"
                    onClick={onStartSuggestedReview}
                    className="px-3 py-1.5 rounded-lg text-[0.79rem] font-medium cursor-pointer transition-opacity hover:opacity-90"
                    style={{
                      backgroundColor: "var(--accent)",
                      color: "var(--accent-text)",
                    }}
                  >
                    {reviewItems.length === 1
                      ? `Review ${reviewItems[0].title}`
                      : `Start ${reviewItems.length}-item review`}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setDrillOpen(true)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-[0.79rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-hairline)",
                    color: "var(--text-secondary)",
                  }}
                >
                  <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
                  3-min Pattern Drill
                </button>
                <button
                  type="button"
                  onClick={onStartMock}
                  className="px-3 py-1.5 rounded-lg border text-[0.79rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-hairline)",
                    color: "var(--text-secondary)",
                  }}
                >
                  Mock interview
                </button>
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
                    : "Reply naturally — e.g. 'yes, review those 3', 'give me a quick one', or 'teach me DP'… (Enter to send)"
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
        onFinishMock={onFinishMock}
        onNotify={onNotify}
        onRunPassed={onRunPassed}
      />
    </div>
  );
}
