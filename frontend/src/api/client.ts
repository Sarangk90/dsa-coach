import type {
  BootstrapResponse,
  BriefingResponse,
  ChatMessage,
  CompletionItem,
  CurriculumSource,
  DashboardSummary,
  MatrixResponse,
  PatternDrillItem,
  PatternRoadmap,
  RunSolutionResponse,
  ScheduleResponse,
  SessionDetail,
  SessionMode,
  SessionSummary,
  SolutionResponse,
  SSEEvent,
  VisualTracePayload,
} from "./types";

let csrfToken: string | null = null;
let bootstrapPromise: Promise<BootstrapResponse> | null = null;

export class AttemptConflictError extends Error {}

export class ConflictError extends Error {
  etag: string;
  content: string;
  constructor(message: string, etag: string, content: string) {
    super(message);
    this.name = "ConflictError";
    this.etag = etag;
    this.content = content;
  }
}

export async function ensureBootstrap(): Promise<BootstrapResponse> {
  if (!bootstrapPromise) {
    bootstrapPromise = fetch("/api/bootstrap", {
      headers: { Accept: "application/json" },
    }).then(async (res) => {
      if (!res.ok) {
        bootstrapPromise = null;
        throw new Error(`Bootstrap failed (${res.status})`);
      }
      const data = (await res.json()) as BootstrapResponse;
      csrfToken = data.csrf_token;
      return data;
    });
  }
  return bootstrapPromise;
}

async function apiFetch<T>(
  path: string,
  options: RequestInit & { idempotencyKey?: string; ifMatch?: string } = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  if (method !== "GET" && !csrfToken) {
    await ensureBootstrap();
  }

  const headers = new Headers(options.headers || {});
  headers.set("Accept", "application/json");
  if (method !== "GET") {
    if (csrfToken) {
      headers.set("X-Coach-Token", csrfToken);
    }
    if (options.body !== undefined) {
      headers.set("Content-Type", "application/json");
    }
  }
  if (options.idempotencyKey) {
    headers.set("Idempotency-Key", options.idempotencyKey);
  }
  if (options.ifMatch) {
    headers.set("If-Match", options.ifMatch);
  }

  const res = await fetch(path, { ...options, headers });
  if (res.status === 409) {
    const body = await res.json().catch(() => ({}));
    const detail = body?.detail ?? body;
    if (body?.code === "attempt_conflict") throw new AttemptConflictError(detail);
    if (!detail?.etag)
      throw new Error(typeof detail === "string" ? detail : "Attempt changed. Reload to continue.");
    throw new ConflictError(
      detail?.error || "File modified externally",
      detail?.etag || "",
      detail?.content || ""
    );
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const msg =
      typeof body?.detail === "string"
        ? body.detail
        : body?.detail?.error || `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export const api = {
  bootstrap: () => ensureBootstrap(),

  getDashboard: (source: CurriculumSource = "fast_track") =>
    apiFetch<DashboardSummary>(`/api/dashboard?source=${encodeURIComponent(source)}`),

  getSchedule: (source: CurriculumSource = "fast_track", days = 7) =>
    apiFetch<ScheduleResponse>(`/api/schedule?source=${encodeURIComponent(source)}&days=${days}`),

  getPatterns: (source: CurriculumSource = "fast_track") =>
    apiFetch<{ source: string; patterns: PatternRoadmap[] }>(
      `/api/patterns?source=${encodeURIComponent(source)}`
    ),

  getPatternDetail: (patternId: string, source: CurriculumSource = "fast_track") =>
    apiFetch<PatternRoadmap>(
      `/api/patterns/${encodeURIComponent(patternId)}?source=${encodeURIComponent(source)}`
    ),

  getMatrix: (source: CurriculumSource = "fast_track") =>
    apiFetch<MatrixResponse>(`/api/matrix?source=${encodeURIComponent(source)}`),

  listSessions: () =>
    apiFetch<{ sessions: SessionSummary[] }>("/api/sessions?limit=30&include_empty=false"),

  action: (sid: string, action: string, key?: string | null) =>
    apiFetch<SessionDetail>("/api/sessions/" + sid + "/warmup", {
      method: "POST",
      body: JSON.stringify({ action, key }),
    }),
  finishMock: (sid: string) =>
    apiFetch<SessionDetail>("/api/sessions/" + sid + "/mock/finish", {
      method: "POST",
      body: "{}",
    }),
  turn: (sid: string, tid: string) =>
    apiFetch<{ status: string }>("/api/sessions/" + sid + "/turns/" + tid),
  createSession: (payload: {
    launch?: string;
    source?: CurriculumSource;
    presented_refs?: string[];
    mode?: SessionMode;
    pattern_id?: string | null;
    quest_id?: string | null;
    blind_mode?: boolean;
    time_budget_mins?: number | null;
  }) =>
    apiFetch<SessionDetail>("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getSessionMessages: (sessionId: string) =>
    apiFetch<{
      session: SessionDetail;
      messages: ChatMessage[];
      visual_traces: {
        id: string;
        turn_id: string | null;
        trace: VisualTracePayload;
        created_at: string;
      }[];
    }>(`/api/sessions/${encodeURIComponent(sessionId)}/messages`),

  getBriefing: (sessionId: string, source: CurriculumSource = "fast_track") =>
    apiFetch<BriefingResponse>(
      `/api/sessions/${encodeURIComponent(sessionId)}/briefing?source=${source}`
    ),

  updateSessionMode: (
    sessionId: string,
    payload: {
      mode: SessionMode;
      launch?: string;
      source?: CurriculumSource;
      presented_refs?: string[];
      pattern_id?: string | null;
      quest_id?: string | null;
      blind_mode?: boolean;
      time_budget_mins?: number | null;
    }
  ) =>
    apiFetch<SessionDetail>(`/api/sessions/${encodeURIComponent(sessionId)}/mode`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  finishSession: (sessionId: string) =>
    apiFetch<{
      session_id: string;
      extracted: boolean;
      takeaways: { id: string; pattern_id: string; takeaway: string; pitfall: string | null }[];
    }>(`/api/sessions/${encodeURIComponent(sessionId)}/finish`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  recordSolve: (
    payload: {
      quest_id: string;
      success?: boolean;
      time_minutes?: number | null;
      hints_used?: number;
      source?: string;
    },
    idempotencyKey?: string
  ) =>
    apiFetch<{
      quest_id: string;
      title: string;
      pattern_id: string;
      pattern_progress: number;
      already_completed: boolean;
      total_quests_completed: number;
    }>("/api/progress/solve", {
      method: "POST",
      body: JSON.stringify(payload),
      idempotencyKey,
    }),

  recordReview: (
    payload: {
      quest_id: string;
      success: boolean;
      hints_used?: number;
      session_id?: string;
      next_review_in_days?: number | null;
    },
    idempotencyKey?: string
  ) =>
    apiFetch<{
      quest_id: string;
      pattern_id: string;
      review_count: number;
      next_review_in_days: number;
      next_review_date: string;
      stability_days?: number;
      memory_summary?: string;
    }>("/api/progress/review", {
      method: "POST",
      body: JSON.stringify(payload),
      idempotencyKey,
    }),

  rescheduleReview: (payload: { quest_id: string; days_from_now: number }) =>
    apiFetch<{ quest_id: string; next_review_in_days: number; next_review_date: string }>(
      "/api/progress/reschedule",
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  updateInterviewDate: (interviewDate: string | null) =>
    apiFetch<{ interview_date: string | null; days_to_interview: number | null }>(
      "/api/profile/interview-date",
      {
        method: "PUT",
        body: JSON.stringify({ interview_date: interviewDate }),
      }
    ),

  addTakeaway: (patternId: string, payload: { takeaway: string; pitfall?: string | null }) =>
    apiFetch<{ id: string; pattern_id: string; takeaway: string; pitfall: string | null }>(
      `/api/patterns/${encodeURIComponent(patternId)}/takeaways`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  deleteTakeaway: (patternId: string, takeawayId: string) =>
    apiFetch<{ deleted: boolean }>(
      `/api/patterns/${encodeURIComponent(patternId)}/takeaways/${encodeURIComponent(takeawayId)}`,
      { method: "DELETE" }
    ),

  getSolution: (questId: string, blindMode = false, session_id?: string) =>
    apiFetch<SolutionResponse>(
      `/api/solutions/${encodeURIComponent(questId)}?session_id=${session_id || ""}&blind_mode=${blindMode ? "true" : "false"}`
    ),

  saveSolution: (
    questId: string,
    content: string,
    etag: string,
    blindMode = false,
    session_id?: string
  ) =>
    apiFetch<{ quest_id: string; saved: boolean; etag: string }>(
      `/api/solutions/${encodeURIComponent(questId)}?session_id=${session_id || ""}&blind_mode=${blindMode ? "true" : "false"}`,
      {
        method: "PUT",
        body: JSON.stringify({ content, session_id }),
        ifMatch: etag,
      }
    ),

  runSolution: (
    questId: string,
    code: string,
    session_id?: string,
    trace = false,
    scratch = false
  ) =>
    apiFetch<RunSolutionResponse>(`/api/solutions/${encodeURIComponent(questId)}/run`, {
      method: "POST",
      body: JSON.stringify({ code, session_id, trace, scratch }),
    }),

  completeCode: (code: string, line: number, column: number, session_id?: string) =>
    apiFetch<{ items: CompletionItem[] }>("/api/editor/complete", {
      method: "POST",
      body: JSON.stringify({ code, line, column, session_id }),
    }),

  getPatternDrill: (count = 5, source: CurriculumSource = "fast_track") =>
    apiFetch<{ items: PatternDrillItem[] }>(
      `/api/drill/patterns?count=${count}&source=${encodeURIComponent(source)}`
    ),

  recordPatternDrill: (
    payload: {
      pattern_id: string;
      correct: boolean;
      quest_id?: string | null;
      session_id?: string;
    },
    idempotencyKey?: string
  ) =>
    apiFetch<{
      pattern_id: string;
      attempts: number;
      passes: number;
      stability_days: number;
      peak_stability_days: number;
    }>("/api/drill/record", { idempotencyKey, method: "POST", body: JSON.stringify(payload) }),
};

export async function streamChatTurn(
  sessionId: string,
  message: string,
  options: {
    turnId?: string;
    source?: CurriculumSource;
    assistance?: boolean;
    attemptKey?: string | null;
    signal?: AbortSignal;
    onEvent: (ev: SSEEvent) => void;
  }
): Promise<void> {
  if (!csrfToken) {
    await ensureBootstrap();
  }

  const res = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      ...(csrfToken ? { "X-Coach-Token": csrfToken } : {}),
    },
    body: JSON.stringify({
      message,
      turn_id: options.turnId,
      source: options.source,
      assistance: options.assistance,
      attempt_key: options.attemptKey,
    }),
    signal: options.signal,
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body?.detail || `Chat stream failed (${res.status})`);
  }

  const reader = res.body?.getReader();
  if (!reader) {
    throw new Error("Streaming response body unavailable");
  }

  const decoder = new TextDecoder();
  let buffer = "";
  let complete = false;

  const flushBlock = (block: string) => {
    const lines = block.split("\n");
    let eventName = "message";
    const dataLines: string[] = [];
    for (const rawLine of lines) {
      const line = rawLine.trimEnd();
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (!dataLines.length) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(dataLines.join("\n"));
    } catch {
      return;
    }
    if (eventName === "done") complete = true;
    options.onEvent({ event: eventName, data: parsed });
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep = buffer.indexOf("\n\n");
    while (sep !== -1) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      if (block.trim()) flushBlock(block);
      sep = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) {
    flushBlock(buffer);
  }
  if (!complete) throw new Error("Connection interrupted. Checking saved progress.");
}
