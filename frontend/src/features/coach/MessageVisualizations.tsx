import { useContext, useRef, useEffect, useId, useMemo, useState } from "react";
import type { VisualTracePayload } from "../../api/types";
import { VisualTraceDrawer, TraceActions } from "./VisualTraceDrawer";

const MAX_DSVIZ_LENGTH = 32_000;
const MAX_TRACE_STEPS = 20;
const TRACE_KINDS = ["array", "grid", "graph", "linked_list"] as const;

type TraceKind = (typeof TRACE_KINDS)[number];
type Scalar = string | number;

export interface QnaSubmissionMeta {
  key?: string;
  question?: string;
  preference?: boolean;
  patternId?: string;
  correct?: boolean;
}

interface MessageVisualizationProps {
  cardKey?: string;
  language: "mermaid" | "dsviz" | "qna";
  source: string;
  isStreaming?: boolean;
  onQnaAnswer?: (answer: string, meta?: QnaSubmissionMeta) => void | boolean | Promise<boolean>;
  answeredQna?: Record<string, string>;
}

export function MessageVisualization({
  cardKey,
  language,
  source,
  isStreaming = false,
  onQnaAnswer,
  answeredQna,
}: MessageVisualizationProps) {
  const { restricted } = useContext(TraceActions);
  if (restricted && language !== "qna") return <p>Diagram hidden during blind practice.</p>;
  if (isStreaming) {
    return (
      <div
        className="rounded-lg border px-3 py-2 text-[0.8rem]"
        data-preparing={language}
        role="status"
        style={{
          backgroundColor: "var(--bg-subtle)",
          borderColor: "var(--border-hairline)",
          color: "var(--text-muted)",
        }}
      >
        {language === "mermaid"
          ? "Preparing diagram…"
          : language === "qna"
            ? "Preparing quick check…"
            : "Building visual trace…"}
      </div>
    );
  }
  if (language === "qna") {
    return (
      <InlineQnaCard
        cardKey={cardKey}
        source={source}
        onAnswer={onQnaAnswer}
        answeredQna={answeredQna}
      />
    );
  }
  return language === "mermaid" ? (
    <MermaidDiagram source={source} />
  ) : (
    <DsvizDiagram source={source} />
  );
}

interface ParsedQna {
  question: string;
  options: string[];
  pattern_id?: string;
  correct_option?: string;
  allow_custom: boolean;
}

function parseQnaSpec(source: string): ParsedQna | null {
  if (!source.trim() || source.length > 8000) return null;
  let parsed: unknown;
  try {
    parsed = JSON.parse(source);
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
  const obj = parsed as Record<string, unknown>;
  const question = typeof obj.question === "string" ? obj.question.trim() : "";
  const rawOptions = Array.isArray(obj.options) ? obj.options : [];
  const options = rawOptions
    .map((o) => (typeof o === "string" ? o.trim() : ""))
    .filter(Boolean)
    .slice(0, 6);
  if (!question || options.length < 2) return null;
  return {
    question,
    options,
    pattern_id: typeof obj.pattern_id === "string" ? obj.pattern_id.trim() : undefined,
    correct_option: typeof obj.correct_option === "string" ? obj.correct_option.trim() : undefined,
    allow_custom: obj.allow_custom !== false,
  };
}

function InlineQnaCard({
  cardKey,
  source,
  onAnswer,
  answeredQna,
}: {
  source: string;
  cardKey?: string;
  onAnswer?: (answer: string, meta?: QnaSubmissionMeta) => void | boolean | Promise<boolean>;
  answeredQna?: Record<string, string>;
}) {
  const spec = useMemo(() => parseQnaSpec(source), [source]);
  const [localSelected, setLocalSelected] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [expired, setExpired] = useState(false);
  const [customDraft, setCustomDraft] = useState("");
  const [prior] = useState(() => {
    try {
      return cardKey ? sessionStorage.getItem(cardKey) : null;
    } catch {
      return null;
    }
  });
  const selected =
    localSelected ??
    prior ??
    (spec && answeredQna ? (answeredQna[cardKey || spec.question] ?? null) : null);

  const locked = useRef(false);
  if (!spec) {
    return <VisualizationFallback message="This quick check could not be rendered." source="" />;
  }

  const submitChoice = async (choice: string, custom = false) => {
    if (!onAnswer || selected !== null || expired || locked.current) return;
    locked.current = true;
    setSubmitting(true);
    const meta: QnaSubmissionMeta = {
      key: cardKey,
      question: spec.question,
      preference: !custom && !spec.pattern_id && !spec.correct_option,
      ...(!custom && spec.pattern_id && spec.correct_option
        ? {
            patternId: spec.pattern_id,
            correct: choice.toLowerCase() === spec.correct_option.toLowerCase(),
          }
        : {}),
    };
    try {
      const accepted = await onAnswer(choice, meta);
      if (accepted === false) {
        setExpired(true);
        return;
      }
      try {
        if (cardKey) sessionStorage.setItem(cardKey, choice);
      } catch {}
      setLocalSelected(choice);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      data-testid="inline-qna-card"
      className="my-3 rounded-xl border p-4 space-y-3"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderColor: selected || expired ? "var(--border-hairline)" : "var(--accent)",
        boxShadow: "var(--shadow-subtle)",
      }}
    >
      <div className="flex items-center justify-between gap-2">
        <span
          className="text-[0.7rem] font-semibold uppercase tracking-wider"
          style={{ color: "var(--accent)" }}
        >
          {!spec.pattern_id && !spec.correct_option ? "Your choice" : "Quick Check"}
        </span>
        {(expired || selected) && (
          <span className="text-[0.72rem] font-medium" style={{ color: "var(--text-muted)" }}>
            {expired ? "Expired" : "Answered"}
          </span>
        )}
      </div>

      <p
        className="text-[0.9rem] font-medium leading-snug"
        style={{ color: "var(--text-primary)" }}
      >
        {spec.question}
      </p>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        {spec.options.map((opt, idx) => {
          const isPicked = selected === opt;
          const isCorrect =
            selected !== null &&
            spec.correct_option &&
            opt.toLowerCase() === spec.correct_option.toLowerCase();
          let borderColor = "var(--border-hairline)";
          let backgroundColor = "var(--bg-subtle)";
          if (selected !== null) {
            if (isCorrect) {
              borderColor = "var(--status-ok)";
              backgroundColor = "var(--status-ok-bg)";
            } else if (isPicked && spec.correct_option) {
              borderColor = "var(--status-danger)";
              backgroundColor = "var(--status-danger-bg)";
            } else if (isPicked) {
              borderColor = "var(--accent)";
              backgroundColor = "var(--accent-soft)";
            }
          }
          return (
            <button
              key={`${opt}-${idx}`}
              type="button"
              disabled={!onAnswer || selected !== null || submitting || expired}
              onClick={() => void submitChoice(opt)}
              className="px-3 py-2 rounded-lg border text-left text-[0.83rem] font-medium flex items-center gap-2 transition-colors cursor-pointer disabled:cursor-default"
              style={{ borderColor, backgroundColor, color: "var(--text-primary)" }}
            >
              <span
                className="text-[0.72rem] font-mono tabular-nums shrink-0"
                style={{ color: "var(--text-muted)" }}
              >
                {idx + 1}.
              </span>
              <span>{opt}</span>
            </button>
          );
        })}
      </div>

      {onAnswer && spec.allow_custom && selected === null && !expired && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const trimmed = customDraft.trim();
            if (!trimmed) return;
            void submitChoice(trimmed, true);
          }}
          className="flex items-center gap-2 pt-1"
        >
          <input
            type="text"
            value={customDraft}
            onChange={(e) => setCustomDraft(e.target.value)}
            placeholder="Or type your own short answer…"
            className="flex-1 px-2.5 py-1.5 rounded-lg border text-[0.82rem] focus:outline-none"
            style={{
              backgroundColor: "var(--bg-subtle)",
              borderColor: "var(--border-hairline)",
              color: "var(--text-primary)",
            }}
          />
          <button
            type="submit"
            disabled={submitting || !customDraft.trim()}
            className="px-3 py-1.5 rounded-lg text-[0.78rem] font-medium cursor-pointer disabled:opacity-40"
            style={{
              backgroundColor: "var(--action)",
              color: "var(--accent-text)",
            }}
          >
            Reply
          </button>
        </form>
      )}
    </div>
  );
}

function readCurrentTheme(): "light" | "dark" {
  return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

let mermaidQueue = Promise.resolve();
function MermaidDiagram({ source }: { source: string }) {
  const generatedId = useId().replaceAll(":", "");
  const [svg, setSvg] = useState("");
  const [error, setError] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">(readCurrentTheme);

  useEffect(() => {
    const observer = new MutationObserver(() => setTheme(readCurrentTheme()));
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    let active = true;
    const renderId = `coach-diagram-${generatedId}`;
    setSvg("");
    setError(false);

    mermaidQueue = mermaidQueue
      .then(() => import("mermaid"))
      .then(({ default: mermaid }) => {
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "strict",
          theme: theme === "dark" ? "dark" : "neutral",
          flowchart: { htmlLabels: false },
        });
        return mermaid.render(renderId, source);
      })
      .then(({ svg: renderedSvg }) => {
        if (active) setSvg(renderedSvg);
      })
      .catch(() => {
        // Mermaid can append stray error SVG containers to document.body on failed parses.
        document.getElementById(`d${renderId}`)?.remove();
        document.getElementById(renderId)?.remove();
        if (active) setError(true);
      });

    return () => {
      active = false;
    };
  }, [generatedId, source, theme]);

  if (error) {
    return (
      <VisualizationFallback
        message="This Mermaid diagram could not be rendered. The source is shown below."
        source={source}
      />
    );
  }

  if (!svg) {
    return (
      <p className="text-[0.8rem]" role="status" style={{ color: "var(--text-muted)" }}>
        Rendering diagram…
      </p>
    );
  }

  return (
    <div
      className="overflow-x-auto rounded-lg border p-3"
      data-testid="mermaid-diagram"
      role="img"
      aria-label="Mermaid diagram"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderColor: "var(--border-hairline)",
      }}
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}

function DsvizDiagram({ source }: { source: string }) {
  const trace = useMemo(() => parseDsviz(source), [source]);
  const { compact } = useContext(TraceActions);
  const [opened, setOpened] = useState(false);
  if (!trace) {
    return (
      <VisualizationFallback
        message="This DSA visualization is invalid or too large to render. The source is shown below."
        source={source}
      />
    );
  }

  return (
    <div
      className="rounded-lg border p-3 sm:p-4"
      data-testid="inline-dsviz"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderColor: "var(--border-hairline)",
      }}
    >
      {compact && (
        <button
          className="studio-visualize"
          aria-expanded={opened}
          onClick={() => setOpened(!opened)}
        >
          {opened ? "Hide" : "View"} earlier example · {trace.title}
        </button>
      )}
      <div hidden={compact && !opened}>
        <VisualTraceDrawer inline trace={trace} keyboardNavigation={false} />
      </div>
    </div>
  );
}

function VisualizationFallback({ message, source }: { message: string; source: string }) {
  return (
    <div
      className="rounded-lg border p-3"
      style={{
        backgroundColor: "var(--bg-subtle)",
        borderColor: "var(--border-hairline)",
      }}
    >
      <p className="mb-2 text-[0.8rem]" role="alert" style={{ color: "var(--status-danger)" }}>
        {message}
      </p>
      <pre className="!m-0 !p-0 !border-0 !bg-transparent">
        <code>{source}</code>
      </pre>
    </div>
  );
}

export function parseDsviz(source: string): VisualTracePayload | null {
  if (source.length > MAX_DSVIZ_LENGTH) return null;

  let parsed: unknown;
  try {
    parsed = JSON.parse(source);
  } catch {
    return null;
  }

  if (
    !isRecord(parsed) ||
    !TRACE_KINDS.includes(parsed.kind as TraceKind) ||
    typeof parsed.title !== "string" ||
    parsed.title.length > 140 ||
    !Array.isArray(parsed.steps) ||
    parsed.steps.length === 0 ||
    parsed.steps.length > MAX_TRACE_STEPS
  ) {
    return null;
  }

  const kind = parsed.kind as TraceKind;
  const steps = parsed.steps.map((step) => sanitizeStep(kind, step));
  if (steps.some((step) => step === null)) return null;

  return {
    kind,
    title: parsed.title,
    ...(typeof parsed.subtitle === "string" && parsed.subtitle.length <= 200
      ? { subtitle: parsed.subtitle }
      : {}),
    steps: steps as Record<string, unknown>[],
  };
}

function sanitizeStep(kind: TraceKind, value: unknown): Record<string, unknown> | null {
  if (!isRecord(value)) return null;

  const step: Record<string, unknown> = {};
  if (typeof value.label === "string") step.label = value.label.slice(0, 160);
  if (typeof value.explanation === "string") {
    step.explanation = value.explanation.slice(0, 600);
  }
  if (typeof value.prediction_prompt === "string") {
    step.prediction_prompt = value.prediction_prompt.slice(0, 240);
  }
  if (isRecord(value.state)) {
    step.state = Object.fromEntries(
      Object.entries(value.state)
        .slice(0, 20)
        .map(([key, v]) => {
          const text = typeof v === "string" ? v : JSON.stringify(v);
          return [key.slice(0, 50), text.length > 160 ? text.slice(0, 159) + "…" : text];
        })
    );
  }

  if (kind === "array") {
    if (!isScalarArray(value.values, 30) || value.values.length === 0) return null;
    step.values = value.values.map((item) => String(item).slice(0, 80));
    step.pointers = sanitizePointers(value.pointers, value.values.length);
    step.highlights = sanitizeIndices(value.highlights, value.values.length);
    step.window = sanitizeWindow(value.window, value.values.length);
  } else if (kind === "grid") {
    const rows = sanitizeRows(value.rows);
    if (!rows) return null;
    step.rows = rows;
    step.active_cells = sanitizeCells(value.active_cells, rows);
    step.dependency_cells = sanitizeCells(value.dependency_cells, rows);
  } else {
    const nodes = sanitizeNodes(value.nodes, kind === "graph" ? 16 : 20);
    if (!nodes || nodes.length === 0) return null;
    step.nodes = nodes;
    if (kind === "graph") {
      step.edges = sanitizeEdges(value.edges, nodes);
      step.frontier = isScalarArray(value.frontier, 30) ? value.frontier.map(String) : [];
      if (typeof value.frontier_label === "string") {
        step.frontier_label = value.frontier_label.slice(0, 60);
      }
    }
    if (kind === "linked_list") {
      step.pointers = sanitizePointers(value.pointers, nodes.length);
    }
  }

  return step;
}

function sanitizePointers(value: unknown, length: number): Record<string, number> {
  if (!isRecord(value)) return {};
  return Object.fromEntries(
    Object.entries(value)
      .filter(
        ([key, index]) =>
          key.length <= 30 &&
          typeof index === "number" &&
          Number.isInteger(index) &&
          index >= 0 &&
          index < length
      )
      .slice(0, 10)
  ) as Record<string, number>;
}

function sanitizeIndices(value: unknown, length: number): number[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter(
      (index): index is number =>
        typeof index === "number" && Number.isInteger(index) && index >= 0 && index < length
    )
    .slice(0, 30);
}

function sanitizeWindow(value: unknown, length: number): number[] | null {
  if (
    Array.isArray(value) &&
    value.length === 2 &&
    value.every(
      (index) =>
        typeof index === "number" && Number.isInteger(index) && index >= 0 && index < length
    )
  ) {
    return value as number[];
  }
  return null;
}

function sanitizeRows(value: unknown): Scalar[][] | null {
  if (
    !Array.isArray(value) ||
    value.length === 0 ||
    value.length > 12 ||
    !value.every((row) => isScalarArray(row, 12) && row.length > 0)
  ) {
    return null;
  }
  return value.map((row) => row.map((cell: Scalar) => String(cell).slice(0, 40)));
}

function sanitizeCells(value: unknown, rows: Scalar[][]): number[][] {
  if (!Array.isArray(value)) return [];
  return value
    .filter(
      (cell): cell is [number, number] =>
        Array.isArray(cell) &&
        cell.length === 2 &&
        Number.isInteger(cell[0]) &&
        Number.isInteger(cell[1]) &&
        cell[0] >= 0 &&
        cell[0] < rows.length &&
        cell[1] >= 0 &&
        cell[1] < rows[cell[0]].length
    )
    .slice(0, 40);
}

function sanitizeNodes(value: unknown, limit: number): Record<string, unknown>[] | null {
  if (!Array.isArray(value) || value.length > limit) return null;
  const nodes: Record<string, unknown>[] = [];
  for (const node of value) {
    if (!isRecord(node) || typeof node.id !== "string" || node.id.length > 50) {
      return null;
    }
    nodes.push({
      id: node.id,
      ...(node.next_id === null || typeof node.next_id === "string"
        ? { next_id: node.next_id }
        : {}),
      ...(typeof node.label === "string" ? { label: node.label.slice(0, 50) } : {}),
      ...(isScalar(node.value) ? { value: String(node.value).slice(0, 50) } : {}),
      ...(typeof node.status === "string" ? { status: node.status.slice(0, 30) } : {}),
    });
  }
  return nodes;
}

function sanitizeEdges(
  value: unknown,
  nodes: Record<string, unknown>[]
): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  const nodeIds = new Set(nodes.map((node) => node.id));
  return value
    .filter(
      (edge) =>
        isRecord(edge) &&
        typeof edge.from === "string" &&
        typeof edge.to === "string" &&
        nodeIds.has(edge.from) &&
        nodeIds.has(edge.to)
    )
    .slice(0, 32)
    .map((edge) => ({
      from: edge.from as string,
      to: edge.to as string,
      ...(typeof edge.directed === "boolean" ? { directed: edge.directed } : {}),
      ...(typeof edge.highlighted === "boolean" ? { highlighted: edge.highlighted } : {}),
      ...(isScalar(edge.weight) ? { weight: edge.weight } : {}),
    }));
}

function isScalarArray(value: unknown, limit: number): value is Scalar[] {
  return Array.isArray(value) && value.length <= limit && value.every((item) => isScalar(item));
}

function isScalar(value: unknown): value is Scalar {
  return typeof value === "string" || typeof value === "number";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
