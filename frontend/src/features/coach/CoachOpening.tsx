import { ArrowRight, BookOpen, Timer, Zap, Workflow } from "lucide-react";
import type { BriefingResponse, DashboardSummary } from "../../api/types";
import { MessageTurn } from "./MessageTurn";

interface OpeningProps {
  onLab?: () => void;
  onSkip: () => void;
  onMore: () => void;
  onResume: (id: string) => void;
  briefing: BriefingResponse | null;
  dashboard?: DashboardSummary;
  onStartReview: (single: boolean) => void;
  onStartDrill: () => void;
  onStartMock: () => void;
  onStartPractice: (next: { quest_id: string; pattern_id: string; title: string }) => void;
  onSend: (text: string) => void;
}

export function CoachOpening({
  onLab,
  onSkip,
  onMore,
  onResume,
  briefing,
  dashboard,
  onStartReview,
  onStartDrill,
  onStartMock,
  onStartPractice,
  onSend,
}: OpeningProps) {
  if (!briefing) {
    return (
      <div className="studio-loading" role="status">
        Preparing your session…
      </div>
    );
  }

  const plan = briefing.review_plan;
  const items = plan?.items ?? [];
  const name = dashboard?.profile.name.trim();
  const firstName = name && name !== "DSA Learner" ? name.split(/\s+/)[0] : "";
  const returning = Boolean(items.length || dashboard?.stats.completed);
  const opening = briefing.opening_message || briefing.greeting;
  // The current briefing carries the unfinished problem only in its prose.
  const unfinished = opening.includes("partway through");
  const next = !items.length && dashboard?.next_up?.kind === "practice" ? dashboard.next_up : null;
  const lead =
    plan?.mode === "rusty_pattern"
      ? "Let’s revisit a familiar pattern. Start from memory, without code."
      : plan?.mode === "yesterday"
        ? "Let’s see what you remember from your recent practice."
        : "Try recalling the approach before you open the editor.";

  return (
    <section className="studio-intro" data-testid="proactive-opening">
      <div>
        <h1 className="studio-title">
          {returning || unfinished ? "Welcome back" : "Welcome"}
          {firstName && (
            <>
              , <em>{firstName}</em>
            </>
          )}
          .
        </h1>
        {unfinished ? (
          <MessageTurn role="assistant" content={opening} />
        ) : (
          <p>
            {items.length
              ? lead
              : returning
                ? "What would you like to work on next?"
                : "Let’s start with one problem. I’ll help you reason through it step by step."}
          </p>
        )}
      </div>

      {briefing.resume_target ? (
        <div className="studio-choices">
          <button className="studio-primary" onClick={() => onResume(briefing.resume_target!.id)}>
            Resume · {briefing.resume_target.title}
          </button>
        </div>
      ) : items.length > 0 ? (
        <div className="studio-panel">
          <div className="studio-plan-heading">
            <h2>Today’s warm-up</h2>
            <span>
              {items.length} {items.length === 1 ? "question" : "questions"}
            </span>
          </div>
          <ol>
            {items.map((item, index) => (
              <li key={item.quest_id}>
                <span aria-hidden>{String(index + 1).padStart(2, "0")}</span>
                {item.title}
              </li>
            ))}
          </ol>
          <div className="studio-choices">
            <button className="studio-primary" onClick={() => onStartReview(false)}>
              Start warm-up <ArrowRight size={16} aria-hidden />
            </button>
            <button onClick={onSkip}>Skip today</button>
            {items.length > 1 && (
              <button onClick={() => onStartReview(true)}>Just one question</button>
            )}
          </div>
        </div>
      ) : (
        !unfinished && (
          <div className="studio-panel">
            {briefing.warmup_closed && <p>Done for today</p>}
            {briefing.extra_review && (
              <button onClick={onMore}>More reviews ({briefing.due_reviews_count} due)</button>
            )}
            {Number(briefing.days_to_interview) > 0 && Number(briefing.days_to_interview) < 7 && (
              <button className="studio-primary" onClick={onStartMock}>
                Try a timed mock
              </button>
            )}
            <div className="studio-kicker">{next ? "Suggested practice" : "Quick practice"}</div>
            <h2>{next ? next.title : "Can you spot the pattern?"}</h2>
            <div className="studio-choices">
              <button
                className="studio-primary"
                onClick={next ? () => onStartPractice(next) : onStartDrill}
              >
                {next ? "Start practice" : "3-min Pattern Drill"}{" "}
                <ArrowRight size={16} aria-hidden />
              </button>
            </div>
          </div>
        )
      )}

      <div className="studio-shortcuts" data-testid="starter-pills">
        {onLab && (
          <button onClick={onLab}>
            <Workflow size={16} aria-hidden />
            Visual lab
          </button>
        )}
        <button onClick={() => onSend("Help me choose a pattern to learn from first principles.")}>
          <BookOpen aria-hidden size={16} /> Learn a pattern
        </button>
        {(items.length > 0 || next || unfinished) && (
          <button onClick={onStartDrill}>
            <Zap aria-hidden size={16} /> 3-min Pattern Drill
          </button>
        )}
        <button onClick={onStartMock}>
          <Timer aria-hidden size={16} /> Mock interview
        </button>
      </div>
    </section>
  );
}
