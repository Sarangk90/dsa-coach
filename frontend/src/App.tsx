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
  StudyBudget,
  SurfaceView,
  VisualTracePayload,
} from "./api/types";
import { SessionsDrawer } from "./components/SessionsDrawer";
import { Toast } from "./components/Toast";
import { TopBar } from "./components/TopBar";
import { CoachView, type RepClosureBanner } from "./features/coach/CoachView";
import { VisualTraceDrawer } from "./features/coach/VisualTraceDrawer";
import { ProgressView } from "./features/progress/ProgressView";

function readInitialUrlState(): { view: SurfaceView; tab: ProgressSubTab } {
  const params = new URLSearchParams(window.location.search);
  const v = params.get("view") === "progress" ? "progress" : "coach";
  const tParam = params.get("tab");
  const tab: ProgressSubTab =
    tParam === "patterns" || tParam === "matrix" ? tParam : "up_next";
  return { view: v, tab };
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

export function App() {
  const queryClient = useQueryClient();
  const initialUrl = readInitialUrlState();

  const [view, setView] = useState<SurfaceView>(initialUrl.view);
  const [subTab, setSubTab] = useState<ProgressSubTab>(initialUrl.tab);
  const [source, setSource] = useState<CurriculumSource>("fast_track");
  const [theme, setTheme] = useState<"light" | "dark">(readInitialTheme);

  const [bootReady, setBootReady] = useState(false);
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

  const [toast, setToast] = useState<{
    message: string;
    tone: "info" | "success" | "error";
  } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const activeSessionIdRef = useRef<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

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

  // Sync URL query params
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    params.set("view", view);
    if (view === "progress") {
      params.set("tab", subTab);
    } else {
      params.delete("tab");
    }
    const nextUrl = `${window.location.pathname}?${params.toString()}`;
    window.history.replaceState(null, "", nextUrl);
  }, [view, subTab]);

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
      setSessionStartedAt(opts?.time_budget_mins ? Date.now() : null);
      const b = await api.getBriefing(created.id);
      if (activeSessionIdRef.current === created.id) {
        setBriefing(b);
      }
      void queryClient.invalidateQueries({ queryKey: ["sessions"] });
      return created;
    },
    [queryClient]
  );

  useEffect(() => {
    let cancelled = false;
    api
      .bootstrap()
      .then(async () => {
        if (cancelled) return;
        setBootReady(true);
        await startFreshSession({ mode: "greeting" });
      })
      .catch((err: Error) => {
        if (!cancelled) notify(err.message, "error");
      });
    return () => {
      cancelled = true;
    };
  }, [startFreshSession, notify]);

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

  const loadSession = useCallback(
    async (sessionId: string) => {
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
        setLearnerTurnsCount(Math.max(0, resumedUserTurns - 1));
        setRunPassedForQuest(null);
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
        if (res.session.current_quest) {
          setDrawerOpen(true);
        }
        setView("coach");
      } catch (err) {
        notify(err instanceof Error ? err.message : "Failed to load session", "error");
      }
    },
    [notify]
  );

  const sendMessage = useCallback(
    async (
      text: string,
      sessionOverride?: SessionDetail,
      options?: { isKickoff?: boolean }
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
      setMessages((prev) => [...prev, optimisticUser]);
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
                | { mode?: SessionMode; current_quest?: string | null; current_pattern?: string | null }
                | undefined;
              if (wf) {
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
                if (wf.current_quest) {
                  setDrawerOpen(true);
                }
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
    [activeSession, invalidateProgress, notify]
  );

  const handleStopStreaming = () => {
    abortRef.current?.abort();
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

  const handleLaunchBudgetSession = async (budget: StudyBudget) => {
    const dash = dashboardQuery.data;
    const dueToday = dash?.review_batch.today || [];
    const primaryDue = dueToday[0] || null;
    const nextUp = dash?.next_up || null;

    if (budget === "sprint_15") {
      if (primaryDue) {
        const sess = await startFreshSession({
          mode: "reviewing",
          pattern_id: primaryDue.pattern_id,
          quest_id: primaryDue.quest_id,
          blind_mode: true,
          time_budget_mins: 15,
        });
        setView("coach");
        await sendMessage(
          `15-minute Blind Sprint on "${primaryDue.title}". Don't name the pattern — quiz me verbally on the constraint signal, core invariant, and Big-O so I can complete a crisp rep in under 10 minutes.`,
          sess,
          { isKickoff: true }
        );
        return;
      }
      if (nextUp) {
        const sess = await startFreshSession({
          mode: "practicing",
          pattern_id: nextUp.pattern_id,
          quest_id: nextUp.quest_id,
          blind_mode: nextUp.blind_recommended,
          time_budget_mins: 15,
        });
        setView("coach");
        await sendMessage(
          `I have 15 minutes right now. Let's do a fast mental/verbal DIVE walkthrough on "${nextUp.title}" — help me derive the pattern trigger, invariant, and complexity quickly.`,
          sess,
          { isKickoff: true }
        );
        return;
      }
      const sess = await startFreshSession({
        mode: "reviewing",
        blind_mode: true,
        time_budget_mins: 15,
      });
      setView("coach");
      await sendMessage(
        "I have 15 minutes for a quick DSA sprint. Give me one blind pattern-recognition scenario and ask me to spot the constraint signal and invariant.",
        sess,
        { isKickoff: true }
      );
      return;
    }

    if (budget === "mock_45") {
      const targetQuestId = primaryDue?.quest_id || nextUp?.quest_id || null;
      const targetPatternId = primaryDue?.pattern_id || nextUp?.pattern_id || null;
      const targetTitle = primaryDue?.title || nextUp?.title || "a Google L6 DSA problem";
      const sess = await startFreshSession({
        mode: "simulating",
        pattern_id: targetPatternId,
        quest_id: targetQuestId,
        blind_mode: true,
        time_budget_mins: 45,
      });
      setView("coach");
      if (targetQuestId) {
        setDrawerOpen(true);
        setDrawerTab("code");
      }
      await sendMessage(
        `Start a realistic 45-minute Blind mock interview on "${targetTitle}". Act as a senior FAANG interviewer — hide the pattern, require clarifying questions + brute-force baseline before coding, and score me at the end.`,
        sess,
        { isKickoff: true }
      );
      return;
    }

    // deep_45
    const target = nextUp || (primaryDue
      ? {
          quest_id: primaryDue.quest_id,
          pattern_id: primaryDue.pattern_id,
          title: primaryDue.title,
          blind_recommended: true,
        }
      : null);
    if (target) {
      const sess = await startFreshSession({
        mode: "practicing",
        pattern_id: target.pattern_id,
        quest_id: target.quest_id,
        blind_mode: target.blind_recommended,
        time_budget_mins: 45,
      });
      setView("coach");
      setDrawerOpen(true);
      setDrawerTab("code");
      await sendMessage(
        `I have a 45-minute focused study block for "${target.title}". Walk me through DIVE into a clean Python implementation and edge-case check.`,
        sess,
        { isKickoff: true }
      );
    } else {
      const sess = await startFreshSession({
        mode: "practicing",
        time_budget_mins: 45,
      });
      setView("coach");
      await sendMessage(
        "I have 45 minutes for a deep DSA study session. Recommend my highest-leverage problem right now and kick off DIVE.",
        sess,
        { isKickoff: true }
      );
    }
  };

  const handleQuickAction = async (
    action: BriefingResponse["suggested_actions"][number]
  ) => {
    if (!activeSession) return;
    const updated = await api.updateSessionMode(activeSession.id, {
      mode: action.mode,
      pattern_id: action.pattern_id ?? activeSession.current_pattern,
      quest_id: action.quest_id ?? activeSession.current_quest,
      blind_mode: action.blind_mode ?? false,
    });
    setActiveSession(updated);
    if (action.quest_id) {
      setDrawerOpen(true);
      setDrawerTab("code");
    }
    await sendMessage(action.prompt, updated, { isKickoff: true });
  };

  const handleStartReview = async (item: ReviewItem, blind: boolean) => {
    const sess = await startFreshSession({
      mode: "reviewing",
      pattern_id: item.pattern_id,
      quest_id: item.quest_id,
      blind_mode: blind,
    });
    setView("coach");
    setDrawerOpen(true);
    setDrawerTab("code");
    const prompt = blind
      ? `Start a blind cold-recall review for "${item.title}" without naming its pattern. Ask me to state the pattern, core invariant, and complexity first.`
      : `Let's review "${item.title}". Ask me to recall the core invariant and edge cases.`;
    await sendMessage(prompt, sess, { isKickoff: true });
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
    setDrawerOpen(true);
    setDrawerTab("code");
    const prompt = blind
      ? `I'm reviewing "${title}" in blind mode. Don't reveal the pattern — ask me how I'd recognize it from the constraints first.`
      : `Let's practice "${title}". Guide me Socratically starting with the brute-force baseline and what bottleneck we can eliminate.`;
    await sendMessage(prompt, sess, { isKickoff: true });
  };

  const handleLearnPattern = async (patternId: string, patternName: string) => {
    const sess = await startFreshSession({
      mode: "learning",
      pattern_id: patternId,
      blind_mode: false,
    });
    setView("coach");
    await sendMessage(
      `Teach me the "${patternName}" pattern from first principles. Start with a quick diagnostic question to gauge what I already know.`,
      sess,
      { isKickoff: true }
    );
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
      detail: `Next due ${res.next_review_date}`,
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
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
        mode={activeSession?.mode || "greeting"}
        blindMode={Boolean(activeSession?.blind_mode)}
        onToggleBlindMode={() => void handleToggleBlindMode()}
        timeBudgetMins={activeSession?.time_budget_mins ?? null}
        sessionStartedAt={sessionStartedAt}
      />

      <main id="main-content" className="flex-1 min-h-0 flex flex-col">
        {view === "coach" ? (
          <CoachView
            messages={messages}
            briefing={briefing}
            dashboard={dashboardQuery.data}
            streaming={streaming}
            streamingText={streamingText}
            streamingThinking={streamingThinking}
            streamingTools={streamingTools}
            onSendMessage={(text) => void sendMessage(text)}
            onStopStreaming={handleStopStreaming}
            onQuickAction={(action) => void handleQuickAction(action)}
            onLaunchBudgetSession={(budget) => void handleLaunchBudgetSession(budget)}
            onFinishSession={() => void handleFinishSession()}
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
            onStartReview={(item, blind) => void handleStartReview(item, blind)}
            onStartQuest={(qid, pid, title, blind) =>
              void handleStartQuest(qid, pid, title, blind)
            }
            onLearnPattern={(pid, pname) => void handleLearnPattern(pid, pname)}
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

      <Toast message={toast?.message ?? null} tone={toast?.tone} />
    </div>
  );
}
