import { useEffect, useRef, useState } from "react";
import { ArrowUp, BookmarkCheck, Square } from "lucide-react";
import type {
  BriefingResponse,
  ChatMessage,
  RunSolutionResponse,
  SessionMode,
  VisualTracePayload,
} from "../../api/types";
import { CodeDrawer } from "./CodeDrawer";
import { MessageTurn } from "./MessageTurn";

interface CoachViewProps {
  messages: ChatMessage[];
  briefing: BriefingResponse | null;
  streaming: boolean;
  streamingText: string;
  streamingThinking: string;
  streamingTools: string[];
  onSendMessage: (text: string) => void;
  onStopStreaming: () => void;
  onQuickAction: (action: BriefingResponse["suggested_actions"][number]) => void;
  onFinishSession: () => void;
  finishing: boolean;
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
  streaming,
  streamingText,
  streamingThinking,
  streamingTools,
  onSendMessage,
  onStopStreaming,
  onQuickAction,
  onFinishSession,
  finishing,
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
  const endRef = useRef<HTMLDivElement | null>(null);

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
            {/* Opening Briefing (shown when conversation is empty) */}
            {visibleMessages.length === 0 && !streaming && (
              <section className="space-y-5 pt-4">
                <div className="space-y-2">
                  <p
                    className="text-[0.76rem] font-medium uppercase tracking-wider"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Socratic Study Session
                  </p>
                  <h1 className="text-[1.4rem] font-semibold tracking-[-0.02em] leading-snug">
                    {briefing?.greeting || "What would you like to master today?"}
                  </h1>
                </div>

                {briefing && briefing.suggested_actions.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {briefing.suggested_actions.map((action) => (
                      <button
                        key={action.id}
                        type="button"
                        onClick={() => onQuickAction(action)}
                        className="px-3.5 py-2 rounded-lg border text-[0.84rem] font-medium transition-colors cursor-pointer text-left"
                        style={{
                          backgroundColor: "var(--bg-surface)",
                          borderColor: "var(--border-hairline)",
                          color: "var(--text-primary)",
                          boxShadow: "var(--shadow-subtle)",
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
