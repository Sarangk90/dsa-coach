import {
  createContext,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { Play, Pause, ChevronLeft, ChevronRight, HelpCircle } from "lucide-react";
import type { VisualTracePayload } from "../../api/types";

export const TraceActions = createContext<{
  expand?: (trace: VisualTracePayload) => void;
  ask?: (question: string) => void;
  restricted?: boolean;
  compact?: boolean;
}>({});
interface VisualTraceDrawerProps {
  inline?: boolean;
  onStep?: (context: string) => void;
  trace: VisualTracePayload;
  keyboardNavigation?: boolean;
}

interface TraceStepData {
  sequence?: string;
  label?: string;
  explanation?: string;
  prediction_prompt?: string | null;
  state?: Record<string, unknown>;
  values?: (string | number)[];
  pointers?: Record<string, number>;
  window?: number[] | null;
  highlights?: number[];
  rows?: (string | number)[][];
  active_cells?: number[][];
  dependency_cells?: number[][];
  nodes?: {
    id: string;
    label?: string;
    value?: string | number;
    status?: string;
    next_id?: string | null;
  }[];
  edges?: {
    from: string;
    to: string;
    weight?: string | number | null;
    directed?: boolean;
    highlighted?: boolean;
  }[];
  frontier?: string[];
  frontier_label?: string;
}

// Inline and Workbench render the same trace object. Keep the cursor only
// for its lifetime, so a new example or attempt starts at the first step.
function createCursor() {
  let state = { idx: 0, predictMode: false, revealed: true };
  const listeners = new Set<() => void>();
  return {
    read: () => state,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    move(change: Partial<typeof state>) {
      state = { ...state, ...change };
      listeners.forEach((listener) => listener());
    },
  };
}
const cursors = new WeakMap<VisualTracePayload, ReturnType<typeof createCursor>>();
function cursorFor(trace: VisualTracePayload) {
  let cursor = cursors.get(trace);
  if (!cursor) {
    cursor = createCursor();
    cursors.set(trace, cursor);
  }
  return cursor;
}

export function VisualTraceDrawer({
  trace,
  keyboardNavigation = true,
  inline,
  onStep,
}: VisualTraceDrawerProps) {
  const { expand, ask, compact } = useContext(TraceActions);
  const canvas = useRef<HTMLDivElement>(null);
  const previous = useRef(new Map<string, number>());
  const steps = (trace.steps || []) as TraceStepData[];
  const [playing, setPlaying] = useState(false);
  const cursor = cursorFor(trace);
  const { idx, predictMode, revealed } = useSyncExternalStore(cursor.subscribe, cursor.read);

  useEffect(() => setPlaying(false), [trace]);

  useEffect(() => {
    if (compact || predictMode) {
      setPlaying(false);
      return;
    }
    if (!playing) return;
    if (idx >= steps.length - 1) {
      setPlaying(false);
      return;
    }
    const timer = setTimeout(() => {
      if (!cursor.read().predictMode) cursor.move({ idx: idx + 1 });
    }, 1050);
    return () => clearTimeout(timer);
  }, [playing, idx, steps.length, compact, predictMode, cursor]);
  const goTo = (nextIdx: number) => {
    setPlaying(false);
    if (!revealed && nextIdx >= idx) return;
    const limit = predictMode ? Math.min(idx + 1, steps.length - 1) : steps.length - 1;
    const clamped = Math.max(0, Math.min(limit, nextIdx));
    cursor.move({ idx: clamped, revealed: !predictMode || clamped <= idx });
  };

  useEffect(() => {
    if (!keyboardNavigation) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.key === "ArrowLeft") goTo(idx - 1);
      if (e.key === "ArrowRight") {
        if (revealed && !e.repeat) goTo(idx + 1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [idx, keyboardNavigation, revealed, predictMode, steps.length]);

  // Follow the same pointer or list node across steps, even when React
  // mounts a new element under a different array cell.
  useLayoutEffect(() => {
    const root = canvas.current;
    const positions = new Map<string, number>();
    const animations: Animation[] = [];
    if (root && window.matchMedia("(prefers-reduced-motion: no-preference)").matches) {
      const origin = root.getBoundingClientRect().left - root.scrollLeft;
      for (const el of root.querySelectorAll<HTMLElement>("[data-trace-item]")) {
        const id = el.dataset.traceItem!;
        const x = el.getBoundingClientRect().left - origin;
        positions.set(id, x);
        const delta = (previous.current.get(id) ?? x) - x;
        // A long seek should snap to its destination, not cross the entire canvas.
        if (Math.abs(delta) > 1 && Math.abs(delta) < 180) {
          animations.push(
            el.animate(
              [{ transform: "translateX(" + delta + "px)" }, { transform: "translateX(0)" }],
              { duration: 175, easing: "cubic-bezier(.2,.75,.25,1)" }
            )
          );
        }
      }
    }
    previous.current = positions;
    return () => animations.forEach((animation) => animation.cancel());
  }, [idx, revealed, trace]);

  const visibleIndex = revealed ? idx : Math.max(0, idx - 1);
  const context = trace.title + " · Step " + (visibleIndex + 1) + " of " + steps.length;
  useEffect(() => onStep?.(context), [context, onStep]);
  if (steps.length === 0) {
    return (
      <p className="text-[0.84rem]" style={{ color: "var(--text-muted)" }}>
        Empty trace.
      </p>
    );
  }

  const step = steps[visibleIndex] || steps[0];
  const stateEntries = Object.entries(step.state || {});

  return (
    <div className="studio-trace space-y-2" data-testid="visual-trace-drawer">
      {/* Trace Header */}
      <div className="flex items-start justify-between gap-3">
        <div>
          <span
            className="text-[0.7rem] font-semibold uppercase tracking-wider"
            style={{ color: "var(--accent)" }}
          >
            {step.sequence !== undefined
              ? "Local execution"
              : (trace.kind || "array").replace("_", " ") + " trace"}
          </span>
          <h3 className="text-[0.98rem] font-semibold leading-snug">{trace.title}</h3>
          {trace.subtitle && (
            <p className="text-[0.78rem] mt-0.5" style={{ color: "var(--text-secondary)" }}>
              {trace.subtitle}
            </p>
          )}
        </div>

        <button
          type="button"
          onClick={() => {
            setPlaying(false);
            cursor.move({ predictMode: !predictMode, idx: visibleIndex, revealed: true });
          }}
          aria-pressed={predictMode}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border text-[0.73rem] font-medium cursor-pointer shrink-0"
          style={
            predictMode
              ? {
                  backgroundColor: "var(--accent-soft)",
                  borderColor: "var(--accent)",
                  color: "var(--accent)",
                }
              : {
                  borderColor: "var(--border-hairline)",
                  color: "var(--text-secondary)",
                }
          }
        >
          <HelpCircle className="w-3.5 h-3.5" aria-hidden="true" />
          Predict Next
        </button>
      </div>

      <div
        ref={canvas}
        className="studio-canvas rounded-xl border p-4 overflow-x-auto scroll-contain"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border-hairline)",
        }}
      >
        {step.sequence !== undefined && (
          <div className="studio-step-code">
            <span>{step.label}</span>
            <code>{step.explanation}</code>
            {step.sequence && <strong>{step.sequence}</strong>}
          </div>
        )}
        {trace.kind === "array" &&
          (step.nodes?.length ? <GraphRenderer step={step} /> : <ArrayRenderer step={step} />)}
        {trace.kind === "grid" && <GridRenderer step={step} />}
        {trace.kind === "graph" && <GraphRenderer step={step} />}
        {trace.kind === "linked_list" && <LinkedListRenderer step={step} />}
      </div>

      {/* Step Explanation & Variable State */}
      <div
        aria-live="polite"
        key={visibleIndex}
        className="studio-step rounded-xl border p-3.5 space-y-2.5"
        style={{
          backgroundColor: "var(--bg-subtle)",
          borderColor: "var(--border-hairline)",
        }}
      >
        <div className="text-[0.86rem] font-semibold">
          {step.sequence !== undefined ? "Local variables" : step.label}
        </div>
        <p className="text-[0.82rem] leading-relaxed" style={{ color: "var(--text-secondary)" }}>
          {step.sequence === undefined
            ? step.explanation
            : stateEntries.length
              ? "Changes highlighted since the previous step."
              : "No values assigned yet."}
        </p>
        {stateEntries.length > 0 && (
          <div className="flex flex-wrap gap-1.5 pt-1">
            {stateEntries.map(([k, v]) => (
              <span
                key={k}
                data-changed={visibleIndex > 0 && steps[visibleIndex - 1]?.state?.[k] !== v}
                className="inline-flex max-w-full items-center gap-1 px-2 py-0.5 rounded border font-mono text-[0.74rem] [overflow-wrap:anywhere]"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  borderColor: "var(--border-hairline)",
                }}
              >
                <span style={{ color: "var(--text-muted)" }}>{k}=</span>
                <span className="font-medium">{String(v)}</span>
              </span>
            ))}
          </div>
        )}
      </div>

      {!revealed && (
        <div
          role="status"
          className="studio-step rounded-xl border p-3 space-y-1"
          style={{
            backgroundColor: "var(--bg-subtle)",
            borderColor: "var(--accent)",
          }}
        >
          <p
            className="text-[0.76rem] font-semibold uppercase tracking-wider"
            style={{ color: "var(--accent)" }}
          >
            Predict Step {idx + 1}
          </p>
          <p className="text-[0.9rem] font-medium">
            {step.sequence !== undefined
              ? "Predict the effect of this line"
              : step.prediction_prompt ||
                "Before revealing: which pointer, cell, or frontier element changes next and why?"}
          </p>
        </div>
      )}
      {/* Step Scrubber Bar */}
      <div
        className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border"
        style={{
          backgroundColor: "var(--bg-subtle)",
          borderColor: "var(--border-hairline)",
        }}
      >
        <button
          type="button"
          disabled={idx === 0}
          onClick={() => goTo(idx - 1)}
          className="inline-flex items-center gap-1 px-2 py-1 rounded text-[0.78rem] font-medium cursor-pointer disabled:opacity-35"
          style={{ color: "var(--text-primary)" }}
        >
          <ChevronLeft className="w-4 h-4" aria-hidden="true" />
          Prev
        </button>

        <div className="flex items-center gap-1.5">
          <span className="text-[0.78rem] font-medium tabular-nums">
            Step {idx + 1} / {steps.length}
          </span>
        </div>

        <button
          type="button"
          disabled={idx >= steps.length - 1 && revealed}
          onClick={() => (!revealed ? cursor.move({ revealed: true }) : goTo(idx + 1))}
          className="inline-flex items-center gap-1 px-2 py-1 rounded text-[0.78rem] font-medium cursor-pointer disabled:opacity-35"
          style={{ color: "var(--accent)" }}
        >
          {!revealed ? "Reveal Step" : "Next"}
          <ChevronRight className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>

      {!inline && (
        <div className="studio-timeline">
          <button
            aria-label={playing ? "Pause playback" : "Play steps"}
            disabled={predictMode || steps.length < 2}
            onClick={() => {
              if (idx === steps.length - 1) cursor.move({ idx: 0 });
              setPlaying(!playing);
            }}
          >
            {playing ? <Pause size={16} /> : <Play size={16} />}
          </button>
          <input
            type="range"
            aria-label="Trace step"
            disabled={predictMode}
            min={1}
            max={steps.length}
            value={idx + 1}
            onChange={(e) => goTo(Number(e.target.value) - 1)}
          />
        </div>
      )}
      {(ask || (inline && expand)) && (
        <div className="flex flex-wrap items-center gap-2">
          {inline && expand && (
            <button className="studio-visualize" onClick={() => expand(trace)}>
              Expand in Workbench
            </button>
          )}
          {ask && (
            <button
              className="studio-visualize"
              onClick={() => {
                setPlaying(false);

                const local = step.sequence !== undefined;
                const subject = local ? "Execution replay" : trace.title;
                const question = revealed
                  ? "Why does this step work?"
                  : "What should I consider before the next move? Please leave the result hidden.";
                const detail = local
                  ? ""
                  : [
                      step.label,
                      ...Object.entries(step.pointers || {}).map(([k, v]) => k + "=" + v),
                      ...stateEntries
                        .filter(([, v]) => typeof v === "number" || typeof v === "boolean")
                        .map(([k, v]) => k + "=" + v),
                    ]
                      .filter(Boolean)
                      .join(", ")
                      .slice(0, 150);
                ask(
                  question +
                    " (" +
                    subject +
                    ", step " +
                    (visibleIndex + 1) +
                    (detail ? " · " + detail : "") +
                    ")"
                );
              }}
            >
              Ask Coach about step {visibleIndex + 1}
            </button>
          )}
          {ask && step.sequence !== undefined && (
            <small>Code and variables stay local. Add any details you want to share.</small>
          )}
        </div>
      )}
    </div>
  );
}

function ArrayRenderer({ step }: { step: TraceStepData }) {
  const values = step.values || [];
  const pointers = step.pointers || {};
  const win = step.window;
  const highlights = new Set(step.highlights || []);

  const pointersByIdx: Record<number, string[]> = {};
  for (const [name, i] of Object.entries(pointers)) {
    if (!pointersByIdx[i]) pointersByIdx[i] = [];
    pointersByIdx[i].push(name);
  }

  return (
    <div className="flex items-end gap-1.5 py-2 min-w-max">
      {values.map((val, i) => {
        const inWindow = Boolean(win && win.length === 2 && i >= win[0] && i <= win[1]);
        const isHighlighted = highlights.has(i);
        const ptrs = pointersByIdx[i] || [];
        return (
          <div key={i} className="flex flex-col items-center gap-1">
            <div className="h-5 flex items-center gap-0.5">
              {ptrs.map((p) => (
                <span
                  key={p}
                  data-trace-item={p}
                  className="px-1.5 py-0.2 rounded text-[0.68rem] font-mono font-semibold"
                  style={{
                    backgroundColor: "var(--action)",
                    color: "var(--accent-text)",
                  }}
                >
                  {p}
                </span>
              ))}
            </div>
            <div
              className="min-w-10 px-2 h-10 whitespace-nowrap rounded-lg border flex items-center justify-center font-mono text-[0.86rem] font-semibold"
              style={{
                backgroundColor: isHighlighted
                  ? "var(--status-warn-bg)"
                  : inWindow
                    ? "var(--accent-soft)"
                    : "var(--bg-subtle)",
                borderColor: isHighlighted
                  ? "var(--status-warn)"
                  : inWindow
                    ? "var(--accent)"
                    : "var(--border-hairline)",
                color: "var(--text-primary)",
              }}
            >
              {String(val)}
            </div>
            <span
              className="text-[0.68rem] font-mono tabular-nums"
              style={{ color: "var(--text-muted)" }}
            >
              {i}
            </span>
          </div>
        );
      })}
    </div>
  );
}

function GridRenderer({ step }: { step: TraceStepData }) {
  const rows = step.rows || [];
  const activeSet = new Set((step.active_cells || []).map(([r, c]) => `${r},${c}`));
  const depSet = new Set((step.dependency_cells || []).map(([r, c]) => `${r},${c}`));

  return (
    <table className="border-collapse font-mono text-[0.78rem]">
      <thead>
        <tr>
          <td />
          {Array.from({ length: Math.max(0, ...rows.map((row) => row.length)) }, (_, i) => (
            <th key={i} scope="col" className="text-xs font-normal pb-1">
              {i}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, r) => (
          <tr key={r}>
            <td className="pr-2 text-[0.68rem] tabular-nums" style={{ color: "var(--text-muted)" }}>
              {r}
            </td>
            {row.map((cell, c) => {
              const key = `${r},${c}`;
              const isActive = activeSet.has(key);
              const isDep = depSet.has(key);
              return (
                <td
                  key={c}
                  className="w-9 h-9 text-center border font-medium"
                  style={{
                    backgroundColor: isActive
                      ? "var(--accent-soft)"
                      : isDep
                        ? "var(--status-warn-bg)"
                        : "var(--bg-subtle)",
                    borderColor: isActive
                      ? "var(--accent)"
                      : isDep
                        ? "var(--status-warn)"
                        : "var(--border-hairline)",
                    color: isActive ? "var(--accent)" : "var(--text-primary)",
                  }}
                >
                  {String(cell)}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function GraphRenderer({ step }: { step: TraceStepData }) {
  const markerId = `trace-arrow-${useId().replaceAll(":", "")}`;
  const nodes = step.nodes || [];
  const edges = step.edges || [];
  const frontier = step.frontier || [];

  const width = 360;
  const height = 220;
  const cx = width / 2;
  const cy = height / 2;
  const radius = Math.min(76, 36 + nodes.length * 9);

  const coords: Record<string, { x: number; y: number }> = {};
  nodes.forEach((n, idx) => {
    const angle = (2 * Math.PI * idx) / Math.max(1, nodes.length) - Math.PI / 2;
    coords[n.id] = {
      x: cx + radius * Math.cos(angle),
      y: cy + radius * Math.sin(angle),
    };
  });

  const statusFill = (status?: string) => {
    if (status === "target") return "var(--accent-soft)";
    if (status === "active") return "var(--action)";
    if (status === "visited") return "var(--status-ok-bg)";
    if (status === "queued") return "var(--status-warn-bg)";
    return "var(--bg-subtle)";
  };

  const statusText = (status?: string) =>
    status === "active" ? "var(--accent-text)" : "var(--text-primary)";

  return (
    <div className="space-y-3">
      <svg viewBox={`0 0 ${width} ${height}`} className="w-full max-w-[380px] mx-auto block">
        <defs>
          <marker
            id={markerId}
            viewBox="0 0 10 10"
            refX="22"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--text-muted)" />
          </marker>
        </defs>
        {edges.map((e, i) => {
          const p1 = coords[e.from];
          const p2 = coords[e.to];
          if (!p1 || !p2) return null;
          const dx = p2.x - p1.x,
            dy = p2.y - p1.y;
          const length = Math.hypot(dx, dy) || 1;
          const bend = edges.some((other) => other.from === e.to && other.to === e.from) ? 24 : 0;
          const mx = (p1.x + p2.x) / 2,
            my = (p1.y + p2.y) / 2;
          const x = mx - (dy / length) * bend,
            y = my + (dx / length) * bend;
          const self = e.from === e.to;
          const d = self
            ? "M " + p1.x + " " + p1.y + " c 42 -38 42 38 0 0"
            : "M " + p1.x + " " + p1.y + " Q " + x + " " + y + " " + p2.x + " " + p2.y;
          return (
            <g key={i}>
              <path
                d={d}
                fill="none"
                stroke={e.highlighted ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth={e.highlighted ? 2.2 : 1.5}
                markerEnd={e.directed === false ? undefined : "url(#" + markerId + ")"}
              />
              {e.weight != null && (
                <text
                  x={self ? mx + 38 : (mx + x) / 2}
                  y={(my + y) / 2 + 4}
                  textAnchor="middle"
                  fontSize="12"
                  fill="var(--text-primary)"
                  stroke="var(--bg-surface)"
                  strokeWidth="5"
                  paintOrder="stroke"
                >
                  {e.weight}
                </text>
              )}
            </g>
          );
        })}
        {nodes.map((n) => {
          const p = coords[n.id];
          if (!p) return null;
          return (
            <g key={n.id}>
              {n.status === "target" && (
                <circle
                  aria-label="Target"
                  cx={p.x}
                  cy={p.y}
                  r="21"
                  fill="none"
                  stroke="var(--accent)"
                  strokeWidth="2"
                />
              )}
              <circle
                cx={p.x}
                cy={p.y}
                r="17"
                fill={statusFill(n.status)}
                stroke={n.status === "active" ? "var(--accent)" : "var(--border-strong)"}
                strokeWidth="1.6"
              />
              <text
                x={p.x}
                y={p.y + 4}
                textAnchor="middle"
                fontSize="12"
                fontFamily="var(--font-mono)"
                fontWeight="600"
                fill={statusText(n.status)}
              >
                {n.label || n.id}
              </text>
            </g>
          );
        })}
      </svg>

      {frontier.length > 0 && (
        <div className="flex items-center gap-2 text-[0.76rem]">
          <span className="font-semibold" style={{ color: "var(--text-muted)" }}>
            {step.frontier_label || "Queue"}:
          </span>
          <div className="flex flex-wrap gap-1">
            {frontier.map((item, i) => (
              <span
                key={`${item}-${i}`}
                className="px-2 py-0.5 rounded border font-mono text-[0.74rem]"
                style={{
                  backgroundColor: "var(--bg-subtle)",
                  borderColor: "var(--border-hairline)",
                }}
              >
                {item}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function LinkedListRenderer({ step }: { step: TraceStepData }) {
  const nodes = step.nodes || [];
  const pointers = step.pointers || {};
  const explicit = nodes.some((n) => n.next_id != null);
  const ptrsByIdx: Record<number, string[]> = {};
  for (const [k, i] of Object.entries(pointers)) {
    if (!ptrsByIdx[i]) ptrsByIdx[i] = [];
    ptrsByIdx[i].push(k);
  }

  return (
    <div className="flex items-end gap-1.5 py-2 min-w-max">
      {nodes.map((n, idx) => {
        const ptrs = ptrsByIdx[idx] || [];
        return (
          <div key={n.id} className="flex items-center gap-1.5">
            <div className="flex flex-col items-center gap-1">
              <div className="h-5 flex items-center gap-0.5">
                {ptrs.map((p) => (
                  <span
                    key={p}
                    data-trace-item={"pointer-" + p}
                    className="px-1.5 py-0.2 rounded text-[0.68rem] font-mono font-semibold"
                    style={{
                      backgroundColor: "var(--action)",
                      color: "var(--accent-text)",
                    }}
                  >
                    {p}
                  </span>
                ))}
              </div>
              <div
                data-trace-item={n.id}
                className="px-3 py-2 rounded-lg border font-mono text-[0.84rem] font-semibold"
                style={{
                  backgroundColor:
                    n.status === "active"
                      ? "var(--accent-soft)"
                      : n.status === "visited"
                        ? "var(--status-ok-bg)"
                        : "var(--bg-subtle)",
                  borderColor: n.status === "active" ? "var(--accent)" : "var(--border-hairline)",
                }}
              >
                {String(n.value ?? n.label ?? n.id)}
              </div>
            </div>
            {explicit && (
              <span className="text-xs font-mono self-end pb-2 pr-3">
                → {n.next_id == null ? "None" : n.next_id === nodes[idx + 1]?.id ? "" : n.next_id}
              </span>
            )}
            {!explicit && idx < nodes.length - 1 && (
              <span
                className="font-mono text-[0.84rem] mb-2"
                style={{ color: "var(--text-muted)" }}
              >
                →
              </span>
            )}
          </div>
        );
      })}
      {!explicit && (
        <span className="font-mono text-[0.76rem] mb-2 ml-1" style={{ color: "var(--text-muted)" }}>
          → None
        </span>
      )}
    </div>
  );
}
