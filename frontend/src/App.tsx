import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, AttemptConflictError, streamChatTurn } from "./api/client";
import type {
  FinishOutcome,
  BriefingResponse,
  ChatMessage,
  CurriculumSource,
  ProgressSubTab,
  ReviewItem,
  RunSolutionResponse,
  MissSuggested,
  ResultCardData,
  SessionDetail,
  SessionResult,
  SessionMode,
  SurfaceView,
  VisualTracePayload,
} from "./api/types";
import { ConfirmDialog } from "./components/ConfirmDialog";
import { SessionsDrawer } from "./components/SessionsDrawer";
import { Toast } from "./components/Toast";
import { TopBar } from "./components/TopBar";
import { CoachView } from "./features/coach/CoachView";
import { MissSuggestion } from "./features/coach/MissSuggestion";
import { ResultCard } from "./features/coach/ResultCard";
import { stateLabel } from "./features/progress/MasteryBadge";
import type { QnaSubmissionMeta } from "./features/coach/MessageVisualizations";
import { VisualTraceDrawer } from "./features/coach/VisualTraceDrawer";
import { ProgressView } from "./features/progress/ProgressView";

function clockStart(s: SessionDetail) {
  return s.metadata.mock_started_at && !s.metadata.mock_finished_at
    ? Date.now() +
        Date.parse(s.metadata.mock_started_at) -
        Date.parse(s.server_time || new Date().toISOString())
    : null;
}

function readInitialUrlState(): {
  view: SurfaceView;
  tab: ProgressSubTab;
  sessionId: string | null;
} {
  const params = new URLSearchParams(window.location.search);
  const v = params.get("view") === "progress" ? "progress" : "coach";
  const tParam = params.get("tab");
  const tab: ProgressSubTab = tParam === "patterns" || tParam === "matrix" ? tParam : "up_next";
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

function groupTraces(items: { turn_id?: string | null; trace: VisualTracePayload }[]) {
  const byTurn: Record<string, VisualTracePayload[]> = Object.create(null);
  for (const item of items) if (item.turn_id) (byTurn[item.turn_id] ??= []).push(item.trace);
  return byTurn;
}

function drawerPreference(id: string, choice?: "closed" | "code" | "trace" | "auto") {
  try {
    const key = "workbench." + id;
    if (choice) sessionStorage.setItem(key, choice);
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

export function App() {
  const [reviewRequest, requestReview] = useState(0);
  const queryClient = useQueryClient();
  const initialUrl = readInitialUrlState();

  const [view, setView] = useState<SurfaceView>(initialUrl.view);
  const [subTab, setSubTab] = useState<ProgressSubTab>(initialUrl.tab);
  const [source, setSource] = useState<CurriculumSource>(readInitialSource);
  const [theme, setTheme] = useState<"light" | "dark">(readInitialTheme);

  const [bootReady, setBootReady] = useState(false);
  const [aiStatus, setAiStatus] = useState<{
    available: boolean;
    provider: string | null;
    message: string;
  } | null>(null);
  const [activeSession, setActiveSession] = useState<SessionDetail | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [briefing, setBriefing] = useState<BriefingResponse | null>(null);

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<"code" | "trace">("code");
  const [turnTraces, setTurnTraces] = useState<Record<string, VisualTracePayload[]>>({});
  const [visualTrace, setVisualTrace] = useState<VisualTracePayload | null>(null);
  const [sessionsOpen, setSessionsOpen] = useState(false);

  const [streaming, setStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [streamingThinking, setStreamingThinking] = useState("");
  const [streamingTools, setStreamingTools] = useState<string[]>([]);
  const [finishing, setFinishing] = useState(false);
  const [failedScore, setFailedScore] = useState<null | (() => void)>(null);
  const [recovered, setRecovered] = useState("");
  const requestSeq = useRef(0);
  const sourceRef = useRef(source);
  sourceRef.current = source;
  const pending = useRef(false);
  const [sessionStartedAt, setSessionStartedAt] = useState<number | null>(null);
  const [result, setResult] = useState<SessionResult | null>(null);
  const [missSuggested, setMissSuggested] = useState<MissSuggested | null>(null);
  const [pendingLaunch, setPendingLaunch] = useState<{
    title: string;
    description: string;
    silent?: boolean;
    confirmLabel?: string;
    action: () => void;
  } | null>(null);

  // A moved review changes today's suggestions, so the briefing must load again.
  const [briefingVersion, setBriefingVersion] = useState(0);
  const [toast, setToast] = useState<{
    message: string;
    tone: "info" | "success" | "error";
  } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const activeSessionIdRef = useRef<string | null>(null);
  const openDrawer = useCallback(() => {
    if (activeSessionIdRef.current) drawerPreference(activeSessionIdRef.current, "auto");
    setDrawerOpen(true);
  }, []);
  const toastTimerRef = useRef<number | null>(null);
  const initialSessionIdRef = useRef<string | null>(initialUrl.sessionId);

  const notify = useCallback((message: string, tone: "info" | "success" | "error" = "info") => {
    setToast({ message, tone });
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 3600);
  }, []);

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
      launch?: string;
      presented_refs?: string[];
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

      const seq = ++requestSeq.current;
      setBriefing(null);
      const created = await api.createSession({ ...opts, source: sourceRef.current });
      if (seq !== requestSeq.current) return created;
      activeSessionIdRef.current = created.id;
      setActiveSession(created);
      setMessages([]);
      setVisualTrace(null);
      setTurnTraces({});
      setDrawerTab("code");
      setResult(null);
      setDrawerOpen(false);
      setSessionStartedAt(clockStart(created));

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
        const seq = ++requestSeq.current;
        setBriefing(null);
        const res = await api.getSessionMessages(sessionId);
        if (seq !== requestSeq.current) return true;
        activeSessionIdRef.current = res.session.id;
        setActiveSession(res.session);
        setMessages(res.messages);
        setResult(null);
        setSessionStartedAt(clockStart(res.session));
        const history = groupTraces(res.visual_traces);
        const lastMessage = res.messages
          .filter((m) => m.role === "assistant" || m.role === "user")
          .at(-1);
        const latest =
          lastMessage?.turn_id &&
          (!res.session.metadata.review_queue ||
            lastMessage.attempt_key === res.session.current_quest)
            ? history[lastMessage.turn_id]?.at(-1)
            : undefined;
        setTurnTraces(history);
        setVisualTrace(latest ?? null);
        const preference = drawerPreference(res.session.id);
        setDrawerTab(latest && preference !== "code" ? "trace" : "code");
        setDrawerOpen(
          preference !== "closed" &&
            (Boolean(latest) ||
              Boolean(
                res.session.current_quest &&
                res.session.mode !== "reviewing" &&
                !res.session.metadata.mock_finished_at
              ))
        );
        if (switchView) {
          setView("coach");
        }
        return true;
      } catch (err) {
        if (switchView) {
          notify(err instanceof Error ? err.message : "Failed to load session", "error");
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

  useEffect(() => {
    if (!activeSession || activeSession.mode !== "greeting" || messages.length) return;
    setBriefing(null);
    const id = activeSession.id;
    let cancelled = false;
    const refresh = () => {
      void api
        .getBriefing(id, source)
        .then((b) => {
          if (!cancelled && activeSessionIdRef.current === id) setBriefing(b);
        })
        .catch(() => {});
    };
    refresh();
    window.addEventListener("focus", refresh);
    const interval = window.setInterval(refresh, 60000);
    return () => {
      cancelled = true;
      window.removeEventListener("focus", refresh);
      clearInterval(interval);
    };
  }, [source, activeSession?.id, messages.length, activeSession?.mode, briefingVersion]);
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

  // The open attempt, for the explanation ticks. This request changes nothing.
  const attemptQuery = useQuery({
    queryKey: ["attempt", activeSession?.id, activeSession?.current_quest],
    queryFn: () => api.currentAttempt(activeSession!.id),
    enabled: bootReady && Boolean(activeSession?.current_quest),
  });

  const invalidateProgress = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ["attempt"] });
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
      options?: { isKickoff?: boolean; includeOpening?: boolean; preference?: boolean }
    ) => {
      const targetSession = sessionOverride || activeSession;
      if (!targetSession || targetSession.metadata.mock_finished_at) return;
      const targetSessionId = targetSession.id;
      activeSessionIdRef.current = targetSessionId;

      const turnId = crypto.randomUUID();
      turnSeqRef.current += 1;
      setResult(null);
      setMissSuggested(null);
      setRecovered("");

      const optimisticUser: ChatMessage = {
        id: `local-${Date.now()}`,
        attempt_key: targetSession.current_quest,
        turn_id: turnId,
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => {
        // Keep the proactive Coach opening visible as Turn 0 when user sends Turn 1.
        if (prev.length === 0 && options?.includeOpening !== false && briefing?.opening_message) {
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
      let receivedTrace = false;
      let teaching = targetSession.metadata.review_queue?.some(
        (item) => item.key === targetSession.current_quest && item.activity === "relearning"
      );

      try {
        await streamChatTurn(targetSessionId, text, {
          turnId,
          source: sourceRef.current,
          attemptKey: targetSession.metadata.review_queue ? targetSession.current_quest : undefined,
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
              const trace = ev.data as unknown as VisualTracePayload;
              receivedTrace = true;
              setTurnTraces((prev) => ({ ...prev, [turnId]: [...(prev[turnId] ?? []), trace] }));
              if (teaching && !/workbench|open (the )?(trace|visualization)/i.test(text)) return;
              setVisualTrace(trace);
              openDrawer();
              setDrawerTab("trace");
            } else if (ev.event === "state_updated") {
              if (ev.data.review_paused)
                notify(
                  "Reviews are paused. No miss was saved. Resume reviews to mark this as missed.",
                  "info"
                );
              if (ev.data.review_error)
                notify("Review wasn’t saved. Retry from review details.", "error");
              const practice = ev.data.practice as SessionDetail | undefined;
              if (
                practice &&
                (ev.data.turn_id !== turnId ||
                  practice.id !== targetSessionId ||
                  practice.current_quest !== targetSession.current_quest)
              )
                return;
              if (
                practice &&
                ev.data.version === 1 &&
                ev.data.turn_id === turnId &&
                practice.id === targetSessionId &&
                practice.current_quest === targetSession.current_quest
              ) {
                teaching = practice.metadata.review_queue?.some(
                  (item) => item.key === practice.current_quest && item.activity === "relearning"
                );
                setActiveSession((prev) =>
                  prev?.id === targetSessionId && prev.current_quest === practice.current_quest
                    ? practice
                    : prev
                );
              }
              const track = ev.data.curriculum_mode;
              if (track === "fast_track" || track === "neetcode_150") setSource(track);
              const wf = ev.data.workflow_state as
                | {
                    mode?: SessionMode;
                    launch?: string;
                    presented_refs?: string[];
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
                          wf.current_quest !== undefined ? wf.current_quest : prev.current_quest,
                        current_pattern:
                          wf.current_pattern !== undefined
                            ? wf.current_pattern
                            : prev.current_pattern,
                      }
                    : prev
                );
                if (ev.data.open_workbench === true && !receivedTrace) {
                  openDrawer();
                  setDrawerTab("code");
                }
              }
              const repLogged = ev.data.rep_logged as
                | {
                    kind?: "review" | "solve";
                    quest_id?: string;
                    title?: string;
                    next_review_date?: string | null;
                    message?: string;
                    card?: ResultCardData | null;
                  }
                | undefined;
              if (ev.data.miss_suggested)
                setMissSuggested(ev.data.miss_suggested as MissSuggested);
              if (repLogged?.quest_id) {
                setResult({
                  questId: repLogged.quest_id,
                  status: "recorded",
                  message: repLogged.message || "Progress updated.",
                  detail: repLogged.title || "",
                  card: repLogged.card ?? null,
                });
              }
              invalidateProgress();
            } else if (ev.event === "error") {
              throw new Error(String(ev.data.message || "AI stream error"));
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
              id: turnId,
              attempt_key: targetSession.current_quest,
              turn_id: turnId,
              role: "assistant",
              content: finalContent,
              thinking: finalThinking || null,
              created_at: new Date().toISOString(),
            },
          ]);
        }
        if (targetSession.metadata.review_queue) {
          const saved = await api.getSessionMessages(targetSessionId);
          if (activeSessionIdRef.current === targetSessionId) {
            setActiveSession(saved.session);
            if (saved.messages.some((m) => m.turn_id === turnId && m.role === "assistant"))
              setMessages(saved.messages);
          }
        }
        invalidateProgress();
      } catch (err) {
        if (activeSessionIdRef.current !== targetSessionId) return;
        const status = await api
          .turn(targetSessionId, turnId)
          .then((r) => r.status)
          .catch(() => "unknown");
        if (activeSessionIdRef.current !== targetSessionId) return;
        const saved = await api.getSessionMessages(targetSessionId).catch(() => null);
        if (saved && activeSessionIdRef.current === targetSessionId) {
          setMessages(saved.messages);
          const history = groupTraces(saved.visual_traces);
          setTurnTraces(history);
          const recoveredTrace = history[turnId]?.at(-1);
          if (recoveredTrace) {
            setVisualTrace(recoveredTrace);
            openDrawer();
            setDrawerTab("trace");
          }
          setActiveSession(saved.session);
          invalidateProgress();
        }
        if (status !== "completed" && status !== "in_progress") setRecovered(text);
        if (status !== "completed")
          notify(
            status === "in_progress"
              ? "Coach is still working. Reopen this session to check."
              : status === "cancelled"
                ? "Response stopped"
                : err instanceof Error
                  ? err.message
                  : "Chat interrupted",
            "info"
          );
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

  const turnSeqRef = useRef(0);
  const attemptRef = useRef(activeSession?.current_quest);
  useEffect(() => {
    attemptRef.current = activeSession?.current_quest;
    setFailedScore(null);
  }, [activeSession?.id, activeSession?.current_quest]);

  const handleQnaAnswer = (answer: string, meta?: QnaSubmissionMeta): boolean | Promise<boolean> => {
    if (
      meta?.patternId &&
      typeof meta.correct === "boolean" &&
      (!activeSession?.metadata.review_queue ||
        (activeSession.metadata.warmup_state === "active" &&
          activeSession.metadata.review_queue.some(
            (a) => a.key === activeSession.current_quest && a.status === "pending" && !a.activity
          )))
    ) {
      const payload = {
        pattern_id: meta.patternId,
        correct: meta.correct,
        quest_id: activeSession?.current_quest,
        session_id: activeSession?.id,
      };
      const key = meta.key || crypto.randomUUID();
      // A queued answer may itself close the review. Save recognition first
      // so a late response cannot credit the next attempt or double count it.
      const queued = !!activeSession?.metadata.review_queue;
      const capturedTurnSeq = turnSeqRef.current;
      const stillCurrent = () =>
        activeSessionIdRef.current === payload.session_id &&
        attemptRef.current === payload.quest_id;
      const save = async (isRetry: boolean): Promise<boolean> => {
        if (!stillCurrent()) return false;
        setFailedScore(null);
        try {
          await api.recordPatternDrill(payload, key);
        } catch (err) {
          if (!stillCurrent()) return false;
          if (err instanceof AttemptConflictError) {
            notify("This check has expired. Reload to see the current question.", "info");
            return false;
          }
          setFailedScore(() => () => void save(true));
          return true;
        }
        invalidateProgress();
        if (
          queued &&
          stillCurrent() &&
          (!isRetry || (turnSeqRef.current === capturedTurnSeq && !abortRef.current))
        ) {
          void sendMessage(answer);
        }
        return true;
      };
      if (queued) return save(false);
      void save(false);
    }
    void sendMessage(answer, undefined, { preference: meta?.preference });
    return true;
  };

  const handleToggleBlindMode = async () => {
    if (!activeSession) return;
    if (activeSession.metadata.mock_started_at) return;
    if (activeSession.metadata.review_queue) {
      if (activeSession.blind_mode) await act("reveal");
      return;
    }
    const nextBlind = !activeSession.blind_mode;
    try {
      const updated = await api.updateSessionMode(activeSession.id, {
        mode: activeSession.mode,
        pattern_id: activeSession.current_pattern,
        quest_id: activeSession.current_quest,
        blind_mode: nextBlind,
      });
      setActiveSession(updated);
      if (nextBlind) {
        setVisualTrace(null);
        setTurnTraces({});
        setDrawerTab("code");
      }
      notify(
        nextBlind ? "Blind Mode on — pattern labels hidden" : "Blind Mode off — pattern revealed",
        "info"
      );
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to toggle blind mode", "error");
    }
  };

  const act = async (action: string) => {
    if (!activeSession || pending.current) return;
    pending.current = true;
    try {
      const id = activeSession.id;
      const updated =
        action === "debrief"
          ? await api.finishMock(id)
          : await api.action(id, action, activeSession.current_quest);
      if (activeSessionIdRef.current !== id) return;
      if (action === "skip_today") {
        await startFreshSession();
        invalidateProgress();
        return;
      }
      setActiveSession(updated);
      setSessionStartedAt(clockStart(updated));
      invalidateProgress();
      if (updated.current_quest !== activeSession.current_quest) {
        setVisualTrace(null);
        setDrawerOpen(false);
        setDrawerTab("code");
        await sendMessage("Let’s review " + updated.display_title + ".", updated, {
          isKickoff: true,
          includeOpening: false,
        });
      } else if (action === "assist")
        await sendMessage("Give me one small nudge.", updated, { isKickoff: true });
    } catch (err) {
      notify((err as Error).message, "error");
      if (action === "debrief") await loadSession(activeSession.id);
    } finally {
      pending.current = false;
    }
  };

  const handleStartSuggestedReview = async (
    single: boolean,
    fromProgress = false,
    extra = false
  ) => {
    if (!activeSession || pending.current) return;
    pending.current = true;
    try {
      const b = fromProgress ? await api.getBriefing(activeSession.id, source) : briefing;
      if (b?.resume_target && !extra) {
        await loadSession(b.resume_target.id);
        return;
      }
      const items = b?.review_plan?.items || [];
      const first = extra ? b?.extra_review : items[0];
      if (!first) {
        notify("Refresh to see the current suggestions.", "info");
        return;
      }
      const args = {
        mode: "reviewing" as const,
        source,
        blind_mode: true,
        quest_id: first.quest_id,
        launch: extra ? "extra" : single ? "one" : "full",
        presented_refs: items.map((i) => i.quest_id),
      };
      const updated = fromProgress
        ? await startFreshSession(args)
        : await api.updateSessionMode(activeSession.id, args);
      if (!fromProgress && updated.id !== activeSession.id) {
        await loadSession(updated.id);
        return;
      }
      setActiveSession(updated);
      setView("coach");
      setBriefing(null);
      await sendMessage(
        single
          ? "Let's review only " + first.title + " today, then stop."
          : "Let's review " + first.title + ".",
        updated,
        { isKickoff: true, includeOpening: false }
      );
    } catch (err) {
      notify((err as Error).message, "error");
    } finally {
      pending.current = false;
    }
  };

  const handleStartMock = async () => {
    if (pending.current) return;
    pending.current = true;
    try {
      const sess = await startFreshSession({
        mode: "simulating",
        launch: "mock",
        blind_mode: true,
        time_budget_mins: 45,
      });
      setView("coach");
      openDrawer();
      setDrawerTab("code");
      await sendMessage("Let's start a blind mock interview.", sess, {
        isKickoff: true,
        includeOpening: false,
      });
    } catch (err) {
      notify((err as Error).message, "error");
    } finally {
      pending.current = false;
    }
  };
  const handleFinishMock = () => void act("debrief");

  const handleStartReview = async (item: ReviewItem, blind: boolean) => {
    const sess = await startFreshSession({
      mode: "reviewing",
      pattern_id: item.pattern_id,
      quest_id: item.quest_id,
      blind_mode: blind,
    });
    setView("coach");
    await sendMessage(
      blind ? `Let's do a blind cold recall on ${item.title}.` : `Let's review ${item.title}.`,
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
    let sess: SessionDetail;
    try {
      sess = await startFreshSession({
        mode: blind ? "reviewing" : "practicing",
        pattern_id: patternId,
        quest_id: questId,
        blind_mode: blind,
      });
    } catch (err) {
      notify((err as Error).message, "error");
      setBriefingVersion((n) => n + 1); // show the opening screen again
      return;
    }
    setView("coach");
    if (!blind) {
      // Practice starts without a model call. The learner writes first.
      openDrawer();
      setDrawerTab("code");
      return;
    }
    await sendMessage(`Let's do a blind review on ${title}.`, sess, {
      isKickoff: true,
      includeOpening: false,
    });
  };

  const handleLearnPattern = async (patternId: string, patternName: string) => {
    const sess = await startFreshSession({
      mode: "learning",
      pattern_id: patternId,
      blind_mode: false,
    });
    setView("coach");
    await sendMessage(`Teach me ${patternName} from first principles.`, sess, {
      isKickoff: true,
      includeOpening: false,
    });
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

  const confirmStartQuest = (questId: string, patternId: string, title: string, blind = false) => {
    setPendingLaunch({
      title: `Start ${blind ? "Blind Review" : "Practice"}?`,
      description: `Open "${title}" in a new Coach thread${
        blind ? " (Blind Mode, blank recall slate)" : " with the Python Code Workbench"
      }.`,
      confirmLabel: "Start Session",
      silent: !blind,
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

  const handleDebugWithCoach = (questTitle: string, code: string, run: RunSolutionResponse) => {
    const firstFail = run.cases.find((c) => !c.passed);
    const failureDetail = firstFail
      ? `Failing case "${firstFail.name}": input=${firstFail.input_preview}, expected=${firstFail.expected}, got=${firstFail.actual}${firstFail.error ? `, error=${firstFail.error}` : ""}`
      : run.stderr || "Script returned a runtime error or timeout.";
    void sendMessage(
      `My solution for "${questTitle}" failed local tests.\n${failureDetail}\n\nGuide me with one focused Socratic question to find the bug myself:\n\n\`\`\`python\n${code}\n\`\`\``
    );
  };

  /** The learner says the attempt is over. The server decides what it is worth. */
  const handleFinish = async (outcome: FinishOutcome, attemptId?: string) => {
    if (!activeSession?.current_quest || pending.current) return null;
    pending.current = true;
    const { id, current_quest } = activeSession;
    try {
      const attempt =
        attemptId ??
        (await api.openAttempt({ quest_id: current_quest, session_id: id, source })).id;
      const res = await api.finishAttempt(attempt, outcome);
      invalidateProgress();
      const saved = await api.getSessionMessages(id);
      if (activeSessionIdRef.current !== id) return res;
      setActiveSession(saved.session);
      const proven = res.credit && res.credit !== "self_reported";
      setResult({
        questId: current_quest,
        status: res.status,
        message: res.message,
        detail: proven ? stateLabel(res.state) : "",
        card: res.card,
      });
      return res;
    } catch (err) {
      notify((err as Error).message, "error");
      return null;
    } finally {
      pending.current = false;
    }
  };

  /** What "Continue" does after this result. */
  const onward = () => {
    if (result?.status !== "recorded")
      return { label: "Keep going", run: () => setResult(null) };
    const meta = activeSession?.metadata;
    if (
      meta?.warmup_state === "active" &&
      meta.review_queue?.some((item) => item.status === "pending")
    )
      return { label: "Continue", run: () => void act("next") };
    // The suggestion is stale until the dashboard has loaded this result.
    const next = dashboardQuery.isFetching ? null : dashboardQuery.data?.next_up;
    if (next?.kind !== "practice" || next.quest_id === result.questId) return null;
    return {
      label: "Continue",
      run: () => void handleStartQuest(next.quest_id, next.pattern_id, next.title),
    };
  };

  // The question is about one problem, so a result or another problem closes it.
  useEffect(() => {
    setMissSuggested(null);
  }, [activeSession?.id, activeSession?.current_quest]);
  useEffect(() => {
    if (result?.status === "recorded") setMissSuggested(null);
  }, [result]);

  const handleShowSolution = async (attemptId: string) => {
    try {
      await api.showSolution(attemptId);
      await sendMessage("Show me the solution.");
    } catch (err) {
      notify((err as Error).message, "error");
    }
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

  return (
    <div className="h-full flex flex-col">
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>

      <TopBar
        review={
          activeSession?.metadata.review_queue && !activeSession.metadata.mock_started_at
            ? {
                left: activeSession.metadata.review_queue.filter((x) => x.status === "pending")
                  .length,
                done: activeSession.metadata.warmup_state === "done",
                open: () => requestReview((n) => n + 1),
              }
            : undefined
        }
        view={view}
        onChangeView={setView}
        dueCount={dashboardQuery.data?.review_batch.today.length ?? 0}
        sessionReady={Boolean(activeSession)}
        drawerOpen={drawerOpen}
        onToggleDrawer={() => {
          if (activeSession) drawerPreference(activeSession.id, drawerOpen ? "closed" : drawerTab);
          setDrawerOpen(!drawerOpen);
        }}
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
            reviewRequest={reviewRequest}
            key={activeSession?.id}
            session={activeSession}
            onAction={act}
            recovered={recovered}
            clearRecovered={() => setRecovered("")}
            retryScore={failedScore}
            onMore={() => void handleStartSuggestedReview(true, false, true)}
            onResume={(id) => void loadSession(id)}
            messages={messages}
            briefing={briefing}
            dashboard={dashboardQuery.data}
            source={source}
            aiStatus={aiStatus}
            streaming={streaming}
            streamingText={streamingText}
            streamingThinking={streamingThinking}
            streamingTools={streamingTools}
            onSendMessage={(text) =>
              /^(please )?(start (a )?|let.s (do|start) (a )?)?(blind )?(mock interview( me)?|mock me|interview me)( (right )?now)?(,? please)?[.!?]*$/i.test(
                text.trim()
              )
                ? void handleStartMock()
                : void sendMessage(text)
            }
            onQnaAnswer={handleQnaAnswer}
            onStopStreaming={handleStopStreaming}
            onStartSuggestedReview={(single) => void handleStartSuggestedReview(single)}
            onStartMock={() => void handleStartMock()}
            onStartPractice={(next) =>
              void handleStartQuest(next.quest_id, next.pattern_id, next.title)
            }
            onPracticeFromDrill={(qid, pid, title) => confirmStartQuest(qid, pid, title, true)}
            onDrillRecorded={invalidateProgress}
            onFinishSession={() => void handleFinishSession()}
            onFinishMock={handleFinishMock}
            finishing={finishing}
            result={
              result && (
                <ResultCard
                  result={result}
                  onward={onward()}
                  onDone={() => void startFreshSession({ mode: "greeting" })}
                  onDismiss={() => setResult(null)}
                />
              )
            }
            finished={result}
            missPrompt={
              missSuggested && (
                <MissSuggestion
                  label={missSuggested.label}
                  onKeepTrying={() => setMissSuggested(null)}
                  onMiss={() => void handleFinish("missed", missSuggested.attempt_id)}
                />
              )
            }
            points={attemptQuery.data?.points ?? []}
            drawerOpen={drawerOpen}
            onCloseDrawer={() => {
              if (activeSession) drawerPreference(activeSession.id, "closed");
              setDrawerOpen(false);
            }}
            activeQuestId={activeSession?.current_quest ?? null}
            blindMode={Boolean(activeSession?.blind_mode)}
            onRevealPattern={() => void handleToggleBlindMode()}
            mode={activeSession?.mode || "greeting"}
            theme={theme}
            drawerTab={drawerTab}
            onOpenEditor={() => {
              openDrawer();
              setDrawerTab("code");
            }}
            onChangeDrawerTab={(tab) => {
              if (activeSession) drawerPreference(activeSession.id, tab);
              setDrawerTab(tab);
            }}
            turnTraces={turnTraces}
            onOpenTrace={(trace) => {
              setVisualTrace(trace);
              setDrawerTab("trace");
              openDrawer();
            }}
            visualTrace={visualTrace}
            renderTrace={(trace) => <VisualTraceDrawer trace={trace} />}
            onReviewCode={handleReviewCode}
            onDebugWithCoach={handleDebugWithCoach}
            onFinish={handleFinish}
            onShowSolution={handleShowSolution}
            onNotify={notify}
            onRunPassed={() => {
              setMissSuggested(null);
              if (activeSession?.metadata.review_queue)
                setActiveSession((prev) =>
                  prev?.id === activeSession.id
                    ? {
                        ...prev,
                        metadata: {
                          ...prev.metadata,
                          review_queue: prev.metadata.review_queue?.map((item) =>
                            item.key === activeSession.current_quest &&
                            item.activity === "relearning"
                              ? { ...item, tested: true }
                              : item
                          ),
                        },
                      }
                    : prev
                );
            }}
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
              notify(iso ? `Interview target set to ${iso}` : "Interview date cleared", "success");
            }}
            onStartReview={(item, blind, batch) =>
              batch ? void handleStartSuggestedReview(false, true) : confirmStartReview(item, blind)
            }
            onStartQuest={(qid, pid, title, blind) => confirmStartQuest(qid, pid, title, blind)}
            onLearnPattern={(pid, pname) => confirmLearnPattern(pid, pname)}
            onReschedule={async (qid, days) => {
              const r = await api.rescheduleReview({
                quest_id: qid,
                days_from_now: days,
              });
              invalidateProgress();
              setBriefingVersion((n) => n + 1);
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
        detail={
          pendingLaunch?.silent
            ? "Creates a new Coach thread. The coach answers when you write."
            : "Creates a new Coach thread and invokes the AI Coach."
        }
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
