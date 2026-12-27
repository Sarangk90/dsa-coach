import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bug,
  CheckCircle2,
  ChevronDown,
  ExternalLink,
  Eye,
  FileCode2,
  Play,
  RotateCcw,
  Workflow,
  Save,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import { api, ConflictError, isRemote } from "../../api/client";
import type {
  AttemptView,
  CurriculumSource,
  FinishOutcome,
  FinishResult,
  SessionResult,
  RunSolutionResponse,
  SessionMode,
  SolutionResponse,
  VisualTracePayload,
} from "../../api/types";
import { PythonCodeEditor } from "./PythonCodeEditor";

interface CodeDrawerProps {
  snippet: { text: string; quest: string | null } | null;
  onConsumed: () => void;
  open: boolean;
  onClose: () => void;
  questId: string | null;
  blindMode: boolean;
  onRevealPattern: () => void;
  mode: SessionMode;
  source: CurriculumSource;
  theme: "light" | "dark";
  activeTab: "code" | "trace";
  onChangeTab: (tab: "code" | "trace") => void;
  visualTrace: VisualTracePayload | null;
  renderTrace?: (trace: VisualTracePayload) => React.ReactNode;
  onReviewCode: (questTitle: string, code: string) => void;
  onDebugWithCoach: (questTitle: string, code: string, run: RunSolutionResponse) => void;
  onFinish: (outcome: FinishOutcome, attemptId?: string) => Promise<FinishResult | null>;
  /** The result, when this drawer covers the conversation. */
  result: React.ReactNode;
  finished: SessionResult | null;
  onShowSolution: (attemptId: string) => Promise<void>;
  onFinishMock?: () => void;
  onNotify: (msg: string, tone?: "info" | "success" | "error") => void;
  sessionId?: string;
  attempt: boolean;
  resolved: boolean;
  onRunPassed?: () => void;
}

function renderInlineCode(text: string) {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) =>
    part.startsWith("`") && part.endsWith("`") && part.length > 2 ? (
      <code
        key={idx}
        className="font-mono text-[0.74rem] px-1 py-0.5 rounded"
        style={{
          backgroundColor: "var(--bg-subtle)",
          color: "var(--text-primary)",
        }}
      >
        {part.slice(1, -1)}
      </code>
    ) : (
      <span key={idx}>{part}</span>
    )
  );
}

export function CodeDrawer({
  open,
  onClose,
  questId: activeId,
  snippet,
  onConsumed,
  blindMode,
  onRevealPattern,
  mode,
  source,
  theme,
  activeTab,
  onChangeTab,
  visualTrace,
  renderTrace,
  onReviewCode,
  onDebugWithCoach,
  onFinish,
  result,
  finished,
  onShowSolution,
  onFinishMock,
  onNotify,
  sessionId,
  attempt,
  resolved,
  onRunPassed,
}: CodeDrawerProps) {
  const questId = activeId || "scratch";
  const [scratch, setScratch] = useState<{ id: string; text: string } | null>(null);
  const scratchKey = "snippet." + sessionId + "." + questId;
  const inScratch = !activeId || scratch?.id === questId;
  const [replay, setReplay] = useState(false);
  const revision = useRef(0);
  const draftKey = sessionId + "." + questId;
  const draft = () => {
    try {
      return sessionStorage.getItem(draftKey);
    } catch {
      return null;
    }
  };
  const [solution, setSolution] = useState<SolutionResponse | null>(null);
  const [code, setCode] = useState("");
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "conflict">("idle");
  const [conflictDisk, setConflictDisk] = useState<{ etag: string; content: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [runResult, setRunResult] = useState<RunSolutionResponse | null>(null);
  const [statementOpen, setStatementOpen] = useState(true);
  const [coldSlate, setColdSlate] = useState(false);
  const [savedDiskCode, setSavedDiskCode] = useState("");

  const saveTimerRef = useRef<number | null>(null);
  const etagRef = useRef("");
  const questIdRef = useRef<string | null>(questId);
  const blindModeRef = useRef(blindMode);
  const loadedQuestIdRef = useRef<string | null>(null);
  const loadedBlindModeRef = useRef(blindMode);
  const loadedModeRef = useRef<string | null>(null);
  const savingRef = useRef(false);
  const pendingCodeRef = useRef<string | null>(null);
  const dirtyCodeRef = useRef<string | null>(null);

  // The server keeps one open attempt per problem. Runs and Finish belong to it.
  const attemptRef = useRef<Promise<AttemptView | null> | null>(null);
  const openedDayRef = useRef("");
  const openAttempt = (savedVisible: boolean) => {
    openedDayRef.current = new Date().toDateString();
    const opened = api
      .openAttempt({
        quest_id: questId,
        session_id: sessionId,
        source,
        saved_solution_visible: savedVisible,
      })
      .catch(() => null);
    attemptRef.current = opened;
    return opened;
  };
  // On a new day, the server must know again if a saved solution is on the screen.
  const reopenOnNewDay = () => {
    if (attemptRef.current && openedDayRef.current !== new Date().toDateString())
      void openAttempt(!coldSlate);
  };
  const currentAttempt = async () => {
    reopenOnNewDay();
    return (await attemptRef.current) ?? (await openAttempt(!coldSlate));
  };
  // Blank Slate in practice survives a reload until the learner views or saves the file.
  const blankKey = "blank-slate." + questId;
  // Text that was changed after the last saved run. The server has the run itself.
  const blankTextKey = "blank-text." + questId;
  const rememberBlank = (on: boolean, text: string | null = null) => {
    try {
      if (on) localStorage.setItem(blankKey, "1");
      else localStorage.removeItem(blankKey);
      if (on && text !== null) localStorage.setItem(blankTextKey, text);
      else localStorage.removeItem(blankTextKey);
    } catch {}
  };
  const blankText = () => {
    try {
      return localStorage.getItem(blankTextKey);
    } catch {
      return null;
    }
  };
  const wasBlank = () => {
    try {
      return mode !== "reviewing" && mode !== "simulating" && !!localStorage.getItem(blankKey);
    } catch {
      return false;
    }
  };

  const editorText = inScratch ? (scratch?.id === questId ? scratch.text : "") : code;
  const resetResult = () => {
    revision.current++;
    setRunResult(null);
    setReplay(false);
  };
  const updateScratch = (text: string) => {
    resetResult();
    setScratch({ id: questId, text });
    try {
      sessionStorage.setItem(scratchKey, text);
    } catch {
      onNotify("Tab storage unavailable", "error");
    }
  };
  useEffect(() => {
    resetResult();
    try {
      const saved = sessionStorage.getItem(scratchKey);
      setScratch(saved !== null ? { id: questId, text: saved } : null);
    } catch {
      setScratch(null);
    }
  }, [scratchKey]);
  useEffect(() => {
    if (!snippet) return;
    onConsumed();
    if (snippet.quest !== activeId) return;
    if (
      inScratch &&
      editorText.trim() &&
      editorText !== snippet.text &&
      !window.confirm("Replace the current scratch draft? Your solution stays untouched.")
    )
      return;
    updateScratch(snippet.text);
    setStatementOpen(false);
  }, [snippet]);
  const closeScratch = () => {
    resetResult();
    setScratch(null);
    try {
      sessionStorage.removeItem(scratchKey);
    } catch {}
  };
  questIdRef.current = questId;
  blindModeRef.current = blindMode;

  const persistCode = async (
    nextCode: string,
    explicitEtag?: string,
    overrideQuestId?: string,
    overrideBlindMode?: boolean
  ) => {
    const targetQuestId = overrideQuestId ?? questIdRef.current;
    const targetBlind = overrideBlindMode ?? blindModeRef.current;
    const activeEtag = explicitEtag ?? etagRef.current;
    if (!targetQuestId || !activeEtag) return;

    if (savingRef.current) {
      pendingCodeRef.current = nextCode;
      return;
    }

    savingRef.current = true;
    setSaveState("saving");
    try {
      const saved = await api.saveSolution(
        targetQuestId,
        nextCode,
        activeEtag,
        targetBlind,
        sessionId
      );
      if (questIdRef.current !== targetQuestId) return;
      etagRef.current = saved.etag;
      if (dirtyCodeRef.current === nextCode) {
        dirtyCodeRef.current = null;
      }
      setSaveState("saved");
      setConflictDisk(null);
    } catch (err) {
      if (questIdRef.current !== targetQuestId) return;
      if (err instanceof ConflictError) {
        setSaveState("conflict");
        setConflictDisk({ etag: err.etag, content: err.content });
        pendingCodeRef.current = null;
        dirtyCodeRef.current = null;
      } else if (err instanceof Error) {
        setSaveState("idle");
        onNotify(err.message, "error");
      }
    } finally {
      savingRef.current = false;
      const queued = pendingCodeRef.current;
      if (queued !== null && questIdRef.current === targetQuestId && etagRef.current) {
        pendingCodeRef.current = null;
        void persistCode(queued);
      }
    }
  };

  useEffect(() => {
    if (saveTimerRef.current) {
      window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }

    const prevQuestId = loadedQuestIdRef.current;
    const prevBlindMode = loadedBlindModeRef.current;
    const prevMode = loadedModeRef.current;
    const unsaved = dirtyCodeRef.current;

    if (!open || !activeId) {
      if (unsaved !== null && prevQuestId && etagRef.current) {
        dirtyCodeRef.current = null;
        void persistCode(unsaved, etagRef.current, prevQuestId, prevBlindMode);
      }
      if (!activeId) {
        setLoading(false);
        setSolution(null);
        loadedQuestIdRef.current = null;
        loadedModeRef.current = null;
        setColdSlate(false);
      }
      return;
    }

    let cancelled = false;
    setLoading(true);
    setConflictDisk(null);

    const loadSolution = async () => {
      try {
        // Flush any debounced edits before reloading (e.g. toggling Blind Mode or switching quests).
        if (unsaved !== null && prevQuestId && etagRef.current) {
          dirtyCodeRef.current = null;
          await persistCode(unsaved, etagRef.current, prevQuestId, prevBlindMode);
          if (cancelled) return;
        }
        if (prevQuestId !== questId) {
          revision.current++;
          attemptRef.current = null;
          setSolution(null);
          setRunResult(null);
        }
        const res = await api.getSolution(questId, blindMode, sessionId);
        if (cancelled) return;
        loadedQuestIdRef.current = questId;
        loadedBlindModeRef.current = blindMode;
        loadedModeRef.current = mode;
        setSolution(res);
        setSavedDiskCode(res.content);
        const resumeBlank = !attempt && wasBlank();
        const startBlankForRecall =
          attempt ||
          ((resumeBlank || mode === "reviewing" || mode === "simulating") &&
            Boolean(res.has_saved_solution) &&
            Boolean(res.starter_code));
        const switchedQuest = prevQuestId !== questId;
        const enteredRecallMode = prevMode !== mode && startBlankForRecall;
        const reload = attempt || switchedQuest || enteredRecallMode;
        const opened = resolved
          ? null
          : await openAttempt(!(reload ? startBlankForRecall : coldSlate));
        if (cancelled) return;
        const lastRun = opened && (resumeBlank || !opened.coded) ? opened.draft_code : null;
        const unfinished = (resumeBlank ? blankText() : null) ?? lastRun;
        if (reload) {
          setColdSlate(startBlankForRecall);
          if (!attempt || switchedQuest)
            setCode(
              attempt
                ? (draft() ?? res.content)
                : startBlankForRecall && res.starter_code
                  ? (unfinished ?? res.starter_code)
                  : res.content
            );
        } else {
          setCode((cur) => (coldSlate ? cur : res.content));
        }
        etagRef.current = res.etag;
        setSaveState("idle");
      } catch (err) {
        if (!cancelled) {
          onNotify(err instanceof Error ? err.message : "Failed to load solution", "error");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };

    void loadSolution();

    return () => {
      cancelled = true;
      revision.current++;
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
    };
  }, [open, questId, blindMode, mode]);

  useEffect(
    () => () => {
      if (dirtyCodeRef.current !== null && loadedQuestIdRef.current && etagRef.current) {
        const pending = dirtyCodeRef.current;
        dirtyCodeRef.current = null;
        void persistCode(
          pending,
          etagRef.current,
          loadedQuestIdRef.current,
          loadedBlindModeRef.current
        );
      }
    },
    []
  );

  const handleCodeChange = (nextCode: string) => {
    revision.current++;
    setRunResult(null);
    setCode(nextCode);
    if (attempt) {
      try {
        sessionStorage.setItem(draftKey, nextCode);
      } catch {
        onNotify("Draft recovery unavailable", "error");
      }
      return;
    }
    reopenOnNewDay();
    if (coldSlate) {
      // Cold Recall Slate stays in this browser so you never overwrite your saved reference file accidentally.
      if (mode !== "reviewing" && mode !== "simulating") rememberBlank(true, nextCode);
      return;
    }
    dirtyCodeRef.current = nextCode;
    setSaveState("idle");
    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      saveTimerRef.current = null;
      void persistCode(nextCode);
    }, 650);
  };

  const handleRunTests = async (trace = false) => {
    if (isRemote() || running || !editorText.trim()) return;
    setReplay(false);
    setRunning(true);
    try {
      const snapshot = revision.current;
      const saving = !inScratch && !resolved;
      const opened = saving ? await currentAttempt() : null;
      const res = await api.runSolution(
        questId,
        editorText,
        sessionId,
        trace,
        inScratch,
        opened?.id
      );
      if (saving && (!opened || res.evidence === "ignored")) {
        attemptRef.current = null;
        onNotify("This run was not saved. Run again to save it.", "error");
      }
      if (snapshot !== revision.current || questId !== questIdRef.current) return;
      if (coldSlate && res.evidence === "saved" && wasBlank()) rememberBlank(true);
      setRunResult(res);
      setReplay(Boolean(res.trace));
      if (trace && !res.trace && !res.stderr)
        onNotify("No steps captured. Try calling the function with an example.", "info");
      if (res.passed && res.mode === "curated_suite") {
        onNotify(`All ${res.total_count} tests passed (${res.duration_ms}ms)`, "success");
        if (!inScratch) onRunPassed?.();
      } else if (res.timed_out) {
        onNotify("Execution timed out after 2.0s", "error");
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Run failed", "error");
    } finally {
      setRunning(false);
    }
  };

  const finish = async (outcome: FinishOutcome) => {
    const opened = await currentAttempt();
    await onFinish(outcome, opened?.id);
  };
  // The buttons here, the coach and "Yes, tomorrow" can all finish the attempt. Open
  // the next one now: from here, changes to the file are new work.
  useEffect(() => {
    if (finished?.status !== "recorded" || attempt || !attemptRef.current) return;
    // The coach can finish one problem and open another in the same step.
    if (loadedQuestIdRef.current !== questId) return;
    if (blankText() === null) rememberBlank(false);
    void openAttempt(!coldSlate);
  }, [finished]);
  const showSolution = async () => {
    const opened = await currentAttempt();
    if (!opened) return onNotify("Could not reach the server. Try again.", "error");
    // On a small screen the drawer covers the coach's answer.
    if (window.matchMedia("(max-width: 63.99rem)").matches) onClose();
    await onShowSolution(opened.id);
  };

  if (!open) return null;

  const remote = isRemote();
  const showTabs = Boolean(visualTrace || runResult?.trace);
  const showingReplay = activeTab === "code" && replay && !!runResult?.trace;

  return (
    <aside
      aria-label="Workbench drawer"
      onKeyDownCapture={(e) => {
        if (
          (e.metaKey || e.ctrlKey) &&
          e.key === "Enter" &&
          activeTab === "code" &&
          !showingReplay
        ) {
          e.preventDefault();
          e.stopPropagation();
          void handleRunTests();
        }
      }}
      className="studio-drawer max-lg:absolute max-lg:inset-0 max-lg:z-30 w-full lg:w-[46%] lg:min-w-[440px] lg:max-w-[660px] h-full flex flex-col border-l shrink-0"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderColor: "var(--border-hairline)",
      }}
    >
      {/* Drawer Header */}
      <div
        className="px-4 py-2.5 flex items-center justify-between gap-2 border-b shrink-0"
        style={{ borderColor: "var(--border-hairline)" }}
      >
        <div className="flex items-center gap-2 min-w-0">
          {showTabs ? (
            <div
              className="flex items-center p-0.5 rounded-md border"
              style={{
                backgroundColor: "var(--bg-subtle)",
                borderColor: "var(--border-hairline)",
              }}
            >
              <button
                type="button"
                aria-pressed={activeTab === "code" && !showingReplay}
                onClick={() => {
                  setReplay(false);
                  onChangeTab("code");
                }}
                className="px-2.5 py-0.5 text-[0.76rem] font-medium rounded cursor-pointer"
                style={
                  activeTab === "code" && !showingReplay
                    ? { backgroundColor: "var(--bg-surface)", color: "var(--text-primary)" }
                    : { color: "var(--text-secondary)" }
                }
              >
                Code
              </button>
              {visualTrace && (
                <button
                  type="button"
                  aria-pressed={activeTab === "trace"}
                  onClick={() => onChangeTab("trace")}
                  className="inline-flex items-center gap-1 px-2.5 py-0.5 text-[0.76rem] font-medium rounded cursor-pointer"
                  style={
                    activeTab === "trace"
                      ? { backgroundColor: "var(--bg-surface)", color: "var(--accent)" }
                      : { color: "var(--text-secondary)" }
                  }
                >
                  <Sparkles className="w-3 h-3" aria-hidden="true" />
                  Visualization
                </button>
              )}
              {runResult?.trace && (
                <button
                  type="button"
                  aria-pressed={showingReplay}
                  onClick={() => {
                    setReplay(true);
                    onChangeTab("code");
                  }}
                  className="px-2.5 py-0.5 text-[0.76rem] font-medium rounded cursor-pointer"
                  style={
                    showingReplay
                      ? { backgroundColor: "var(--bg-surface)", color: "var(--accent)" }
                      : { color: "var(--text-secondary)" }
                  }
                >
                  Replay
                </button>
              )}
            </div>
          ) : (
            <span className="text-[0.82rem] font-semibold truncate">
              {solution?.title || "Code Workbench"}
            </span>
          )}

          {activeTab === "code" && !showingReplay && solution?.difficulty && (
            <span
              className="text-[0.7rem] font-medium uppercase px-1.5 py-0.5 rounded"
              style={{
                backgroundColor: "var(--bg-subtle)",
                color: "var(--text-secondary)",
              }}
            >
              {solution.difficulty}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {!inScratch && activeTab === "code" && !showingReplay && saveState === "saved" && (
            <span className="text-[0.72rem]" style={{ color: "var(--text-muted)" }}>
              Saved
            </span>
          )}
          {!inScratch && activeTab === "code" && !showingReplay && saveState === "saving" && (
            <span className="text-[0.72rem]" style={{ color: "var(--text-muted)" }}>
              Saving…
            </span>
          )}
          {solution?.leetcode_url && activeTab === "code" && !showingReplay && (
            <a
              href={solution.leetcode_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[0.75rem] font-medium hover:underline"
              style={{ color: "var(--accent)" }}
            >
              LeetCode
              <ExternalLink className="w-3 h-3" aria-hidden="true" />
            </a>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="Close workbench drawer"
            className="p-1 rounded-md cursor-pointer"
            style={{ color: "var(--text-secondary)" }}
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Trace Tab */}
      {showingReplay && runResult?.trace && renderTrace ? (
        <div className="flex-1 min-h-0 overflow-y-auto p-4">
          <button className="studio-visualize" type="button" onClick={() => setReplay(false)}>
            ← Back to code
          </button>
          {renderTrace(runResult.trace)}
        </div>
      ) : activeTab === "trace" && visualTrace && renderTrace ? (
        <div className="flex-1 overflow-y-auto scroll-contain p-4">{renderTrace(visualTrace)}</div>
      ) : (
        <>
          {inScratch ? (
            <div className="studio-scratch">
              <div>
                <strong>Python scratchpad</strong>
                <span>
                  {activeId
                    ? "Test against this problem · Solution unchanged"
                    : "Run a script here · Saved in this tab"}
                </span>
              </div>
              {!remote && activeId && (
                <button
                  type="button"
                  disabled={loading || !solution || !editorText.trim()}
                  onClick={() => {
                    if (
                      window.confirm(
                        attempt
                          ? "Replace your practice draft with this code?"
                          : "Replace and save your current solution with this code?"
                      )
                    ) {
                      handleCodeChange(editorText);
                      closeScratch();
                    }
                  }}
                >
                  {attempt ? "Use as draft" : "Use as solution"}
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  if (!editorText.trim() || window.confirm("Discard this scratch draft?"))
                    closeScratch();
                }}
              >
                {activeId ? "Back to solution" : "Clear"}
              </button>
            </div>
          ) : (
            <>
              {/* Context strip (path + cold slate controls + blind reveal + collapsible problem statement) */}
              <div
                className="px-4 py-2 border-b text-[0.78rem] space-y-2 shrink-0"
                style={{
                  backgroundColor: "var(--bg-subtle)",
                  borderColor: "var(--border-hairline)",
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className="font-mono text-[0.73rem] truncate"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {coldSlate
                        ? "Cold Recall Scratchpad"
                        : solution?.path_display ||
                          (blindMode ? "solutions/problem.py" : "Loading solution…")}
                    </span>
                    {coldSlate && (
                      <span
                        data-testid="cold-slate-badge"
                        className="text-[0.68rem] font-medium px-1.5 py-0.5 rounded shrink-0"
                        style={{
                          backgroundColor: "var(--accent-soft)",
                          color: "var(--accent)",
                        }}
                      >
                        Blank Slate
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    {!remote && attempt && (
                      <button
                        className="text-xs"
                        title="Your last run is saved. Your saved solution is unchanged."
                        onClick={() => {
                          if (window.confirm("Discard this draft?")) {
                            handleCodeChange(solution?.starter_code || "");
                          }
                        }}
                      >
                        Tab draft · Discard
                      </button>
                    )}
                    {!remote &&
                      !attempt &&
                      solution?.starter_code &&
                      !solution.has_saved_solution && (
                      <button
                        type="button"
                        className="studio-visualize"
                        onClick={() => {
                          if (
                            !code.trim() ||
                            window.confirm(
                              "Load the problem starter into the editor and save it in place of the current text?"
                            )
                          )
                            handleCodeChange(solution.starter_code || "");
                        }}
                      >
                        Load starter
                      </button>
                    )}
                    {!remote && solution?.has_saved_solution && solution?.starter_code && (
                      <>
                        {coldSlate ? (
                          <>
                            <button
                              type="button"
                              onClick={() => {
                                void persistCode(code);
                                setSavedDiskCode(code);
                                setColdSlate(false);
                                rememberBlank(false);
                                onNotify("Saved cold solution to file", "success");
                              }}
                              className="inline-flex items-center gap-1 text-[0.72rem] font-medium px-2 py-0.5 rounded border cursor-pointer"
                              style={{
                                borderColor: "var(--border-strong)",
                                color: "var(--text-primary)",
                                backgroundColor: "var(--bg-surface)",
                              }}
                            >
                              <Save className="w-3 h-3" aria-hidden="true" />
                              Save
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setColdSlate(false);
                                rememberBlank(false);
                                setCode(savedDiskCode);
                                void openAttempt(true);
                              }}
                              className="inline-flex items-center gap-1 text-[0.72rem] font-medium px-2 py-0.5 rounded border cursor-pointer"
                              style={{
                                borderColor: "var(--border-hairline)",
                                color: "var(--text-secondary)",
                                backgroundColor: "var(--bg-surface)",
                              }}
                            >
                              <FileCode2 className="w-3 h-3" aria-hidden="true" />
                              View Saved
                            </button>
                          </>
                        ) : (
                          <button
                            type="button"
                            onClick={() => {
                              if (saveTimerRef.current) {
                                window.clearTimeout(saveTimerRef.current);
                                saveTimerRef.current = null;
                              }
                              if (dirtyCodeRef.current !== null) {
                                const toFlush = dirtyCodeRef.current;
                                dirtyCodeRef.current = null;
                                void persistCode(toFlush);
                              }
                              setSavedDiskCode(code);
                              setColdSlate(true);
                              rememberBlank(true);
                              setCode(solution.starter_code || "");
                              setRunResult(null);
                              void openAttempt(false);
                            }}
                            className="inline-flex items-center gap-1 text-[0.72rem] font-medium px-2 py-0.5 rounded border cursor-pointer"
                            style={{
                              borderColor: "var(--border-hairline)",
                              color: "var(--text-secondary)",
                              backgroundColor: "var(--bg-surface)",
                            }}
                          >
                            <RotateCcw className="w-3 h-3" aria-hidden="true" />
                            Blank Slate
                          </button>
                        )}
                      </>
                    )}
                    {blindMode && mode !== "simulating" && (
                      <button
                        type="button"
                        onClick={onRevealPattern}
                        className="inline-flex items-center gap-1 text-[0.73rem] font-medium px-2 py-0.5 rounded border cursor-pointer"
                        style={{
                          borderColor: "var(--border-strong)",
                          color: "var(--text-primary)",
                          backgroundColor: "var(--bg-surface)",
                        }}
                      >
                        <Eye className="w-3 h-3" aria-hidden="true" />
                        Reveal Pattern
                      </button>
                    )}
                  </div>
                </div>

                {solution?.problem_summary && (
                  <div
                    data-testid="problem-statement-panel"
                    className="problem-statement rounded-lg border px-3 py-2"
                    style={{
                      backgroundColor: "var(--bg-surface)",
                      borderColor: "var(--border-hairline)",
                    }}
                  >
                    <button
                      type="button"
                      onClick={() => setStatementOpen((v) => !v)}
                      aria-expanded={statementOpen}
                      className="w-full flex items-center justify-between gap-2 text-left text-[0.73rem] font-semibold uppercase tracking-wider cursor-pointer"
                      style={{ color: "var(--text-muted)" }}
                    >
                      <span>Problem Statement</span>
                      <ChevronDown
                        className={`w-3.5 h-3.5 transition-transform ${statementOpen ? "rotate-180" : ""}`}
                        aria-hidden="true"
                      />
                    </button>
                    {statementOpen && (
                      <div className="mt-1.5 space-y-1.5 text-[0.79rem] leading-relaxed">
                        <p style={{ color: "var(--text-primary)" }}>
                          {renderInlineCode(solution.problem_summary)}
                        </p>
                        {solution.problem_examples && solution.problem_examples.length > 0 && (
                          <div className="space-y-1 pt-0.5">
                            {solution.problem_examples.map((ex, i) => (
                              <div
                                key={i}
                                className="font-mono text-[0.73rem] px-2 py-1 rounded"
                                style={{
                                  backgroundColor: "var(--bg-subtle)",
                                  color: "var(--text-secondary)",
                                }}
                              >
                                {ex}
                              </div>
                            ))}
                          </div>
                        )}
                        {solution.problem_constraints &&
                          solution.problem_constraints.length > 0 && (
                            <div
                              className="text-[0.72rem] font-mono pt-0.5"
                              style={{ color: "var(--text-muted)" }}
                            >
                              Constraints: {solution.problem_constraints.join(" · ")}
                            </div>
                          )}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* External edit conflict banner */}
              {saveState === "conflict" && conflictDisk && (
                <div
                  className="px-4 py-2.5 border-b flex flex-wrap items-center justify-between gap-2 text-[0.78rem]"
                  style={{
                    backgroundColor: "var(--status-warn-bg)",
                    borderColor: "var(--status-warn)",
                    color: "var(--status-warn)",
                  }}
                >
                  <span className="inline-flex items-center gap-1.5 font-medium">
                    <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />
                    File changed on disk externally.
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setCode(conflictDisk.content);
                        etagRef.current = conflictDisk.etag;
                        setConflictDisk(null);
                        setSaveState("idle");
                        onNotify("Reloaded disk version", "info");
                      }}
                      className="px-2 py-0.5 rounded border text-[0.74rem] font-medium cursor-pointer"
                      style={{
                        backgroundColor: "var(--bg-surface)",
                        borderColor: "var(--border-strong)",
                        color: "var(--text-primary)",
                      }}
                    >
                      Reload Disk
                    </button>
                    <button
                      type="button"
                      onClick={() => void persistCode(code, conflictDisk.etag)}
                      className="px-2 py-0.5 rounded text-[0.74rem] font-medium cursor-pointer"
                      style={{
                        backgroundColor: "var(--status-warn)",
                        color: "#ffffff",
                      }}
                    >
                      Keep Mine
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
          {/* CodeMirror 6 Editor */}
          <div className="flex-1 min-h-0">
            {loading && !inScratch ? (
              <div
                className="h-full flex items-center justify-center text-[0.84rem]"
                style={{ color: "var(--text-muted)" }}
              >
                Loading solution…
              </div>
            ) : (
              <PythonCodeEditor
                enableRemoteCompletions={mode !== "simulating"}
                readOnly={remote}
                key={inScratch ? "scratch" : "solution"}
                value={editorText}
                onChange={inScratch ? updateScratch : handleCodeChange}
                theme={theme}
              />
            )}
          </div>

          {/* Test Run Output Tray */}
          {runResult && (
            <div
              className="studio-feedback run-output max-h-56 overflow-y-auto scroll-contain border-t px-4 py-2.5 space-y-2 text-[0.78rem]"
              style={{
                backgroundColor: "var(--bg-subtle)",
                borderColor: "var(--border-hairline)",
              }}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-medium">
                  {runResult.mode === "curated_suite" ? (
                    runResult.passed ? (
                      <>
                        <CheckCircle2
                          className="w-4 h-4"
                          style={{ color: "var(--status-ok)" }}
                          aria-hidden="true"
                        />
                        <span style={{ color: "var(--status-ok)" }}>
                          {runResult.passed_count}/{runResult.total_count} tests passed
                        </span>
                      </>
                    ) : (
                      <>
                        <XCircle
                          className="w-4 h-4"
                          style={{ color: "var(--status-danger)" }}
                          aria-hidden="true"
                        />
                        <span style={{ color: "var(--status-danger)" }}>
                          {runResult.passed_count}/{runResult.total_count} passed
                          {runResult.timed_out ? " (Timed out)" : ""}
                        </span>
                      </>
                    )
                  ) : (
                    <span style={{ color: "var(--text-secondary)" }}>
                      {runResult.passed
                        ? runResult.notice || "Ran script (no curated test suite yet)"
                        : runResult.timed_out
                          ? "Script timed out"
                          : "Script failed"}
                    </span>
                  )}
                  <span
                    className="tabular-nums text-[0.72rem]"
                    style={{ color: "var(--text-muted)" }}
                  >
                    · {runResult.duration_ms}ms
                  </span>
                </div>

                {runResult.mode === "curated_suite" && runResult.notice && (
                  <span>{runResult.notice}</span>
                )}
                {!runResult.passed && mode !== "simulating" && (
                  <button
                    type="button"
                    title="Share this snippet and failing case with the configured coach"
                    onClick={() =>
                      onDebugWithCoach(solution?.title || questId, editorText, runResult)
                    }
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[0.74rem] font-medium cursor-pointer"
                    style={{
                      backgroundColor: "var(--action)",
                      color: "var(--accent-text)",
                    }}
                  >
                    <Bug className="w-3 h-3" aria-hidden="true" />
                    Debug with Coach
                  </button>
                )}
              </div>

              {runResult.cases.length > 0 && (
                <div className="space-y-1">
                  {runResult.cases.map((tc, i) => (
                    <div
                      key={`${tc.name}-${i}`}
                      className="px-2.5 py-1.5 rounded border font-mono text-[0.73rem]"
                      style={{
                        backgroundColor: "var(--bg-surface)",
                        borderColor: tc.passed ? "var(--border-hairline)" : "var(--status-danger)",
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium">{tc.name}</span>
                        <span
                          style={{
                            color: tc.passed ? "var(--status-ok)" : "var(--status-danger)",
                          }}
                        >
                          {tc.passed ? "PASS" : "FAIL"}
                        </span>
                      </div>
                      {!tc.passed && (
                        <div
                          className="mt-1 space-y-0.5 text-[0.71rem]"
                          style={{ color: "var(--text-secondary)" }}
                        >
                          {tc.input_preview && <div>in: {tc.input_preview}</div>}
                          {tc.expected && <div>exp: {tc.expected}</div>}
                          {tc.actual && <div>got: {tc.actual}</div>}
                          {tc.error && (
                            <div style={{ color: "var(--status-danger)" }}>{tc.error}</div>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {(runResult.stdout || runResult.stderr) && (
                <pre
                  className="p-2 rounded border font-mono text-[0.72rem] overflow-x-auto whitespace-pre-wrap"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-hairline)",
                    color: runResult.stderr ? "var(--status-danger)" : "var(--text-secondary)",
                  }}
                >
                  {runResult.stderr || runResult.stdout}
                </pre>
              )}
            </div>
          )}
          {result}
          {/* Action Footer */}
          <div
            className="px-4 py-2.5 border-t flex flex-wrap items-center justify-between gap-2 shrink-0"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-hairline)",
            }}
          >
            <div className="flex flex-wrap items-center gap-1.5">
              {remote ? (
                <>
                  <button
                    type="button"
                    onClick={onClose}
                    className="px-3 py-1.5 rounded-md text-[0.78rem] font-medium cursor-pointer"
                    style={{ backgroundColor: "var(--action)", color: "var(--accent-text)" }}
                  >
                    Explain it to the coach
                  </button>
                  <span className="text-[0.74rem]" style={{ color: "var(--text-muted)" }}>
                    Reading only here. Code on your computer.
                  </span>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    title="Run locally (⌘ / Ctrl + Enter)"
                    onClick={() => void handleRunTests()}
                    disabled={running || !editorText.trim()}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-[0.78rem] font-medium cursor-pointer disabled:opacity-50"
                    style={{
                      backgroundColor: "var(--action)",
                      color: "var(--accent-text)",
                    }}
                  >
                    <Play className="w-3.5 h-3.5" aria-hidden="true" />
                    {running ? "Running…" : "Run"}
                  </button>
                  <button
                    type="button"
                    className="studio-visualize"
                    disabled={running || !editorText.trim()}
                    onClick={() => (runResult?.trace ? setReplay(true) : void handleRunTests(true))}
                  >
                    <Workflow size={15} aria-hidden />
                    {runResult?.trace ? "View replay" : "Run & visualize"}
                  </button>
                </>
              )}
              {attempt && (
                <button
                  className="studio-visualize"
                  type="button"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(editorText);
                      onNotify("Code copied", "success");
                    } catch {
                      onNotify("Clipboard unavailable. Select the code to copy it.", "error");
                    }
                  }}
                >
                  Copy code
                </button>
              )}
              <button
                type="button"
                hidden={mode === "simulating"}
                title="Share this snippet with the configured coach"
                onClick={() => onReviewCode(solution?.title || questId, editorText)}
                className="px-2.5 py-1.5 rounded-md border text-[0.78rem] font-medium cursor-pointer"
                style={{
                  borderColor: "var(--border-strong)",
                  color: "var(--text-primary)",
                }}
              >
                Review Code
              </button>
              {!inScratch && solution && !solution.has_curated_tests && (
                <span className="text-[0.74rem]" style={{ color: "var(--text-muted)" }}>
                  Implement: no tests yet
                </span>
              )}
            </div>

            {resolved || inScratch ? null : mode === "simulating" ? (
              <button
                type="button"
                onClick={() => onFinishMock?.()}
                className="px-3 py-1.5 rounded-md text-[0.78rem] font-medium cursor-pointer"
                style={{
                  backgroundColor: "var(--status-ok-bg)",
                  color: "var(--status-ok)",
                }}
              >
                Finish Mock & Debrief
              </button>
            ) : mode === "reviewing" ? (
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  title="Save what you explained or coded"
                  onClick={() => void finish("progressed")}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--status-ok-bg)",
                    color: "var(--status-ok)",
                  }}
                >
                  Finish
                </button>
                <button
                  type="button"
                  onClick={() => void finish("shaky")}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--status-warn-bg)",
                    color: "var(--status-warn)",
                  }}
                >
                  Shaky (+2d)
                </button>
                <button
                  type="button"
                  title="Plan a check in 2 days"
                  onClick={() => void finish("self_reported")}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer"
                  style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-primary)" }}
                >
                  I know this
                </button>
                <button
                  type="button"
                  onClick={() => void finish("missed")}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--status-danger-bg)",
                    color: "var(--status-danger)",
                  }}
                >
                  Miss
                </button>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void showSolution()}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer"
                  style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-primary)" }}
                >
                  Show me the solution
                </button>
                <button
                  type="button"
                  title="Plan a check in 2 days"
                  onClick={() => void finish("self_reported")}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer"
                  style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-primary)" }}
                >
                  I solved it somewhere else
                </button>
                <button
                  type="button"
                  title="Save what you explained or coded"
                  onClick={() => void finish("progressed")}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--status-ok-bg)",
                    color: "var(--status-ok)",
                  }}
                >
                  Finish
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </aside>
  );
}
