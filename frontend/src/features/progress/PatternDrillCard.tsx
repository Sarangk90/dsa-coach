import { useRef, useCallback, useEffect, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { api } from "../../api/client";
import type { CurriculumSource, PatternDrillItem } from "../../api/types";

interface PatternDrillCardProps {
  source?: CurriculumSource;
  onClose: () => void;
  onPracticeBlind: (questId: string, patternId: string, title: string) => void;
  onRecorded?: () => void;
  onNotify: (msg: string, tone?: "info" | "success" | "error") => void;
}

export function PatternDrillCard({
  source = "fast_track",
  onClose,
  onPracticeBlind,
  onRecorded,
  onNotify,
}: PatternDrillCardProps) {
  const [loading, setLoading] = useState(true);
  const [items, setItems] = useState<PatternDrillItem[]>([]);
  const [idx, setIdx] = useState(0);
  const [selectedChoice, setSelectedChoice] = useState<string | null>(null);
  const [score, setScore] = useState(0);

  const generation = useRef(0);
  const picked = useRef(false);
  const [misses, setMisses] = useState<string[]>([]);
  const [retry, setRetry] = useState<null | (() => void)>(null);
  const [saving, setSaving] = useState(false);
  const [track, setTrack] = useState(source);
  const loadDrill = useCallback(async () => {
    const gen = ++generation.current;
    picked.current = false;
    setMisses([]);
    setRetry(null);
    setLoading(true);
    setIdx(0);
    setSelectedChoice(null);
    setScore(0);
    try {
      const res = await api.getPatternDrill(5, track);
      if (gen !== generation.current) return;
      setItems(res.items);
    } catch (err) {
      if (gen !== generation.current) return;
      onNotify(err instanceof Error ? err.message : "Could not load pattern drill", "error");
      onClose();
    } finally {
      if (gen === generation.current) setLoading(false);
    }
  }, [track]);

  useEffect(() => {
    void loadDrill();
    return () => {
      generation.current++;
    };
  }, [loadDrill]);

  const active = items[idx];

  const handlePick = (patternId: string) => {
    if (!active || picked.current || selectedChoice !== null) return;
    picked.current = true;
    const isCorrect = patternId === active.correct_pattern_id;
    setSelectedChoice(patternId);
    if (isCorrect) setScore((s) => s + 1);
    if (!isCorrect) setMisses((m) => [...m, active.title]);
    const key = crypto.randomUUID();
    const gen = generation.current;
    const save = () => {
      setSaving(true);
      setRetry(null);
      void api
        .recordPatternDrill(
          { pattern_id: active.correct_pattern_id, correct: isCorrect, quest_id: active.quest_id },
          key
        )
        .then(() => onRecorded?.())
        .catch(() => {
          if (gen === generation.current) setRetry(() => save);
        })
        .finally(() => {
          if (gen === generation.current) setSaving(false);
        });
    };
    save();
  };

  return (
    <div
      data-testid="pattern-drill-card"
      className="rounded-xl border p-5 space-y-4"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderColor: "var(--accent)",
        boxShadow: "var(--shadow-subtle)",
      }}
    >
      <div className="flex items-center justify-between">
        <span
          className="text-[0.74rem] font-semibold uppercase tracking-wider"
          style={{ color: "var(--accent)" }}
        >
          Pattern Recognition Drill ·{" "}
          {items.length > 0 ? `${Math.min(idx + 1, items.length)}/${items.length}` : "Loading…"}
        </span>
        <button
          type="button"
          onClick={onClose}
          className="text-[0.76rem] cursor-pointer"
          style={{ color: "var(--text-muted)" }}
        >
          Close
        </button>
      </div>

      {track !== source && (
        <p>
          Finish this set or{" "}
          <button onClick={() => setTrack(source)}>restart on the new track</button>
        </p>
      )}
      {retry && <button onClick={retry}>Score wasn’t saved · Retry</button>}
      {loading ? (
        <p className="text-[0.86rem]" style={{ color: "var(--text-muted)" }}>
          Preparing unlabeled problem snippets…
        </p>
      ) : !items.length ? (
        <p>No questions available on this track.</p>
      ) : !active ? (
        <div className="space-y-2">
          <p className="text-[0.95rem] font-semibold">
            Drill complete — {score}/{items.length} recognized cold.
          </p>
          <p className="text-[0.8rem]" style={{ color: "var(--text-secondary)" }}>
            {misses.length ? "Revisit " + misses.join(", ") : "All patterns recognized."}
          </p>
          <button
            type="button"
            onClick={() => void loadDrill()}
            className="px-3 py-1.5 rounded-md text-[0.8rem] font-medium cursor-pointer"
            style={{
              backgroundColor: "var(--action)",
              color: "var(--accent-text)",
            }}
          >
            Run Another Set
          </button>
        </div>
      ) : (
        <div key={idx} className="studio-step space-y-3">
          <div>
            <h3 className="text-[0.96rem] font-semibold">{active.title}</h3>
            <p
              className="text-[0.86rem] mt-1 leading-relaxed"
              style={{ color: "var(--text-secondary)" }}
            >
              {active.prompt_snippet}
            </p>
            {active.constraints && (
              <p className="text-[0.76rem] font-mono mt-1.5" style={{ color: "var(--text-muted)" }}>
                Constraints: {active.constraints}
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {active.choices.map((ch) => {
              const isPicked = selectedChoice === ch.pattern_id;
              const isCorrect = ch.pattern_id === active.correct_pattern_id;
              const showResult = selectedChoice !== null;
              let borderColor = "var(--border-hairline)";
              let bg = "var(--bg-subtle)";
              if (showResult && isCorrect) {
                borderColor = "var(--status-ok)";
                bg = "var(--status-ok-bg)";
              } else if (showResult && isPicked && !isCorrect) {
                borderColor = "var(--status-danger)";
                bg = "var(--status-danger-bg)";
              }
              return (
                <button
                  key={ch.pattern_id}
                  type="button"
                  disabled={showResult}
                  onClick={() => handlePick(ch.pattern_id)}
                  className="px-3 py-2 rounded-lg border text-left text-[0.83rem] font-medium flex items-center justify-between cursor-pointer disabled:cursor-default"
                  style={{ backgroundColor: bg, borderColor }}
                >
                  <span>{ch.pattern_name}</span>
                  {showResult && isCorrect && (
                    <CheckCircle2
                      className="w-4 h-4"
                      style={{ color: "var(--status-ok)" }}
                      aria-hidden="true"
                    />
                  )}
                  {showResult && isPicked && !isCorrect && (
                    <XCircle
                      className="w-4 h-4"
                      style={{ color: "var(--status-danger)" }}
                      aria-hidden="true"
                    />
                  )}
                </button>
              );
            })}
          </div>

          {selectedChoice && (
            <div
              className="studio-feedback p-3 rounded-lg border text-[0.82rem] flex flex-wrap items-center justify-between gap-2"
              style={{
                backgroundColor: "var(--bg-subtle)",
                borderColor: "var(--border-hairline)",
              }}
            >
              <p style={{ color: "var(--text-secondary)" }}>{active.signal_explanation}</p>
              <div className="flex items-center gap-2 shrink-0">
                {selectedChoice !== active.correct_pattern_id && (
                  <button
                    type="button"
                    onClick={() => {
                      onClose();
                      onPracticeBlind(active.quest_id, active.correct_pattern_id, active.title);
                    }}
                    className="px-2.5 py-1 rounded-md border text-[0.76rem] font-medium cursor-pointer"
                    style={{
                      borderColor: "var(--border-strong)",
                      color: "var(--text-primary)",
                      backgroundColor: "var(--bg-surface)",
                    }}
                  >
                    Practice Blind →
                  </button>
                )}
                <button
                  type="button"
                  disabled={saving || !!retry}
                  onClick={() => {
                    picked.current = false;
                    setSelectedChoice(null);
                    setIdx((i) => i + 1);
                  }}
                  className="px-3 py-1 rounded-md text-[0.78rem] font-medium cursor-pointer"
                  style={{
                    backgroundColor: "var(--action)",
                    color: "var(--accent-text)",
                  }}
                >
                  Next →
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
