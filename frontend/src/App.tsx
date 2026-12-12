import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, streamChatTurn } from "./api/client";
import type {
  BriefingResponse,
  ChatMessage,
  CurriculumSource,
  ProgressSubTab,
  ReviewItem,
  RunSolutionResponse,
  SessionDetail,
  SessionMode,
  SurfaceView,
  VisualTracePayload,
} from "./api/types";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { SessionsDrawer } from "./components/SessionsDrawer";
import { Toast } from "./components/Toast";
import { TopBar } from "./components/TopBar";
import { CoachView, type RepClosureBanner } from "./features/coach/CoachView";
import type { QnaSubmissionMeta } from "./features/coach/MessageVisualizations";
import { VisualTraceDrawer } from "./features/coach/VisualTraceDrawer";
import { ProgressView } from "./features/progress/ProgressView";

function readInitialUrlState(): {
  view: SurfaceView;
  tab: ProgressSubTab;
  sessionId: string | null;
} {
  const params = new URLSearchParams(window.location.search);
  const v = params.get("view") === "progress" ? "progress" : "coach";
  const tParam = params.get("tab");
  const tab: ProgressSubTab =
    tParam === "patterns" || tParam === "matrix" ? tParam : "up_next";
  const sessionId = params.get("session") || null;
  return { view: v, tab, sessionId };
}

function readInitialTheme(): "light" | "dark" {
  try {
    const saved = window.localStorage.getItem("dsa-coach-theme");
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // ignore storage errors
  }
  return "light";
}

function readInitialSource(): CurriculumSource {
  try {
    const saved = window.localStorage.getItem("dsa-coach-source");
    if (saved === "fast_track" || saved === "neetcode_150" || saved === "all") {
      return saved;
    }
  } catch {
    // ignore storage errors
  }
  return "fast_track";
}

export function App() {
  const queryClient = useQueryClient();
  const initialUrl = readInitialUrlState();

  const [view, setView] = useState<SurfaceView>(initialUrl.view);
  const [subTab, setSubTab] = useState<ProgressSubTab>(initialUrl.tab);
  const [source, setSource] = useState<CurriculumSource>(readInitialSource);
  const [theme, setTheme] = useState<"light" | "dark">(readInitialTheme);

  const [bootReady, setBootReady] = useState(false);
  const [aiStatus, setAiStatus] = useState<{
    available: boolean;
    provider: string;
    message: string;
  } | null>(null);
  const [activeSession, setActiveSession] = useState<SessionDetail | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [briefing, setBriefing] = useState<BriefingResponse | null>(null);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<"code" | "trace">("code");
  const [visualTrace, setVisualTrace] = useState<VisualTracePayload | null>(null);
  const [sessionsOpen, setSessionsOpen] = useState(false);

  const [streaming, setStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [streamingThinking, setStreamingThinking] = useState("");
  const [streamingTools, setStreamingTools] = useState<string[]>([]);
  const [finishing, setFinishing] = useState(false);
  const [runPassedForQuest, setRunPassedForQuest] = useState<string | null>(null);
  const [learnerTurnsCount, setLearnerTurnsCount] = useState(0);
  const [sessionStartedAt, setSessionStartedAt] = useState<number | null>(null);
  const [repClosure, setRepClosure] = useState<RepClosureBanner | null>(null);
  const [pendingLaunch, setPendingLaunch] = useState<{
    title: string;
    description: string;
    confirmLabel?: string;
    action: () => void;
  } | null>(null);

  const [toast, setToast] = useState<{
    message: string;
    tone: "info" | "success" | "error";
  } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const activeSessionIdRef = useRef<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const initialSessionIdRef = useRef<string | null>(initialUrl.sessionId);

  const notify = useCallback(
    (message: string, tone: "info" | "success" | "error" = "info") => {
      setToast({ message, tone });
      if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = window.setTimeout(() => setToast(null), 3600);
    },
    []
  );

  // Sync theme attribute & localStorage
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem("dsa-coach-theme", theme);
    } catch {
      // ignore
    }
  }, [theme]);

  // Persist selected curriculum track
  useEffect(() => {
    try {
      window.localStorage.setItem("dsa-coach-source", source);
    } catch {
      // ignore
    }
  }, [source]);

  // Sync URL query params (including active ?session= for seamless refresh recovery)
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    params.set("view", view);
    if (view === "progress") {
      params.set("tab", subTab);
    } else {
      params.delete("tab");
    }
    if (activeSession?.id) {
      params.set("session", activeSession.id);
    } else {
      params.delete("session");
    }
    const nextUrl = `${window.location.pathname}?${params.toString()}`;
    window.history.replaceState(null, "", nextUrl);
  }, [view, subTab, activeSession?.id]);

  // Bootstrap CSRF token and create/load initial session
  const startFreshSession = useCallback(
    async (opts?: {
      mode?: SessionMode;
      pattern_id?: string | null;
      quest_id?: string | null;
      blind_mode?: boolean;
      time_budget_mins?: number | null;
    }) => {
      abortRef.current?.abort();
      abortRef.current = null;
      setStreaming(false);
      setStreamingText("");
      setStreamingThinking("");
      setStreamingTools([]);

      const created = await api.createSession(opts || { mode: "greeting" });
      activeSessionIdRef.current = created.id;
      setActiveSession(created);
      setMessages([]);
      setVisualTrace(null);
      setRunPassedForQuest(null);
      setLearnerTurnsCount(0);
      setRepClosure(null);
      setDrawerOpen(false);
      setSessionStartedAt(opts?.mode === "simulating" ? Date.now() : null);
      const b = await api.getBriefing(created.id);
      if (activeSessionIdRef.current === created.id) {
        setBriefing(b);
      }
      void queryClient.invalidateQueries({ queryKey: ["sessions"] });
      return created;
    },
    [queryClient]
  );

  const loadSession = useCallback(
    async (sessionId: string, switchView = true) => {
      abortRef.current?.abort();
      abortRef.current = null;
      setStreaming(false);
      setStreamingText("");
      setStreamingThinking("");
      setStreamingTools([]);
      try {
        const res = await api.getSessionMessages(sessionId);
        activeSessionIdRef.current = res.session.id;
        setActiveSession(res.session);
        setMessages(res.messages);
        const resumedUserTurns = res.messages.filter((m) => m.role === "user").length;
        setLearnerTurnsCount(resumedUserTurns);
        setRunPassedForQuest(null);
        setRepClosure(null);
        setSessionStartedAt(
          res.session.mode === "simulating" ? Date.now() : null
        );
        if (res.visual_traces.length > 0) {
          setVisualTrace(res.visual_traces[res.visual_traces.length - 1].trace);
        } else {
          setVisualTrace(null);
        }
        if (res.messages.length === 0) {
          const b = await api.getBriefing(sessionId);
          if (activeSessionIdRef.current === sessionId) {
            setBriefing(b);
          }
        }
        if (res.session.current_quest && res.session.mode !== "reviewing") {
          setDrawerOpen(true);
        }
        if (switchView) {
          setView("coach");
        }
        return true;
      } catch (err) {
        if (switchView) {
          notify(
            err instanceof Error ? err.message : "Failed to load session",
            "error"
          );
        }
        return false;
      }
    },
    [notify]
  );

  useEffect(() => {
    let cancelled = false;
    api
      .bootstrap()
      .then(async (boot) => {
        if (cancelled) return;
        setAiStatus(boot.ai);
        setBootReady(true);
        const resumeId = initialSessionIdRef.current;
        if (resumeId) {
          const ok = await loadSession(resumeId, false);
          if (ok || cancelled) return;
        }
        await startFreshSession({ mode: "greeting" });
      })
      .catch((err: Error) => {
        if (!cancelled) notify(err.message, "error");
      });
    return () => {
      cancelled = true;
    };
  }, [startFreshSession, loadSession, notify]);

  const dashboardQuery = useQuery({
    queryKey: ["dashboard", source],
    queryFn: () => api.getDashboard(source),
    enabled: bootReady,
  });

  const scheduleQuery = useQuery({
    queryKey: ["schedule", source],
    queryFn: () => api.getSchedule(source, 7),
    enabled: bootReady && view === "progress" && subTab === "up_next",
  });

  const patternsQuery = useQuery({
    queryKey: ["patterns", source],
    queryFn: () => api.getPatterns(source),
    enabled: bootReady && view === "progress" && subTab === "patterns",
  });

  const matrixQuery = useQuery({
    queryKey: ["matrix", source],
    queryFn: () => api.getMatrix(source),
    enabled: bootReady && view === "progress" && subTab === "matrix",
  });

  const sessionsQuery = useQuery({
    queryKey: ["sessions"],
    queryFn: () => api.listSessions(),
    enabled: bootReady,
  });

  const invalidateProgress = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
    void queryClient.invalidateQueries({ queryKey: ["schedule"] });
    void queryClient.invalidateQueries({ queryKey: ["patterns"] });
    void queryClient.invalidateQueries({ queryKey: ["matrix"] });
    void queryClient.invalidateQueries({ queryKey: ["sessions"] });
  }, [queryClient]);

  const sendMessage = useCallback(
    async (
      text: string,
      sessionOverride?: SessionDetail,
      options?: { isKickoff?: boolean; includeOpening?: boolean }
    ) => {
      const targetSession = sessionOverride || activeSession;
      if (!targetSession) return;
      const targetSessionId = targetSession.id;
      activeSessionIdRef.current = targetSessionId;

      if (!options?.isKickoff) {
        setLearnerTurnsCount((c) => c + 1);
      }

      const optimisticUser: ChatMessage = {
        id: `local-${Date.now()}`,
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => {
        // Keep the proactive Coach opening visible as Turn 0 when user sends Turn 1.
        if (
          prev.length === 0 &&
          options?.includeOpening !== false &&
          briefing?.opening_message
        ) {
          return [
            {
              id: `opening-${Date.now()}`,
              role: "assistant",
              content: briefing.opening_message,
              created_at: new Date().toISOString(),
            },
            optimisticUser,
          ];
        }
        return [...prev, optimisticUser];
      });
      setStreaming(true);
      setStreamingText("");
      setStreamingThinking("");
      setStreamingTools([]);

      const controller = new AbortController();
      abortRef.current = controller;

      let finalContent = "";
      let finalThinking = "";

      try {
        await streamChatTurn(targetSessionId, text, {
          signal: controller.signal,
          onEvent: (ev) => {
            if (activeSessionIdRef.current !== targetSessionId) return;
            if (ev.event === "thinking_delta") {
              const delta = String(ev.data.text || "");
              finalThinking += delta;
              setStreamingThinking(finalThinking);
            } else if (ev.event === "text_delta") {
              const delta = String(ev.data.text || "");
              finalContent += delta;
              setStreamingText(finalContent);
            } else if (ev.event === "tool_start") {
              const name = String(ev.data.name || "");
              if (name) setStreamingTools((prev) => [...prev, name]);
            } else if (ev.event === "visual_trace") {
              setVisualTrace(ev.data as unknown as VisualTracePayload);
              setDrawerOpen(true);
              setDrawerTab("trace");
            } else if (ev.event === "state_updated") {
              const wf = ev.data.workflow_state as
                | {
                    mode?: SessionMode;
                    current_quest?: string | null;
                    current_pattern?: string | null;
                  }
                | undefined;
              if (wf) {
                if (wf.mode === "simulating") {
                  setSessionStartedAt((prev) => prev ?? Date.now());
                }
                setActiveSession((prev) =>
                  prev && prev.id === targetSessionId
                    ? {
                        ...prev,
                        mode: wf.mode || prev.mode,
                        current_quest:
                          wf.current_quest !== undefined
                            ? wf.current_quest
                            : prev.current_quest,
                        current_pattern:
                          wf.current_pattern !== undefined
                            ? wf.current_pattern
                            : prev.current_pattern,
                      }
                    : prev
                );
                if (ev.data.open_workbench === true) {
                  setDrawerOpen(true);
                  setDrawerTab("code");
                } else if (wf.current_quest && wf.mode !== "reviewing") {
                  setDrawerOpen(true);
                }
              }
              const repLogged = ev.data.rep_logged as
                | {
                    kind?: "review" | "solve";
                    quest_id?: string;
                    title?: string;
                    next_review_date?: string | null;
                    memory_summary?: string;
                    pattern_progress?: number | null;
                  }
                | undefined;
              if (repLogged && repLogged.quest_id) {
                const nextReview =
                  (dashboardQuery.data?.review_batch.today || []).find(
                    (r) => r.quest_id !== repLogged.quest_id
                  ) || null;
                const detailParts = [
                  repLogged.memory_summary,
                  repLogged.next_review_date
                    ? `Next due ${repLogged.next_review_date}`
                    : null,
                ].filter(Boolean);
                setRepClosure({
                  headline:
                    repLogged.kind === "review"
                      ? `Logged recall: ${repLogged.title || repLogged.quest_id}`
                      : `Logged solve: ${repLogged.title || repLogged.quest_id}`,
                  detail: detailParts.join(" · ") || "Progress updated",
                  nextReview,
                });
              }
              invalidateProgress();
            } else if (ev.event === "error") {
              notify(String(ev.data.message || "AI stream error"), "error");
            } else if (ev.event === "done") {
              const doneText = String(ev.data.content || finalContent);
              finalContent = doneText;
            }
          },
        });

        if (activeSessionIdRef.current !== targetSessionId) return;
        if (finalContent || finalThinking) {
          setMessages((prev) => [
            ...prev,
            {
              id: `asst-${Date.now()}`,
              role: "assistant",
              content: finalContent,
              thinking: finalThinking || null,
              created_at: new Date().toISOString(),
            },
          ]);
        }
        invalidateProgress();
      } catch (err) {
        if (activeSessionIdRef.current !== targetSessionId) return;
        if ((err as Error).name === "AbortError") {
          if (finalContent.trim()) {
            setMessages((prev) => [
              ...prev,
              {
                id: `asst-stop-${Date.now()}`,
                role: "assistant",
                content: `${finalContent}\n\n_(Stopped)_`,
                thinking: finalThinking || null,
                created_at: new Date().toISOString(),
              },
            ]);
          }
          notify("Response stopped", "info");
        } else {
          notify(err instanceof Error ? err.message : "Chat failed", "error");
        }
      } finally {
        if (activeSessionIdRef.current === targetSessionId) {
          abortRef.current = null;
          setStreaming(false);
          setStreamingText("");
          setStreamingThinking("");
          setStreamingTools([]);
        }
      }
    },
    [activeSession, briefing?.opening_message, dashboardQuery.data, invalidateProgress, notify]
  );

  const handleStopStreaming = () => {
    abortRef.current?.abort();
  };

  const handleQnaAnswer = (answer: string, meta?: QnaSubmissionMeta) => {
    if (meta?.patternId && typeof meta.correct === "boolean") {
      void api
        .recordPatternDrill({
          pattern_id: meta.patternId,
          correct: meta.correct,
          quest_id: activeSession?.current_quest ?? null,
        })
        .then(() => invalidateProgress())
        .catch(() => {
          // keep conversation flowing
        });
    }
    void sendMessage(answer);
  };

  const handleToggleBlindMode = async () => {
    if (!activeSession) return;
    const nextBlind = !activeSession.blind_mode;
    try {
      const updated = await api.updateSessionMode(activeSession.id, {
        mode: activeSession.mode,
        pattern_id: activeSession.current_pattern,
        quest_id: activeSession.current_quest,
        blind_mode: nextBlind,
      });
      setActiveSession(updated);
      notify(
        nextBlind
          ? "Blind Mode on — pattern labels hidden"
          : "Blind Mode off — pattern revealed",
        "info"
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to toggle blind mode", "error");
    }
  };

  const handleStartSuggestedReview = async () => {
    if (!activeSession) return;
    const items = briefing?.review_plan?.items || [];
    const first = items[0];
    if (first) {
      const updated = await api.updateSessionMode(activeSession.id, {
        mode: "reviewing",
        quest_id: first.quest_id,
        blind_mode: true,
      });
      setActiveSession(updated);
      await sendMessage(
        items.length > 1
          ? `Yes, let's review those ${items.length} starting with ${first.title}.`
          : `Yes, let's review ${first.title}.`,
        updated
      );
      return;
    }
    await sendMessage("Let's do a quick blind review.");
  };

  const handleStartMock = async () => {
    const dash = dashboardQuery.data;
    const target =
      dash?.smart_review_plan?.items?.[0] ||
      dash?.review_batch.today[0] ||
      dash?.next_up ||
      null;
    const sess = await startFreshSession({
      mode: "simulating",
      pattern_id: target?.pattern_id || null,
      quest_id: target?.quest_id || null,
      blind_mode: true,
      time_budget_mins: 45,
    });
    setView("coach");
    if (target?.quest_id) {
      setDrawerOpen(true);
      setDrawerTab("code");
    }
    await sendMessage(
      target
        ? `Let's start a blind mock interview on ${target.title}.`
        : "Let's start a blind mock interview.",
      sess,
      { isKickoff: true, includeOpening: false }
    );
  };

  const handleFinishMock = () => {
    void sendMessage(
      "I'm ready to wrap up this mock interview. Give me a candid HIRE / LEAN / NO-HIRE rubric debrief across clarification, invariant rigor, code quality, and testing, plus 1 focus drill."
    );
  };

  const handleStartReview = async (item: ReviewItem, blind: boolean) => {
    const sess = await startFreshSession({
      mode: "reviewing",
      pattern_id: item.pattern_id,
      quest_id: item.quest_id,
      blind_mode: blind,
    });
    setView("coach");
    await sendMessage(
      blind
        ? `Let's do a blind cold recall on ${item.title}.`
        : `Let's review ${item.title}.`,
      sess,
      { isKickoff: true, includeOpening: false }
    );
  };

  const handleStartQuest = async (
    questId: string,
    patternId: string,
    title: string,
    blind = false
  ) => {
    const sess = await startFreshSession({
      mode: blind ? "reviewing" : "practicing",
      pattern_id: patternId,
      quest_id: questId,
      blind_mode: blind,
    });
    setView("coach");
    if (!blind) {
      setDrawerOpen(true);
      setDrawerTab("code");
    }
    await sendMessage(
      blind
        ? `Let's do a blind review on ${title}.`
        : `Let's practice ${title}.`,
      sess,
      { isKickoff: true, includeOpening: false }
    );
  };

  const handleLearnPattern = async (patternId: string, patternName: string) => {
    const sess = await startFreshSession({
      mode: "learning",
      pattern_id: patternId,
      blind_mode: false,
    });
    setView("coach");
    await sendMessage(
      `Teach me ${patternName} from first principles.`,
      sess,
      { isKickoff: true, includeOpening: false }
    );
  };

  const confirmStartReview = (item: ReviewItem, blind: boolean) => {
    setPendingLaunch({
      title: `Start ${blind ? "Blind Review" : "Review"}?`,
      description: `Open "${item.title}" in a new Coach thread for a ${
        blind ? "blind cold recall" : "guided review"
      }.`,
      confirmLabel: "Start Session",
      action: () => void handleStartReview(item, blind),
    });
  };

  const confirmStartQuest = (
    questId: string,
    patternId: string,
    title: string,
    blind = false
  ) => {
    setPendingLaunch({
      title: `Start ${blind ? "Blind Review" : "Practice"}?`,
      description: `Open "${title}" in a new Coach thread${
        blind ? " (Blind Mode, blank recall slate)" : " with the Python Code Workbench"
      }.`,
      confirmLabel: "Start Session",
      action: () => void handleStartQuest(questId, patternId, title, blind),
    });
  };

  const confirmLearnPattern = (patternId: string, patternName: string) => {
    setPendingLaunch({
      title: `Learn ${patternName}?`,
      description: `Start a new Coach thread to learn "${patternName}" from first principles.`,
      confirmLabel: "Start Session",
      action: () => void handleLearnPattern(patternId, patternName),
    });
  };

  const handleReviewCode = (questTitle: string, code: string) => {
    void sendMessage(
      `Please review my current Python solution for "${questTitle}" Socratically (edge cases, invariant, complexity — don't hand me a full rewrite unless I'm stuck):\n\n\`\`\`python\n${code}\n\`\`\``
    );
  };

  const handleDebugWithCoach = (
    questTitle: string,
    code: string,
    run: RunSolutionResponse
  ) => {
    const firstFail = run.cases.find((c) => !c.passed);
    const failureDetail = firstFail
      ? `Failing case "${firstFail.name}": input=${firstFail.input_preview}, expected=${firstFail.expected}, got=${firstFail.actual}${firstFail.error ? `, error=${firstFail.error}` : ""}`
      : run.stderr || "Script returned a runtime error or timeout.";
    void sendMessage(
      `My solution for "${questTitle}" failed local tests.\n${failureDetail}\n\nGuide me with one focused Socratic question to find the bug myself:\n\n\`\`\`python\n${code}\n\`\`\``
    );
  };

  const handleMarkSolved = async (questId: string, hintsUsed: number) => {
    const res = await api.recordSolve(
      { quest_id: questId, success: true, hints_used: hintsUsed, source },
      `solve-${questId}-${Date.now()}`
    );
    invalidateProgress();
    const nextReview =
      (dashboardQuery.data?.review_batch.today || []).find(
        (r) => r.quest_id !== questId
      ) || null;
    const label = hintsUsed === 0 ? "Cold Verified" : `${hintsUsed} hints`;
    setRepClosure({
      headline: res.already_completed
        ? `${res.title} already logged`
        : `Logged "${res.title}" (${label})`,
      detail: `Pattern mastery ${res.pattern_progress}%`,
      nextReview,
    });
  };

  const handleRecordReview = async (
    questId: string,
    success: boolean,
    hintsUsed: number,
    days?: number
  ) => {
    const res = await api.recordReview(
      {
        quest_id: questId,
        success,
        hints_used: hintsUsed,
        next_review_in_days: days ?? null,
      },
      `review-${questId}-${Date.now()}`
    );
    invalidateProgress();
    const nextReview =
      (dashboardQuery.data?.review_batch.today || []).find(
        (r) => r.quest_id !== questId
      ) || null;
    setRepClosure({
      headline: success ? "Cold recall logged" : "Queued for quick re-review",
      detail: res.memory_summary
        ? `${res.memory_summary} · Next due ${res.next_review_date}`
        : `Next due ${res.next_review_date}`,
      nextReview,
    });
  };

  const handleFinishSession = async () => {
    if (!activeSession) return;
    setFinishing(true);
    try {
      const res = await api.finishSession(activeSession.id);
      invalidateProgress();
      notify(
        res.takeaways.length > 0
          ? `Saved ${res.takeaways.length} key takeaway(s) to Pattern notes`
          : "Session wrapped up",
        "success"
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : "Could not finish session", "error");
    } finally {
      setFinishing(false);
    }
  };

  const canPassRecall =
    learnerTurnsCount >= 1 ||
    (activeSession?.current_quest !== null &&
      runPassedForQuest === activeSession?.current_quest);

  return (
    <div className="h-full flex flex-col">
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>

      <TopBar
        view={view}
        onChangeView={setView}
        dueCount={dashboardQuery.data?.review_batch.today.length ?? 0}
        drawerOpen={drawerOpen}
        onToggleDrawer={() => setDrawerOpen((o) => !o)}
        hasTrace={Boolean(visualTrace)}
        onOpenSessions={() => setSessionsOpen(true)}
        onNewSession={() => {
          void startFreshSession({ mode: "greeting" });
          setView("coach");
        }}
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
        mode={activeSession?.mode || "greeting"}
        blindMode={Boolean(activeSession?.blind_mode)}
        onToggleBlindMode={() => void handleToggleBlindMode()}
        sessionStartedAt={sessionStartedAt}
      />

      <main id="main-content" className="flex-1 min-h-0 flex flex-col">
        {view === "coach" ? (
          <CoachView
            messages={messages}
            briefing={briefing}
            dashboard={dashboardQuery.data}
            source={source}
            aiStatus={aiStatus}
            streaming={streaming}
            streamingText={streamingText}
            streamingThinking={streamingThinking}
            streamingTools={streamingTools}
            onSendMessage={(text) => void sendMessage(text)}
            onQnaAnswer={handleQnaAnswer}
            onStopStreaming={handleStopStreaming}
            onStartSuggestedReview={() => void handleStartSuggestedReview()}
            onStartMock={() => void handleStartMock()}
            onPracticeFromDrill={(qid, pid, title) =>
              confirmStartQuest(qid, pid, title, true)
            }
            onDrillRecorded={invalidateProgress}
            onFinishSession={() => void handleFinishSession()}
            onFinishMock={handleFinishMock}
            finishing={finishing}
            repClosure={repClosure}
            onDismissRepClosure={() => {
              setRepClosure(null);
              if (messages.length >= 2) {
                void handleFinishSession();
              }
            }}
            onChainNextReview={(item) => {
              setRepClosure(null);
              void handleStartReview(item, true);
            }}
            drawerOpen={drawerOpen}
            onCloseDrawer={() => setDrawerOpen(false)}
            activeQuestId={activeSession?.current_quest ?? null}
            blindMode={Boolean(activeSession?.blind_mode)}
            onRevealPattern={() => void handleToggleBlindMode()}
            mode={activeSession?.mode || "greeting"}
            canPassRecall={canPassRecall}
            theme={theme}
            drawerTab={drawerTab}
            onChangeDrawerTab={setDrawerTab}
            visualTrace={visualTrace}
            renderTrace={(trace) => <VisualTraceDrawer trace={trace} />}
            onReviewCode={handleReviewCode}
            onDebugWithCoach={handleDebugWithCoach}
            onMarkSolved={handleMarkSolved}
            onRecordReview={handleRecordReview}
            onNotify={notify}
            onRunPassed={() =>
              setRunPassedForQuest(activeSession?.current_quest ?? null)
            }
          />
        ) : (
          <ProgressView
            subTab={subTab}
            onChangeSubTab={setSubTab}
            source={source}
            onChangeSource={setSource}
            dashboard={dashboardQuery.data}
            schedule={scheduleQuery.data}
            patterns={patternsQuery.data?.patterns || []}
            matrix={matrixQuery.data}
            onUpdateInterviewDate={async (iso) => {
              await api.updateInterviewDate(iso);
              invalidateProgress();
              notify(
                iso ? `Interview target set to ${iso}` : "Interview date cleared",
                "success"
              );
            }}
            onStartReview={(item, blind) => confirmStartReview(item, blind)}
            onStartQuest={(qid, pid, title, blind) =>
              confirmStartQuest(qid, pid, title, blind)
            }
            onLearnPattern={(pid, pname) => confirmLearnPattern(pid, pname)}
            onReschedule={async (qid, days) => {
              const r = await api.rescheduleReview({
                quest_id: qid,
                days_from_now: days,
              });
              invalidateProgress();
              notify(`Rescheduled to ${r.next_review_date}`, "info");
            }}
            onAddTakeaway={async (pid, takeaway, pitfall) => {
              await api.addTakeaway(pid, { takeaway, pitfall });
              invalidateProgress();
              notify("Takeaway saved", "success");
            }}
            onDeleteTakeaway={async (pid, tid) => {
              await api.deleteTakeaway(pid, tid);
              invalidateProgress();
              notify("Takeaway removed", "info");
            }}
            onDrillRecorded={invalidateProgress}
            onNotify={notify}
          />
        )}
      </main>

      <SessionsDrawer
        open={sessionsOpen}
        onClose={() => setSessionsOpen(false)}
        sessions={sessionsQuery.data?.sessions || []}
        activeSessionId={activeSession?.id ?? null}
        onSelectSession={(id) => void loadSession(id)}
        onNewSession={() => {
          void startFreshSession({ mode: "greeting" });
          setView("coach");
        }}
      />

      <ConfirmDialog
        open={pendingLaunch !== null}
        title={pendingLaunch?.title || "Start new Coach session?"}
        description={pendingLaunch?.description || ""}
        detail="Creates a new Coach thread and invokes the AI Coach."
        confirmLabel={pendingLaunch?.confirmLabel || "Start Session"}
        onCancel={() => setPendingLaunch(null)}
        onConfirm={() => {
          const run = pendingLaunch?.action;
          setPendingLaunch(null);
          run?.();
        }}
      />

      <Toast message={toast?.message ?? null} tone={toast?.tone} />
    </div>
  );
}
