import { useEffect, useId, useState } from "react";
import { ChevronLeft, ChevronRight, Eye, HelpCircle } from "lucide-react";
import type { VisualTracePayload } from "../../api/types";

interface VisualTraceDrawerProps {
  trace: VisualTracePayload;
  keyboardNavigation?: boolean;
}

interface TraceStepData {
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
  nodes?: { id: string; label?: string; value?: string | number; status?: string; next_id?: string | null }[];
  edges?: { from: string; to: string; weight?: string | number | null; directed?: boolean; highlighted?: boolean }[];
  frontier?: string[];
  frontier_label?: string;
}

export function VisualTraceDrawer({
  trace,
  keyboardNavigation = true,
}: VisualTraceDrawerProps) {
  const steps = (trace.steps || []) as TraceStepData[];
  const [idx, setIdx] = useState(0);
  const [predictMode, setPredictMode] = useState(false);
  const [revealed, setRevealed] = useState(true);

  useEffect(() => {
    setIdx(0);
    setRevealed(true);
  }, [trace]);

  const goTo = (nextIdx: number) => {
    const clamped = Math.max(0, Math.min(steps.length - 1, nextIdx));
    setIdx(clamped);
    if (predictMode && clamped > idx) {
      setRevealed(false);
    } else {
      setRevealed(true);
    }
  };

  useEffect(() => {
    if (!keyboardNavigation) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (e.key === "ArrowLeft") goTo(idx - 1);
      if (e.key === "ArrowRight") {
        if (!revealed) setRevealed(true);
        else goTo(idx + 1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [idx, keyboardNavigation, revealed, predictMode]);

  if (steps.length === 0) {
    return (
      <p className="text-[0.84rem]" style={{ color: "var(--text-muted)" }}>
        Empty trace.
      </p>
    );
  }

  const step = steps[idx] || steps[0];
  const stateEntries = Object.entries(step.state || {});

  return (
    <div className="space-y-4" data-testid="visual-trace-drawer">
      {/* Trace Header */}
      <div className="flex items-start justify-between gap-3">
        <div>
          <span
            className="text-[0.7rem] font-semibold uppercase tracking-wider"
            style={{ color: "var(--accent)" }}
          >
            {(trace.kind || "array").replace("_", " ")} trace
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
            const next = !predictMode;
            setPredictMode(next);
            if (!next) setRevealed(true);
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
          onClick={() => (!revealed ? setRevealed(true) : goTo(idx + 1))}
          className="inline-flex items-center gap-1 px-2 py-1 rounded text-[0.78rem] font-medium cursor-pointer disabled:opacity-35"
          style={{ color: "var(--accent)" }}
        >
          {!revealed ? "Reveal" : "Next"}
          <ChevronRight className="w-4 h-4" aria-hidden="true" />
        </button>
      </div>

      {/* Main Visualization Canvas OR Predict Pause Card */}
      {!revealed ? (
        <div
          className="rounded-xl border p-5 text-center space-y-3"
          style={{
            backgroundColor: "var(--bg-subtle)",
            borderColor: "var(--accent)",
          }}
        >
          <p className="text-[0.76rem] font-semibold uppercase tracking-wider" style={{ color: "var(--accent)" }}>
            Predict Step {idx + 1}
          </p>
          <p className="text-[0.9rem] font-medium">
            {step.prediction_prompt ||
              "Before revealing: which pointer, cell, or frontier element changes next and why?"}
          </p>
          <button
            type="button"
            onClick={() => setRevealed(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[0.8rem] font-medium cursor-pointer"
            style={{
              backgroundColor: "var(--accent)",
              color: "var(--accent-text)",
            }}
          >
            <Eye className="w-3.5 h-3.5" aria-hidden="true" />
            Reveal Step
          </button>
        </div>
      ) : (
        <>
          <div
            className="rounded-xl border p-4 overflow-x-auto scroll-contain"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-hairline)",
            }}
          >
            {trace.kind === "array" && <ArrayRenderer step={step} />}
            {trace.kind === "grid" && <GridRenderer step={step} />}
            {trace.kind === "graph" && <GraphRenderer step={step} />}
            {trace.kind === "linked_list" && <LinkedListRenderer step={step} />}
          </div>

          {/* Step Explanation & Variable State */}
          <div
            className="rounded-xl border p-3.5 space-y-2.5"
            style={{
              backgroundColor: "var(--bg-subtle)",
              borderColor: "var(--border-hairline)",
            }}
          >
            <div className="text-[0.86rem] font-semibold">{step.label}</div>
            <p className="text-[0.82rem] leading-relaxed" style={{ color: "var(--text-secondary)" }}>
              {step.explanation}
            </p>
            {stateEntries.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {stateEntries.map(([k, v]) => (
                  <span
                    key={k}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded border font-mono text-[0.74rem]"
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
        </>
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
                  className="px-1.5 py-0.2 rounded text-[0.68rem] font-mono font-semibold"
                  style={{
                    backgroundColor: "var(--accent)",
                    color: "var(--accent-text)",
                  }}
                >
                  {p}
                </span>
              ))}
            </div>
            <div
              className="w-10 h-10 rounded-lg border flex items-center justify-center font-mono text-[0.86rem] font-semibold"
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
            <span className="text-[0.68rem] font-mono tabular-nums" style={{ color: "var(--text-muted)" }}>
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
    if (status === "active") return "var(--accent)";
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
          return (
            <line
              key={`${e.from}-${e.to}-${i}`}
              x1={p1.x}
              y1={p1.y}
              x2={p2.x}
              y2={p2.y}
              stroke={e.highlighted ? "var(--accent)" : "var(--border-strong)"}
              strokeWidth={e.highlighted ? 2.2 : 1.5}
              markerEnd={e.directed === false ? undefined : `url(#${markerId})`}
            />
          );
        })}
        {nodes.map((n) => {
          const p = coords[n.id];
          if (!p) return null;
          return (
            <g key={n.id}>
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
                    className="px-1.5 py-0.2 rounded text-[0.68rem] font-mono font-semibold"
                    style={{
                      backgroundColor: "var(--accent)",
                      color: "var(--accent-text)",
                    }}
                  >
                    {p}
                  </span>
                ))}
              </div>
              <div
                className="px-3 py-2 rounded-lg border font-mono text-[0.84rem] font-semibold"
                style={{
                  backgroundColor:
                    n.status === "active"
                      ? "var(--accent-soft)"
                      : n.status === "visited"
                      ? "var(--status-ok-bg)"
                      : "var(--bg-subtle)",
                  borderColor:
                    n.status === "active" ? "var(--accent)" : "var(--border-hairline)",
                }}
              >
                {String(n.value ?? n.label ?? n.id)}
              </div>
            </div>
            {idx < nodes.length - 1 && (
              <span className="font-mono text-[0.84rem] mb-2" style={{ color: "var(--text-muted)" }}>
                →
              </span>
            )}
          </div>
        );
      })}
      <span className="font-mono text-[0.76rem] mb-2 ml-1" style={{ color: "var(--text-muted)" }}>
        → None
      </span>
    </div>
  );
}
