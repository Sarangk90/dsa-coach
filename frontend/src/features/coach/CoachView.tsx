import { parseDsviz } from "./MessageVisualizations";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  ArrowUp,
  Workflow,
  BookmarkCheck,
  CheckCircle2,
  ArrowDown,
  Square,
} from "lucide-react";
import type {
  BriefingResponse,
  ChatMessage,
  CurriculumSource,
  DashboardSummary,
  SessionDetail,
  RunSolutionResponse,
  SessionMode,
  VisualTracePayload,
} from "../../api/types";
import { PatternDrillCard } from "../progress/PatternDrillCard";
import { CoachOpening } from "./CoachOpening";
import { ReviewCheckpoint, outcome } from "./ReviewCheckpoint";
import { TraceActions, VisualTraceDrawer } from "./VisualTraceDrawer";
import { VisualLab } from "./VisualLab";
import { CodeDrawer } from "./CodeDrawer";
import { MessageTurn } from "./MessageTurn";
import type { QnaSubmissionMeta } from "./MessageVisualizations";

export interface RepClosureBanner {
  headline: string;
  detail: string;
}

interface CoachViewProps {
  reviewRequest: number;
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
  onQnaAnswer: (answer: string, meta?: QnaSubmissionMeta) => void | boolean | Promise<boolean>;
  onStopStreaming: () => void;
  onStartSuggestedReview: (single: boolean) => void;
  onStartMock: () => void;
  onPracticeFromDrill: (questId: string, patternId: string, title: string) => void;
  onDrillRecorded: () => void;
  onFinishSession: () => void;
  onFinishMock: () => void;
  finishing: boolean;
  repClosure: RepClosureBanner | null;
  onDismissRepClosure: () => void;
  session: SessionDetail | null;
  onAction: (a: string) => void;
  onResume: (id: string) => void;
  onEdit: () => void;
  onMore: () => void;
  recovered: string;
  clearRecovered: () => void;
  retryScore: (() => void) | null;
  drawerOpen: boolean;
  onCloseDrawer: () => void;
  activeQuestId: string | null;
  blindMode: boolean;
  onRevealPattern: () => void;
  mode: SessionMode;
  canPassRecall: boolean;
  theme: "light" | "dark";
  drawerTab: "code" | "trace";
  onOpenEditor: () => void;
  onChangeDrawerTab: (tab: "code" | "trace") => void;
  turnTraces: Record<string, VisualTracePayload[]>;
  onOpenTrace: (trace: VisualTracePayload) => void;
  visualTrace: VisualTracePayload | null;
  renderTrace?: (trace: VisualTracePayload) => React.ReactNode;
  onReviewCode: (questTitle: string, code: string) => void;
  onDebugWithCoach: (questTitle: string, code: string, run: RunSolutionResponse) => void;
  onMarkSolved: (questId: string, hintsUsed: number) => Promise<void>;
  onRecordReview: (
    questId: string,
    success: boolean,
    hintsUsed: number,
    days?: number
  ) => Promise<void>;
  onNotify: (msg: string, tone?: "info" | "success" | "error") => void;
  onRunPassed?: () => void;
}

export function CoachView({
  reviewRequest,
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
  session,
  onAction,
  onResume,
  onMore,
  onEdit,
  recovered,
  clearRecovered,
  retryScore,
  drawerOpen,
  onCloseDrawer,
  activeQuestId,
  blindMode,
  onRevealPattern,
  mode,
  canPassRecall,
  theme,
  drawerTab,
  onOpenEditor,
  onChangeDrawerTab,
  turnTraces,
  onOpenTrace,
  visualTrace,
  renderTrace,
  onReviewCode,
  onDebugWithCoach,
  onMarkSolved,
  onRecordReview,
  onNotify,
  onRunPassed,
}: CoachViewProps) {
  const [snippet, setSnippet] = useState<{ text: string; quest: string | null } | null>(null);
  const editCode = (text: string) => {
    setSnippet({ text, quest: activeQuestId });
    onOpenEditor();
  };
  const [history, setHistory] = useState<VisualTracePayload | null>(null);
  const historyDialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (history) historyDialog.current?.showModal();
  }, [history]);
  const draftKey = "composer." + session?.id + "." + session?.current_quest;
  const [draft, setText] = useState("");
  const draftRef = useRef("");
  const setDraft = (value: string | ((old: string) => string)) => {
    const next = typeof value === "string" ? value : value(draftRef.current);
    draftRef.current = next;
    setText(next);
    if (session?.metadata.review_queue && !session.metadata.mock_started_at)
      try {
        if (next) sessionStorage.setItem(draftKey, next);
        else sessionStorage.removeItem(draftKey);
      } catch {}
  };
  useEffect(() => {
    let text = "";
    try {
      text = sessionStorage.getItem(draftKey) || "";
    } catch {}
    draftRef.current = text;
    setText(text);
  }, [draftKey]);
  useEffect(() => {
    if (recovered) {
      setDraft(recovered);
      clearRecovered();
    }
  }, [recovered, clearRecovered]);
  const meta = session?.metadata;
  const queue = meta?.review_queue;
  const current = queue?.find((x) => x.key === session?.current_quest);

  const done = meta?.warmup_state === "done";
  const paused = meta?.warmup_state === "paused";
  const teaching = current?.activity === "relearning";
  const [labOpen, setLab] = useState(false);
  const restricted =
    mode === "simulating" ||
    session?.session_type === "mock" ||
    !!meta?.mock_started_at ||
    (blindMode && (session?.session_type !== "learn" || !!current));
  const lab = labOpen && !restricted;
  useEffect(() => {
    if (reviewRequest) setLab(false);
  }, [reviewRequest]);
  const [labContext, setLabContext] = useState("");
  const composer = useRef<HTMLTextAreaElement>(null);
  const askStep = (question: string) => {
    setDraft((prev) => [prev, question].filter(Boolean).join("\n\n"));
    if (drawerOpen && window.matchMedia("(max-width:1023px)").matches) onCloseDrawer();
    composer.current?.focus();
  };
  const [drillOpen, setDrillOpen] = useState(false);
  const [answeredQna, setAnsweredQna] = useState<Record<string, string>>({});
  const feed = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const [showJump, setShowJump] = useState(false);

  const handleQnaAnswerLocal = async (answer: string, meta?: QnaSubmissionMeta) => {
    const accepted = await onQnaAnswer(answer, meta);
    if (accepted === false) return false;
    if (meta?.question) {
      setAnsweredQna((prev) => ({ ...prev, [meta.key || meta.question!]: answer }));
    }
    return true;
  };

  const visibleMessages = messages.filter((m) => m.role === "user" || m.role === "assistant");
  // Only a complete, valid, saved example can supersede the current one.
  const latestExample = useMemo(() => {
    const byAttempt = new Map<string, string>();
    for (const msg of messages) {
      if (msg.role !== "assistant" || msg.visual_allowed === false) continue;
      for (const match of (msg.content ?? "").matchAll(/^\x60{3}dsviz\s*\n([\s\S]*?)^\x60{3}/gm)) {
        if (parseDsviz(match[1])) byAttempt.set(msg.attempt_key ?? "", String(msg.id));
      }
    }
    return byAttempt;
  }, [messages]);
  const activeExample = !restricted && latestExample.get(current?.key ?? "");
  const [exampleAbove, setExampleAbove] = useState(false);
  useEffect(() => {
    const el = feed.current?.querySelector("[data-active-example] [data-testid=inline-dsviz]");
    if (!el || lab) {
      setExampleAbove(false);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) =>
        setExampleAbove(
          !entry.isIntersecting && entry.boundingClientRect.bottom <= (entry.rootBounds?.top ?? 0)
        ),
      { root: feed.current }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [activeExample, lab]);
  const turnCount = visibleMessages.length;
  const answer = visibleMessages.at(-1);
  const canVisualize =
    answer?.role === "assistant" &&
    Boolean(
      current ||
      session?.current_quest ||
      answer.content?.includes("\x60\x60\x60") ||
      (answer.content?.trim().length ?? 0) >= 120
    );
  const isFreshChat = visibleMessages.length === 0 && !streaming && !current;

  const jumpToLatest = () => {
    if (feed.current) feed.current.scrollTop = feed.current.scrollHeight;
    following.current = true;
    setShowJump(false);
  };

  useEffect(() => {
    if (isFreshChat || lab) {
      following.current = true;
      setShowJump(false);
      if (feed.current) feed.current.scrollTop = 0;
    } else if (following.current) {
      const el = feed.current;
      const latest = el?.querySelector("[data-reply-start]");
      if (teaching && el && latest) {
        const distance = latest.getBoundingClientRect().top - el.getBoundingClientRect().top - 12;
        if (distance > 0) el.scrollTop += distance;
      } else jumpToLatest();
    }
  }, [
    teaching,
    visibleMessages.length,
    streamingText,
    streamingThinking,
    isFreshChat,
    drillOpen,
    lab,
  ]);

  const handleSubmit = () => {
    const trimmed = draft.trim();
    if (!session || !trimmed || streaming) return;
    if (current && !meta?.mock_started_at && !done) {
      const command = trimmed.toLowerCase().replace(/[.!?]+$/, "");
      if (
        [
          "next",
          "next question",
          "continue reviews",
          "resume reviews",
          "pause reviews",
          "skip question",
        ].includes(command)
      ) {
        setDraft("");
        if (command === "pause reviews") onAction("pause");
        else if (paused) onAction("resume");
        else if (command === "skip question" && current.status === "pending") onAction("skip");
        else if (current.status !== "pending") onAction("next");
        else {
          document.getElementById("review-trigger")?.click();
          onNotify(
            teaching
              ? "Choose Leave for later to continue without grading."
              : "Choose Skip question to leave this review ungraded.",
            "info"
          );
        }
        return;
      }
    }
    jumpToLatest();
    setDraft("");
    setDrillOpen(false);
    setLab(false);
    onSendMessage(
      lab && labContext && !trimmed.includes(labContext) ? labContext + "\n" + trimmed : trimmed
    );
  };

  return (
    <TraceActions.Provider
      value={{
        restricted,
        expand: restricted ? undefined : onOpenTrace,
        ask: restricted || streaming || meta?.mock_finished_at ? undefined : askStep,
      }}
    >
      <div className="flex-1 min-h-0 flex overflow-hidden">
        {/* Main Centered Socratic Stream */}
        <div
          className="flex-1 min-w-0 flex flex-col"
          data-welcome={isFreshChat && !drillOpen && !lab}
        >
          <div className="relative flex flex-col flex-1 min-h-0">
            <div
              ref={feed}
              onScroll={(event) => {
                const el = event.currentTarget;
                following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
                setShowJump(!following.current && !isFreshChat);
              }}
              className="studio-feed flex-1 overflow-y-auto scroll-contain px-4 sm:px-6 py-6"
            >
              <div className="mx-auto w-full max-w-[636px] space-y-6">
                {/* Calm AI Setup Card when API key is missing/unconfigured */}
                {!lab && aiStatus && !aiStatus.available && (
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
                      <div className="font-semibold">Connect your coach to use chat</div>
                      <p style={{ color: "var(--text-secondary)" }}>
                        Pattern drills and Progress work offline. Add <code>OPENAI_API_KEY</code>{" "}
                        (with <code>LLM_PROVIDER=openai</code>) or <code>ANTHROPIC_API_KEY</code> to
                        your <code>.env</code> file and restart <code>python coach.py</code>.
                      </p>
                    </div>
                  </div>
                )}

                {lab && (
                  <VisualLab
                    onStep={setLabContext}
                    keyboardNavigation={!drawerOpen}
                    onClose={() => setLab(false)}
                    onEdit={editCode}
                  />
                )}
                {isFreshChat && !drillOpen && !lab && (
                  <CoachOpening
                    onLab={restricted ? undefined : () => setLab(true)}
                    onMore={onMore}
                    onSkip={() => onAction("skip_today")}
                    onResume={onResume}
                    briefing={briefing}
                    dashboard={dashboard}
                    onStartReview={onStartSuggestedReview}
                    onStartDrill={() => setDrillOpen(true)}
                    onStartMock={onStartMock}
                    onSend={onSendMessage}
                  />
                )}
                {isFreshChat && drillOpen && (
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

                {/* Persisted conversation turns */}
                {!lab &&
                  visibleMessages.map((msg, index) => {
                    const past = !!current && msg.attempt_key !== current.key;
                    const allowed = msg.visual_allowed ?? !restricted;
                    const lesson =
                      msg.role === "assistant" && msg.turn_id
                        ? queue?.find((a) => a.lesson_turn === msg.turn_id)
                        : undefined;
                    const traces =
                      msg.role === "assistant" &&
                      msg.turn_id &&
                      visibleMessages[index + 1]?.turn_id !== msg.turn_id
                        ? turnTraces[msg.turn_id]
                        : null;
                    return (
                      <TraceActions.Provider
                        key={msg.id}
                        value={{
                          restricted: !allowed,
                          compact: latestExample.get(msg.attempt_key ?? "") !== String(msg.id),
                          expand: allowed ? (past ? setHistory : onOpenTrace) : undefined,
                          ask: !past && !restricted && !streaming ? askStep : undefined,
                        }}
                      >
                        <div
                          data-active-example={activeExample === String(msg.id) || undefined}
                          data-reply-start={
                            (!streaming && answer === msg && msg.role === "assistant") || undefined
                          }
                        >
                          {lesson && (
                            <p className="review-lesson">
                              <BookOpen size={15} aria-hidden />
                              {lesson.title} · {outcome(lesson, done, meta?.study_date)}
                            </p>
                          )}
                          <MessageTurn
                            onEditCode={past ? undefined : editCode}
                            role={msg.role === "user" ? "user" : "assistant"}
                            content={msg.content || ""}
                            thinking={msg.thinking}
                            cardPrefix={session?.id + "." + (msg.turn_id || msg.id)}
                            onQnaAnswer={past ? undefined : handleQnaAnswerLocal}
                            answeredQna={answeredQna}
                          />
                          {allowed &&
                            traces?.map((trace, i) => (
                              <button
                                key={i}
                                type="button"
                                className="studio-visualize"
                                onClick={() => (past ? setHistory(trace) : onOpenTrace(trace))}
                              >
                                <Workflow size={16} aria-hidden />
                                Open visualization · {trace.title} · {trace.steps.length} steps
                              </button>
                            ))}
                        </div>
                      </TraceActions.Provider>
                    );
                  })}

                {/* Live streaming turn */}
                {streaming && (
                  <div data-reply-start>
                    <MessageTurn
                      role="assistant"
                      content={streamingText}
                      thinking={streamingThinking}
                      toolsUsed={streamingTools}
                      isStreaming
                      onQnaAnswer={handleQnaAnswerLocal}
                      answeredQna={answeredQna}
                    />
                  </div>
                )}
              </div>
            </div>

            {showJump && (
              <button className="studio-jump absolute bottom-2 right-4" onClick={jumpToLatest}>
                <ArrowDown size={14} aria-hidden /> Jump to latest
              </button>
            )}
          </div>
          {/* Quiet Bottom Composer */}
          <div className="px-4 sm:px-6 pb-4 pt-2 shrink-0">
            <div className="mx-auto w-full max-w-[636px] space-y-2">
              {/* Rewarding Rep Closure & Zero-Friction Queue Chaining Banner */}
              {!lab && repClosure && !streaming && (
                <div
                  data-testid="rep-closure-banner"
                  className="studio-feedback rounded-xl border px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[0.82rem]"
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
                    <button
                      type="button"
                      onClick={onDismissRepClosure}
                      className="px-2 py-1 rounded-md text-[0.75rem] font-medium cursor-pointer"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              )}

              {retryScore && <button onClick={retryScore}>Score wasn’t saved · Retry score</button>}
              {current && session && !meta?.mock_started_at && (
                <ReviewCheckpoint
                  session={session}
                  item={current}
                  request={reviewRequest}
                  busy={streaming}
                  working={drawerOpen || lab}
                  action={onAction}
                  send={onSendMessage}
                  miss={() => void onRecordReview(current.key, false, current.hints)}
                />
              )}
              {!lab && current && !streaming && meta?.mock_started_at && (
                <section className="studio-panel checkpoint" aria-live="polite">
                  <>
                    <div className="studio-kicker">
                      {meta.assisted ? "Assisted" : "Timed interview"}{" "}
                      {meta.mock_repeat ? " · Repeat" : ""}
                    </div>
                    <h3>{meta.debrief?.signal || current.title}</h3>
                    {meta.debrief ? (
                      Object.entries(meta.debrief)
                        .filter(([k]) => k !== "signal")
                        .map(([k, v]) => (
                          <p key={k}>
                            <strong className="capitalize">{k}</strong> · {v}
                          </p>
                        ))
                    ) : (
                      <div className="studio-choices">
                        {!meta.assisted && !meta.mock_finished_at && (
                          <button onClick={() => onAction("assist")}>
                            Get a hint · marks assisted
                          </button>
                        )}
                        <button onClick={onFinishMock}>
                          {meta.mock_finished_at ? "Retry debrief" : "Finish interview"}
                        </button>
                      </div>
                    )}
                  </>
                </section>
              )}
              {!lab &&
                turnCount >= 4 &&
                !streaming &&
                !meta?.mock_started_at &&
                (!current || (done && !teaching)) && (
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

              {!lab && !isFreshChat && !streaming && !restricted && (
                <div className="flex gap-2 flex-wrap">
                  {canVisualize && (
                    <button
                      type="button"
                      className="studio-visualize"
                      onClick={() =>
                        onSendMessage(
                          "Visualize the last approach step by step on a small example. Show the changing state and let me predict the next move."
                        )
                      }
                    >
                      <Workflow size={15} aria-hidden />
                      {visualTrace ? "Create another visualization" : "Visualize this"}
                    </button>
                  )}
                  <button type="button" className="studio-visualize" onClick={() => setLab(true)}>
                    Visual lab
                  </button>
                </div>
              )}
              {activeExample && exampleAbove && !lab && (
                <button
                  className="studio-visualize"
                  onClick={() =>
                    feed.current
                      ?.querySelector("[data-active-example] [data-testid=inline-dsviz]")
                      ?.scrollIntoView({ block: "start" })
                  }
                >
                  Return to example
                </button>
              )}
              {lab && <small>Ask about {labContext}</small>}
              <div
                className="studio-composer flex items-center gap-2"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  borderColor: "var(--border-strong)",
                  boxShadow: "var(--shadow-subtle)",
                }}
              >
                <textarea
                  ref={composer}
                  disabled={!session || !!meta?.mock_finished_at}
                  rows={isFreshChat && !draft ? 1 : 2}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      handleSubmit();
                    }
                  }}
                  placeholder={
                    teaching
                      ? "Ask about " + current.title + "…"
                      : paused
                        ? "Keep learning while reviews are paused…"
                        : blindMode
                          ? "Share your approach…"
                          : "What shall we practice?"
                  }
                  aria-label="Message DSA Coach"
                  className="flex-1 min-w-0 resize-none bg-transparent px-2 py-1 text-[0.92rem] leading-relaxed focus:outline-none"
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
                    disabled={!session || !draft.trim() || !!meta?.mock_finished_at}
                    aria-label="Send message"
                    className="shrink-0 p-2 rounded-lg transition-opacity cursor-pointer disabled:cursor-not-allowed"
                    style={{
                      backgroundColor: draft.trim() ? "var(--action)" : "var(--accent-soft)",
                      color: draft.trim() ? "var(--accent-text)" : "var(--accent)",
                    }}
                  >
                    <ArrowUp className="w-4 h-4" aria-hidden="true" />
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>

        <dialog
          className="studio-panel m-auto max-h-[85dvh] w-[min(90vw,660px)] overflow-y-auto"
          style={{ background: "var(--bg-surface)", color: "var(--text-primary)" }}
          aria-label="Earlier visualization"
          ref={historyDialog}
          onClick={(e) => {
            if (e.target !== e.currentTarget || !e.detail) return;
            const r = e.currentTarget.getBoundingClientRect();
            if (
              e.clientX < r.left ||
              e.clientX > r.right ||
              e.clientY < r.top ||
              e.clientY > r.bottom
            )
              e.currentTarget.close();
          }}
          onClose={() => setHistory(null)}
        >
          {history && (
            <TraceActions.Provider value={{}}>
              <button className="studio-visualize" onClick={() => historyDialog.current?.close()}>
                Close earlier visualization
              </button>
              <VisualTraceDrawer trace={history} keyboardNavigation={false} />
            </TraceActions.Provider>
          )}
        </dialog>
        <CodeDrawer
          snippet={snippet}
          onConsumed={() => setSnippet(null)}
          sessionId={session?.id}
          attempt={!!current}
          onEdit={onEdit}
          resolved={done || paused || teaching || (!!current && current.status !== "pending")}
          open={drawerOpen}
          onClose={onCloseDrawer}
          questId={activeQuestId}
          blindMode={blindMode}
          onRevealPattern={onRevealPattern}
          mode={mode}
          canPassRecall={canPassRecall && !current?.hints}
          theme={theme}
          activeTab={drawerTab}
          onChangeTab={onChangeDrawerTab}
          visualTrace={restricted ? null : visualTrace}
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
    </TraceActions.Provider>
  );
}
