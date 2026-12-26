import { Check, X } from "lucide-react";
import type { SessionResult } from "../../api/types";

interface ResultCardProps {
  result: SessionResult;
  /** The one useful next action, or null when there is none. */
  onward: { label: string; run: () => void } | null;
  onDone: () => void;
  onDismiss: () => void;
}

/** What the learner achieved, and what comes next. Every word comes from the server. */
export function ResultCard({ result, onward, onDone, onDismiss }: ResultCardProps) {
  const { card } = result;
  if (!card)
    return (
      <div className="studio-feedback result-note" role="status" data-testid="rep-closure-banner">
        <p>
          <strong>{result.message}</strong>
          {result.detail && <> · {result.detail}</>}
        </p>
        <button type="button" onClick={onDismiss}>
          Dismiss
        </button>
      </div>
    );
  return (
    <section
      className="studio-panel checkpoint result-card"
      role="status"
      aria-label="Result"
      data-testid="result-card"
    >
      <button type="button" className="result-close" aria-label="Close result" onClick={onDismiss}>
        <X size={16} aria-hidden />
      </button>
      <h3>{card.headline}</h3>
      {card.note && <p>{card.note}</p>}
      {card.done.length > 0 && (
        <ul>
          {card.done.map((line) => (
            <li key={line}>
              <Check size={16} aria-hidden /> {line}
            </li>
          ))}
        </ul>
      )}
      {card.next_step && <p>{card.next_step}</p>}
      <div className="studio-choices">
        {onward && (
          <button type="button" className="studio-primary" onClick={onward.run}>
            {onward.label}
          </button>
        )}
        <button type="button" onClick={onDone}>
          Done for today
        </button>
      </div>
    </section>
  );
}
