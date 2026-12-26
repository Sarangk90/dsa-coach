import { useEffect, useRef, useState } from "react";
import { BookOpen, ChevronUp, ChevronDown, EyeOff, ListChecks, ArrowRight } from "lucide-react";
import type { Attempt, FinishOutcome, SessionDetail } from "../../api/types";

const outcomes: Record<string, string> = {
  independent: "Recalled independently",
  assisted: "Solved with help",
  miss: "Needs another review",
  skipped: "Skipped",
  self_reported: "We'll check it in 2 days",
};
export function outcome(a: Attempt, done: boolean, studyDay?: string) {
  const due = a.next_review_date;
  let label =
    outcomes[a.status] ??
    (done
      ? "Left for later"
      : a.activity === "relearning"
        ? "Practicing with help · Ungraded"
        : "In progress");
  if (due) {
    const today = new Date();
    const study = new Date(studyDay + "T12:00:00");
    const tomorrow = new Date(study);
    tomorrow.setDate(tomorrow.getDate() + 1);
    const date = new Date(due + "T12:00:00");
    if (a.status === "self_reported") {
      const days = Math.round((+date - +study) / 86_400_000);
      if (days === 2) return label;
      label = "Not checked yet";
    }
    label +=
      " · " +
      (study.toDateString() === today.toDateString() &&
      date.toDateString() === tomorrow.toDateString()
        ? "Revisit tomorrow"
        : "Next review " +
          (Number.isNaN(+date)
            ? due
            : date.toLocaleDateString(undefined, {
                day: "numeric",
                month: "short",
                year: "numeric",
              })));
  }
  return label;
}

export function ReviewCheckpoint({
  session,
  item,
  request,
  action,
  send,
  finish,
  busy,
  working,
}: {
  session: SessionDetail;
  item: Attempt;
  request: number;
  action: (a: string) => void;
  send: (text: string) => void;
  finish: (outcome: FinishOutcome) => void;
  busy: boolean;
  working: boolean;
}) {
  const queue = session.metadata.review_queue!;
  const remaining = queue.filter((x) => x.status === "pending");
  const skipped = queue.filter((x) => x.status === "skipped").length;
  const reviewed = queue.length - remaining.length - skipped;
  const paused = session.metadata.warmup_state === "paused",
    done = session.metadata.warmup_state === "done";
  const teaching = item.activity === "relearning",
    pending = item.status === "pending";
  const key = "reviews." + session.id;
  const [hidden, setHidden] = useState(() => {
    try {
      return sessionStorage.getItem(key) === "hidden";
    } catch {
      return false;
    }
  });
  const dialog = useRef<HTMLDialogElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [expanded, setExpanded] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const lastRequest = useRef(request);
  const reveal = (hide: boolean) => {
    setHidden(hide);
    try {
      sessionStorage.setItem(key, hide ? "hidden" : "compact");
    } catch {}
  };
  useEffect(() => {
    if (request !== lastRequest.current) {
      lastRequest.current = request;
      opener.current = document.getElementById("review-trigger");
      reveal(false);
      setExpanded(true);
    }
  }, [request]);
  useEffect(() => {
    const el = dialog.current;
    if (!el || !expanded) return;
    const position = () => {
      const box = trigger.current?.getBoundingClientRect();
      if (!box) return;
      el.style.setProperty(
        "--anchor-left",
        Math.max(12, Math.min(box.left, window.innerWidth - el.offsetWidth - 12)) + "px"
      );
      el.style.setProperty(
        "--anchor-bottom",
        Math.max(12, window.innerHeight - box.top + 6) + "px"
      );
    };
    el.showModal();
    position();
    window.addEventListener("resize", position);
    return () => {
      window.removeEventListener("resize", position);
      el.close();
    };
  }, [expanded]);
  const close = () => {
    dialog.current?.close();
    setExpanded(false);
    (opener.current ?? trigger.current)?.focus({ preventScroll: true });
  };
  const hide = () => {
    close();
    reveal(true);
    document.getElementById("review-trigger")?.focus();
  };

  const advance = () => action(pending ? "skip" : "next");
  const learn = () => send("Teach me this again.");
  const [checking, setChecking] = useState("");
  if (hidden) return null;
  const check = () => {
    setChecking(item.key);
    send(
      "Give me a fresh example to explain in my own words. Let me try before showing the answer."
    );
  };
  const count = [
    reviewed + " reviewed",
    skipped ? skipped + " skipped" : "",
    remaining.length + " left",
  ]
    .filter(Boolean)
    .join(" · ");
  const status = paused
    ? "Reviews paused"
    : teaching
      ? item.explained
        ? "Explained in practice"
        : "Relearning"
      : done
        ? remaining.length
          ? "Finished · " + remaining.length + " left for later"
          : "Review complete"
        : (outcomes[item.status] ?? "Review");
  return (
    <div className="review-strip">
      <button
        ref={trigger}
        className="review-toggle"
        onClick={() => {
          opener.current = trigger.current;
          setExpanded(true);
        }}
        aria-haspopup="dialog"
        aria-expanded={expanded}
        aria-label={"Review details · " + status + " · " + count}
      >
        <ListChecks size={16} />
        <span className="truncate" aria-live="polite">
          {status}
          {!done && " · " + remaining.length + " left"}
        </span>
        <ChevronUp size={14} />
      </button>
      {!busy &&
        !working &&
        (paused ? (
          <button className="review-link" onClick={() => action("resume")}>
            Resume
          </button>
        ) : teaching ? (
          !item.explained && checking !== item.key ? (
            <button className="review-link" onClick={check}>
              Try explaining
            </button>
          ) : (
            !pending &&
            !done && (
              <button className="review-link" onClick={advance}>
                Continue reviews
              </button>
            )
          )
        ) : item.status === "miss" || (pending && !done) ? (
          <button className="review-link" onClick={learn}>
            <BookOpen size={14} />
            Teach me
          </button>
        ) : (
          !done && (
            <button className="review-link" onClick={advance}>
              Next review <ArrowRight size={14} />
            </button>
          )
        ))}
      <button className="review-hide" onClick={hide} title="Hide reviews" aria-label="Hide reviews">
        <EyeOff size={15} />
      </button>
      <dialog
        ref={dialog}
        className="review-details studio-panel checkpoint"
        aria-label="Review details"
        onCancel={(e) => {
          e.preventDefault();
          close();
        }}
        onClick={(e) => {
          if (e.target !== e.currentTarget || !e.detail) return;
          const r = e.currentTarget.getBoundingClientRect();
          if (
            e.clientX < r.left ||
            e.clientX > r.right ||
            e.clientY < r.top ||
            e.clientY > r.bottom
          )
            close();
        }}
      >
        <div className="flex justify-between items-center">
          <span className="studio-kicker">
            {paused ? "Paused" : done ? "Finished" : "Reviews"} · {count}
          </span>
          <button aria-label="Minimize reviews" onClick={close}>
            <ChevronDown size={18} />
          </button>
        </div>
        <h3>{item.title}</h3>
        <p>{outcome(item, done, session.metadata.study_date)}</p>
        {item.explained && <p>Explained in practice</p>}
        {item.tested && <p>Passed the test suite during practice</p>}
        {queue.length > 1 && (
          <details>
            <summary className="cursor-pointer mt-3">Review list</summary>
            {queue.map((x) => (
              <p key={x.key}>
                <strong>{x.title}</strong> · {outcome(x, done, session.metadata.study_date)}
              </p>
            ))}
          </details>
        )}
        <fieldset
          disabled={busy}
          className="studio-choices mt-4"
          onClick={(e) => {
            if ((e.target as HTMLElement).closest("button")) close();
          }}
        >
          {paused ? (
            <button className="studio-primary" onClick={() => action("resume")}>
              Resume reviews
            </button>
          ) : (
            <>
              {teaching ? (
                <button className={pending || done ? "studio-primary" : ""} onClick={check}>
                  Try explaining it
                </button>
              ) : (
                <button
                  className={pending || item.status === "miss" ? "studio-primary" : ""}
                  onClick={learn}
                >
                  Teach me again
                </button>
              )}
              {pending && !done && (
                <>
                  <button onClick={() => finish("progressed")}>Finish question</button>
                  <button onClick={() => finish("missed")}>Miss</button>
                </>
              )}
              {!done && (
                <button
                  className={
                    pending || (item.status === "miss" && !teaching) ? "" : "studio-primary"
                  }
                  onClick={advance}
                >
                  {pending
                    ? teaching
                      ? "Leave for later"
                      : "Skip question"
                    : "Next · " + remaining[0]?.title}
                </button>
              )}
              {!done && <button onClick={() => action("pause")}>Pause reviews</button>}
            </>
          )}
          {!done && <button onClick={() => action("finish")}>Finish for today</button>}
        </fieldset>
        <button onClick={hide}>Hide reviews</button>
      </dialog>
    </div>
  );
}
