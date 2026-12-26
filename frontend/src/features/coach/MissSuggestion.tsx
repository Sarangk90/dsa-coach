interface MissSuggestionProps {
  /** Where the learner is stuck, such as "the edge cases". */
  label: string;
  onKeepTrying: () => void;
  onMiss: () => void;
}

/** The coach only suggests a miss. The learner decides. */
export function MissSuggestion({ label, onKeepTrying, onMiss }: MissSuggestionProps) {
  return (
    <div className="result-note" role="status" data-testid="miss-suggestion">
      <p>
        <strong>Revisit this tomorrow?</strong> You were stuck on {label}.
      </p>
      <div>
        <button type="button" onClick={onKeepTrying}>
          Keep trying
        </button>
        <button type="button" className="result-choice" onClick={onMiss}>
          Yes, tomorrow
        </button>
      </div>
    </div>
  );
}
