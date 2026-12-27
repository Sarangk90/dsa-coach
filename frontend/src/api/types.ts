export type SurfaceView = "coach" | "progress";
export type ProgressSubTab = "up_next" | "patterns" | "matrix";
export type SessionMode = "greeting" | "learning" | "practicing" | "reviewing" | "simulating";
export type MasteryState =
  "to_do" | "learning" | "explained" | "coded" | "verified" | "interview_ready";
export type FinishOutcome = "progressed" | "shaky" | "missed" | "self_reported";
export type MemoryState = "fresh" | "fading" | "rusty" | "unseen";
export type CurriculumSource = "fast_track" | "neetcode_150" | "all";

export interface BootstrapResponse {
  csrf_token: string;
  version: string;
  /** This page is open on another device, such as a phone. */
  remote: boolean;
  ai: {
    available: boolean;
    provider: string | null;
    message: string;
  };
}

export interface ReviewItem {
  quest_id: string;
  title: string;
  pattern_id: string;
  pattern_name: string;
  difficulty: string;
  slice: number;
  leetcode_url: string;
  due_date: string;
  urgency: "overdue" | "due_today" | "upcoming";
  days_overdue: number;
  review_count: number;
  last_failed: boolean;
  mastery_state: MasteryState;
  earlier_solve?: boolean;
  retrievability?: number | null;
  memory_state?: MemoryState;
  stability_days?: number;
  memory_summary?: string;
  deferred: boolean;
}

export interface SmartReviewPlan {
  mode: "yesterday" | "rusty_pattern" | "fading_interleaved" | "fresh_ahead";
  time_phrase?: string | null;
  pattern_id?: string | null;
  pattern_name?: string | null;
  items: ReviewItem[];
}

export interface DashboardSummary {
  warmup_closed?: boolean;
  extra_review?: ReviewItem;
  source: string;
  profile: {
    name: string;
    interview_date: string | null;
    days_to_interview: number | null;
  };
  stats: {
    completed: number;
    total_problems: number;
    overall_progress: number;
    readiness_score?: number;
    avg_stability_days?: number;
    weekly_reps?: number;
    cold_recall_rate?: number | null;
    memory_health?: {
      fresh: number;
      fading: number;
      rusty: number;
    };
    streak_days: number;
    total_solved: number;
    earlier_solves: number;
    coded_count: number;
    /** null while the Explained label is off */
    explained_count: number | null;
    /** Problems that needed a shown solution once and were later done alone */
    alone_after_help: number;
    verified_count: number;
    interview_ready_count: number;
    due_reviews_count: number;
    overdue_count: number;
  };
  review_batch: {
    cap: number;
    today: ReviewItem[];
    overflow_count: number;
    all_due_count: number;
  };
  smart_review_plan?: SmartReviewPlan;
  next_up: {
    kind: "review" | "practice";
    quest_id: string;
    title: string;
    pattern_id: string;
    pattern_name: string;
    reason: string;
    blind_recommended: boolean;
  } | null;
  ai: {
    available: boolean;
    provider: string | null;
    message: string;
  };
}

export interface ScheduleResponse {
  unplaced_overflow_count?: number;
  source: string;
  daily_cap: number;
  overflow_count: number;
  days: {
    date: string;
    is_today: boolean;
    items: ReviewItem[];
  }[];
}

export interface PatternTakeaway {
  id: string;
  takeaway: string;
  pitfall: string | null;
  session_id: string | null;
  created_at: string;
}

export interface PatternProblem {
  problem_id: string;
  title: string;
  difficulty: string;
  slice: number;
  leetcode_url: string;
  solved: boolean;
  earlier_solve: boolean;
  mastery_state: MasteryState;
  memory_state?: MemoryState;
  retrievability?: number | null;
  stability_days?: number | null;
  memory_summary?: string | null;
  urgency: string;
  next_review_date: string | null;
  review_count: number;
  hints_used: number;
  last_practiced: string | null;
}

export interface MasteryBreakdown {
  overall: number;
  tier: "unseen" | "starting" | "building" | "strong" | "interview_ready";
  coverage: number;
  retention: number;
  recognition: number;
  concepts: number;
}

export interface PatternRoadmap {
  pattern_id: string;
  pattern_name: string;
  description: string;
  progress: number;
  solved: number;
  total: number;
  explored: number;
  explained: number;
  coded: number;
  /** Problems that have tests. Only these can be implemented here. */
  testable: number;
  practise_next: string | null;
  interview_ready: number;
  overdue_count: number;
  due_today_count: number;
  mastered: boolean;
  memory_state?: MemoryState;
  avg_retrievability?: number | null;
  avg_stability_days?: number;
  memory_summary?: string;
  recognition_state?: MemoryState | "untested";
  mastery_breakdown?: MasteryBreakdown;
  concepts: { concept: string; understood: boolean; notes: string }[];
  mistakes: {
    id: string;
    quest_id: string;
    mistake_type: string;
    description: string;
    lesson_learned: string | null;
    recurrence_count: number;
  }[];
  takeaways: PatternTakeaway[];
  problems: PatternProblem[];
}

export interface MatrixCellEvent {
  event_type: string;
  success: boolean;
  time_minutes: number | null;
}

export interface MatrixResponse {
  days: string[];
  today: string;
  patterns: {
    pattern_id: string;
    pattern_name: string;
    done: number;
    total: number;
    concept_notes: { concept: string; notes: string; understood: boolean }[];
    problems: {
      problem_id: string;
      name: string;
      difficulty: string;
      slice: number;
      status: string;
      mastery_state: MasteryState;
      solved: boolean;
      earlier_solve: boolean;
      first_solved: string | null;
      next_review_date: string | null;
      leetcode_url: string;
      cells: Record<string, string>;
      cell_events: Record<string, MatrixCellEvent>;
      mistakes: {
        mistake_type: string;
        description: string;
        lesson_learned: string | null;
        recurrence_count: number;
      }[];
    }[];
  }[];
}

export interface SessionSummary {
  id: string;
  created_at: string;
  updated_at: string;
  session_type: string;
  current_pattern: string | null;
  current_quest: string | null;
  metadata?: Record<string, unknown>;
  message_count: number;
  display_title?: string;
  first_message: string | null;
}

export interface Attempt {
  lesson_turn?: string;
  activity?: "relearning";
  explained?: string | boolean;
  tested?: boolean;
  pattern_name?: string;
  key: string;
  title: string;
  hints: number;
  status: string;
  next_review_date?: string;
  memory_summary?: string;
}
/** What the server knows about the attempt behind the editor. */
export interface AttemptView {
  id: string;
  kind: "practice" | "review" | "mock";
  status: string;
  has_tests: boolean;
  coded: boolean;
  solution_shown_today: boolean;
  draft_code: string | null;
  state: MasteryState;
  /** Accepted explanation points. Empty until the Explained label is released. */
  points: ExplanationPoint[];
}
export type ExplanationPoint = "approach" | "why" | "edge_cases" | "complexity";
export interface ResultCardData {
  headline: string;
  done: string[];
  note: string;
  next_step: string;
}
/** The coach thinks that the learner is stuck. Nothing is recorded yet. */
export interface MissSuggested {
  label: string;
  attempt_id: string;
}
/** What the last finished attempt showed, from a button or from the coach. */
export interface SessionResult {
  questId: string;
  status: FinishResult["status"];
  message: string;
  detail: string;
  card: ResultCardData | null;
}
export interface FinishResult {
  attempt_id: string;
  status: "recorded" | "saved" | "nothing";
  credit: string | null;
  state: MasteryState;
  next_review_date: string | null;
  message: string;
  memory_summary: string;
  card: ResultCardData | null;
}
export interface SessionDetail {
  display_title?: string;
  server_time?: string;
  id: string;
  user_id: string;
  created_at: string;
  updated_at: string;
  session_type: string;
  current_pattern: string | null;
  current_quest: string | null;
  mode: SessionMode;
  blind_mode: boolean;
  time_budget_mins?: number | null;
  metadata: Record<string, unknown> & {
    review_queue?: Attempt[];
    warmup_state?: string;
    study_date?: string;
    mock_started_at?: string;
    mock_finished_at?: string;
    assisted?: boolean;
    mock_repeat?: boolean;
    debrief?: Record<string, string>;
  };
}

export interface ChatMessage {
  attempt_key?: string | null;
  visual_allowed?: boolean;
  id: string;
  role: "user" | "assistant" | "tool_call";
  content?: string;
  thinking?: string | null;
  tool_name?: string | null;
  tool_args?: Record<string, unknown> | null;
  turn_id?: string | null;
  created_at: string;
}

export interface VisualTracePayload {
  kind: "array" | "grid" | "graph" | "linked_list";
  title: string;
  subtitle?: string;
  steps: Record<string, unknown>[];
}

export interface BriefingResponse {
  resume_target?: { id: string; title: string };
  warmup_closed?: boolean;
  days_to_interview?: number;
  extra_review?: { title: string; quest_id: string };
  greeting: string;
  opening_message?: string;
  review_plan?: {
    mode: "yesterday" | "rusty_pattern" | "fading_interleaved" | "fresh_ahead";
    time_phrase?: string | null;
    items: {
      quest_id: string;
      title: string;
      difficulty: string;
      memory_state?: MemoryState;
    }[];
  };
  due_reviews_count: number;
  current_quest: {
    quest_id?: string;
    title: string;
    pattern_id?: string;
    pattern_name?: string;
  } | null;
  current_pattern: string | null;
  mode: SessionMode;
  blind_mode: boolean;
  suggested_actions: {
    id: string;
    label: string;
    mode: SessionMode;
    quest_id?: string;
    pattern_id?: string;
    blind_mode?: boolean;
    prompt: string;
  }[];
}

export interface SolutionResponse {
  quest_id: string;
  title: string;
  pattern_id: string | null;
  pattern_name: string | null;
  difficulty: string;
  leetcode_url: string;
  approaches: string[];
  reason: string;
  content: string;
  etag: string;
  path_display: string;
  blind_masked: boolean;
  has_curated_tests?: boolean;
  problem_summary?: string | null;
  problem_examples?: string[];
  problem_constraints?: string[];
  starter_code?: string | null;
  has_saved_solution?: boolean;
}

export interface TestCaseResult {
  name: string;
  passed: boolean;
  input_preview: string;
  expected: string;
  actual: string;
  error?: string | null;
  hidden?: boolean;
}

export interface RunSolutionResponse {
  evidence?: "saved" | "ignored" | "none";
  trace?: VisualTracePayload | null;
  quest_id: string;
  mode: "curated_suite" | "script_only";
  passed: boolean;
  timed_out: boolean;
  duration_ms: number;
  passed_count: number;
  total_count: number;
  cases: TestCaseResult[];
  stdout: string;
  stderr: string;
  notice?: string | null;
}

export interface CompletionItem {
  label: string;
  type: string;
  detail?: string;
}

export interface PatternDrillItem {
  quest_id: string;
  title: string;
  prompt_snippet: string;
  constraints: string;
  choices: { pattern_id: string; pattern_name: string }[];
  correct_pattern_id: string;
  signal_explanation: string;
}

export interface SSEEvent {
  event: string;
  data: Record<string, unknown>;
}
