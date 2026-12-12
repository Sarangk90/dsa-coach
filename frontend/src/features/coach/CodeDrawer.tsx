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
  Save,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import { api, ConflictError } from "../../api/client";
import type {
  RunSolutionResponse,
  SessionMode,
  SolutionResponse,
  VisualTracePayload,
} from "../../api/types";
import { PythonCodeEditor } from "./PythonCodeEditor";

interface CodeDrawerProps {
  open: boolean;
  onClose: () => void;
  questId: string | null;
  blindMode: boolean;
  onRevealPattern: () => void;
  mode: SessionMode;
  canPassRecall: boolean;
  theme: "light" | "dark";
  activeTab: "code" | "trace";
  onChangeTab: (tab: "code" | "trace") => void;
  visualTrace: VisualTracePayload | null;
  renderTrace?: (trace: VisualTracePayload) => React.ReactNode;
  onReviewCode: (questTitle: string, code: string) => void;
  onDebugWithCoach: (questTitle: string, code: string, run: RunSolutionResponse) => void;
  onMarkSolved: (questId: string, hintsUsed: number) => Promise<void>;
  onRecordReview: (questId: string, success: boolean, hintsUsed: number, days?: number) => Promise<void>;
  onFinishMock?: () => void;
  onNotify: (msg: string, tone?: "info" | "success" | "error") => void;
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
  questId,
  blindMode,
  onRevealPattern,
  mode,
  canPassRecall,
  theme,
  activeTab,
  onChangeTab,
  visualTrace,
  renderTrace,
  onReviewCode,
  onDebugWithCoach,
  onMarkSolved,
  onRecordReview,
  onFinishMock,
  onNotify,
  onRunPassed,
}: CodeDrawerProps) {
  const [solution, setSolution] = useState<SolutionResponse | null>(null);
  const [code, setCode] = useState("");
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "conflict">("idle");
  const [conflictDisk, setConflictDisk] = useState<{ etag: string; content: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [runResult, setRunResult] = useState<RunSolutionResponse | null>(null);
  const [hintsUsed, setHintsUsed] = useState(0);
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
        targetBlind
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

    if (!open || !questId) {
      if (unsaved !== null && prevQuestId && etagRef.current) {
        dirtyCodeRef.current = null;
        void persistCode(unsaved, etagRef.current, prevQuestId, prevBlindMode);
      }
      if (!questId) {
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
          setSolution(null);
          setRunResult(null);
        }
        const res = await api.getSolution(questId, blindMode);
        if (cancelled) return;
        loadedQuestIdRef.current = questId;
        loadedBlindModeRef.current = blindMode;
        loadedModeRef.current = mode;
        setSolution(res);
        setSavedDiskCode(res.content);
        const startBlankForRecall =
          (mode === "reviewing" || mode === "simulating") &&
          Boolean(res.has_saved_solution) &&
          Boolean(res.starter_code);
        const switchedQuest = prevQuestId !== questId;
        const enteredRecallMode = prevMode !== mode && startBlankForRecall;
        if (switchedQuest || enteredRecallMode) {
          setColdSlate(startBlankForRecall);
          setCode(startBlankForRecall && res.starter_code ? res.starter_code : res.content);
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
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
    };
  }, [open, questId, blindMode, mode]);

  const handleCodeChange = (nextCode: string) => {
    setCode(nextCode);
    if (coldSlate) {
      // Cold Recall Slate stays in-memory so you never overwrite your saved reference file accidentally.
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

  const handleRunTests = async () => {
    if (!questId) return;
    setRunning(true);
    try {
      const res = await api.runSolution(questId, code);
      setRunResult(res);
      if (res.passed && res.mode === "curated_suite") {
        onNotify(`All ${res.total_count} tests passed (${res.duration_ms}ms)`, "success");
        onRunPassed?.();
      } else if (res.timed_out) {
        onNotify("Execution timed out after 2.0s", "error");
      }
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Run failed", "error");
    } finally {
      setRunning(false);
    }
  };

  if (!open) return null;

  const showTabs = Boolean(visualTrace);

  return (
    <aside
      aria-label="Workbench drawer"
      className="w-full lg:w-[46%] lg:min-w-[440px] lg:max-w-[660px] h-full flex flex-col border-l shrink-0"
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
                onClick={() => onChangeTab("code")}
                className="px-2.5 py-0.5 text-[0.76rem] font-medium rounded cursor-pointer"
                style={
                  activeTab === "code"
                    ? { backgroundColor: "var(--bg-surface)", color: "var(--text-primary)" }
                    : { color: "var(--text-secondary)" }
                }
              >
                Code
              </button>
              <button
                type="button"
                onClick={() => onChangeTab("trace")}
                className="inline-flex items-center gap-1 px-2.5 py-0.5 text-[0.76rem] font-medium rounded cursor-pointer"
                style={
                  activeTab === "trace"
                    ? { backgroundColor: "var(--bg-surface)", color: "var(--accent)" }
                    : { color: "var(--text-secondary)" }
                }
              >
                <Sparkles className="w-3 h-3" aria-hidden="true" />
                Trace
              </button>
            </div>
          ) : (
            <span className="text-[0.82rem] font-semibold truncate">
              {solution?.title || "Code Workbench"}
            </span>
          )}

          {activeTab === "code" && solution && (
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
          {activeTab === "code" && saveState === "saved" && (
            <span className="text-[0.72rem]" style={{ color: "var(--text-muted)" }}>
              Saved
            </span>
          )}
          {activeTab === "code" && saveState === "saving" && (
            <span className="text-[0.72rem]" style={{ color: "var(--text-muted)" }}>
              Saving…
            </span>
          )}
          {solution?.leetcode_url && activeTab === "code" && (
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
      {activeTab === "trace" && visualTrace && renderTrace ? (
        <div className="flex-1 overflow-y-auto scroll-contain p-4">
          {renderTrace(visualTrace)}
        </div>
      ) : !questId ? (
        <div
          className="flex-1 flex flex-col items-center justify-center p-8 text-center"
          style={{ color: "var(--text-muted)" }}
        >
          <p className="text-[0.9rem] font-medium" style={{ color: "var(--text-primary)" }}>
            No active problem selected
          </p>
          <p className="text-[0.82rem] mt-1.5 max-w-xs">
            Pick a problem from Progress or ask the Coach to start one — your Python file will open right here.
          </p>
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
                <span className="font-mono text-[0.73rem] truncate" style={{ color: "var(--text-secondary)" }}>
                  {coldSlate
                    ? "Cold Recall Scratchpad"
                    : solution?.path_display || (blindMode ? "solutions/problem.py" : "Loading solution…")}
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
                {solution?.has_saved_solution && solution?.starter_code && (
                  <>
                    {coldSlate ? (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            void persistCode(code);
                            setSavedDiskCode(code);
                            setColdSlate(false);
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
                            setCode(savedDiskCode);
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
                          setCode(solution.starter_code || "");
                          setRunResult(null);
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
                {blindMode && (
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
                className="rounded-lg border px-3 py-2"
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
                    {solution.problem_constraints && solution.problem_constraints.length > 0 && (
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

          {/* CodeMirror 6 Editor */}
          <div className="flex-1 min-h-0">
            {loading ? (
              <div
                className="h-full flex items-center justify-center text-[0.84rem]"
                style={{ color: "var(--text-muted)" }}
              >
                Loading solution…
              </div>
            ) : (
              <PythonCodeEditor value={code} onChange={handleCodeChange} theme={theme} />
            )}
          </div>

          {/* Test Run Output Tray */}
          {runResult && (
            <div
              className="max-h-56 overflow-y-auto scroll-contain border-t px-4 py-2.5 space-y-2 text-[0.78rem]"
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
                      {runResult.notice || "Ran script (no curated test suite yet)"}
                    </span>
                  )}
                  <span className="tabular-nums text-[0.72rem]" style={{ color: "var(--text-muted)" }}>
                    · {runResult.duration_ms}ms
                  </span>
                </div>

                {!runResult.passed && (
                  <button
                    type="button"
                    onClick={() =>
                      onDebugWithCoach(solution?.title || questId, code, runResult)
                    }
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[0.74rem] font-medium cursor-pointer"
                    style={{
                      backgroundColor: "var(--accent)",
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
                        borderColor: tc.passed
                          ? "var(--border-hairline)"
                          : "var(--status-danger)",
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium">{tc.name}</span>
                        <span
                          style={{
                            color: tc.passed
                              ? "var(--status-ok)"
                              : "var(--status-danger)",
                          }}
                        >
                          {tc.passed ? "PASS" : "FAIL"}
                        </span>
                      </div>
                      {!tc.passed && (
                        <div className="mt-1 space-y-0.5 text-[0.71rem]" style={{ color: "var(--text-secondary)" }}>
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
                    color: runResult.stderr
                      ? "var(--status-danger)"
                      : "var(--text-secondary)",
                  }}
                >
                  {runResult.stderr || runResult.stdout}
                </pre>
              )}
            </div>
          )}

          {/* Action Footer */}
          <div
            className="px-4 py-2.5 border-t flex flex-wrap items-center justify-between gap-2 shrink-0"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-hairline)",
            }}
          >
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={handleRunTests}
                disabled={running}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-[0.78rem] font-medium cursor-pointer disabled:opacity-50"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-text)",
                }}
              >
                <Play className="w-3.5 h-3.5" aria-hidden="true" />
                {running ? "Running…" : "Run"}
              </button>
              <button
                type="button"
                onClick={() => onReviewCode(solution?.title || questId, code)}
                className="px-2.5 py-1.5 rounded-md border text-[0.78rem] font-medium cursor-pointer"
                style={{
                  borderColor: "var(--border-strong)",
                  color: "var(--text-primary)",
                }}
              >
                Review Code
              </button>
            </div>

            {mode === "simulating" ? (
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
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={!canPassRecall}
                  title={
                    canPassRecall
                      ? "Record clean cold recall"
                      : "Explain your approach in chat or pass local tests first to unlock Pass"
                  }
                  onClick={() => void onRecordReview(questId, true, hintsUsed)}
                  className="px-2.5 py-1.5 rounded-md text-[0.76rem] font-medium cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                  style={{
                    backgroundColor: "var(--status-ok-bg)",
                    color: "var(--status-ok)",
                  }}
                >
                  Pass
                </button>
                <button
                  type="button"
                  onClick={() => void onRecordReview(questId, true, Math.max(1, hintsUsed), 2)}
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
                  onClick={() => void onRecordReview(questId, false, Math.max(1, hintsUsed), 1)}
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
              <div className="flex items-center gap-2">
                <label className="flex items-center gap-1 text-[0.74rem]" style={{ color: "var(--text-muted)" }}>
                  Hints
                  <select
                    aria-label="Hints used"
                    value={hintsUsed}
                    onChange={(e) => setHintsUsed(Number(e.target.value))}
                    className="rounded border px-1.5 py-0.5 text-[0.74rem] tabular-nums"
                    style={{
                      backgroundColor: "var(--bg-subtle)",
                      borderColor: "var(--border-hairline)",
                      color: "var(--text-primary)",
                    }}
                  >
                    <option value={0}>0 (Cold)</option>
                    <option value={1}>1</option>
                    <option value={2}>2</option>
                    <option value={3}>3+</option>
                  </select>
                </label>
                <button
                  type="button"
                  onClick={() => void onMarkSolved(questId, hintsUsed)}
                  className="px-2.5 py-1.5 rounded-md text-[0.78rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--status-ok-bg)",
                    color: "var(--status-ok)",
                  }}
                >
                  Mark Solved
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </aside>
  );
}
