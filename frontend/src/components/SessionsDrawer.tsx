import { useEffect } from "react";
import { Plus, X } from "lucide-react";
import type { SessionSummary } from "../api/types";

interface SessionsDrawerProps {
  open: boolean;
  onClose: () => void;
  sessions: SessionSummary[];
  activeSessionId: string | null;
  onSelectSession: (sessionId: string) => void;
  onNewSession: () => void;
}

const dateFormatter = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

function formatTimestamp(iso: string): string {
  try {
    return dateFormatter.format(new Date(iso));
  } catch {
    return iso.slice(0, 10);
  }
}

export function SessionsDrawer({
  open,
  onClose,
  sessions,
  activeSessionId,
  onSelectSession,
  onNewSession,
}: SessionsDrawerProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Coaching sessions"
    >
      <div
        className="fixed inset-0 bg-black/25 backdrop-blur-[1px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        className="studio-drawer relative z-10 w-full max-w-sm h-full flex flex-col border-l"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border-hairline)",
          boxShadow: "var(--shadow-drawer)",
        }}
      >
        <div
          className="h-[52px] px-4 flex items-center justify-between border-b shrink-0"
          style={{ borderColor: "var(--border-hairline)" }}
        >
          <h2 className="text-[0.9rem] font-semibold">Sessions</h2>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                onNewSession();
                onClose();
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 text-[0.78rem] font-medium rounded-md cursor-pointer"
              style={{
                backgroundColor: "var(--action)",
                color: "var(--accent-text)",
              }}
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              New
            </button>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close sessions drawer"
              className="p-1.5 rounded-md cursor-pointer"
              style={{ color: "var(--text-secondary)" }}
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto scroll-contain p-3 space-y-1.5">
          {sessions.length === 0 ? (
            <p
              className="text-[0.84rem] px-2 py-6 text-center"
              style={{ color: "var(--text-muted)" }}
            >
              No saved sessions yet.
            </p>
          ) : (
            sessions.map((s) => {
              const isActive = s.id === activeSessionId;
              const rawFirst = s.display_title || s.first_message?.trim() || "";
              const isPromptBoilerplate =
                rawFirst.startsWith("Welcome back!") ||
                rawFirst.startsWith("15-minute Blind") ||
                rawFirst.startsWith("Start a realistic 45-minute");
              const title =
                !isPromptBoilerplate && rawFirst
                  ? rawFirst
                  : s.current_quest
                    ? s.current_quest.replace(/_/g, " ")
                    : s.current_pattern
                      ? `${s.current_pattern.replace(/_/g, " ")} session`
                      : rawFirst || "Coaching session";
              return (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => {
                    onSelectSession(s.id);
                    onClose();
                  }}
                  className="w-full text-left px-3 py-2.5 rounded-lg border transition-colors cursor-pointer"
                  style={
                    isActive
                      ? {
                          backgroundColor: "var(--accent-soft)",
                          borderColor: "var(--accent)",
                        }
                      : {
                          backgroundColor: "transparent",
                          borderColor: "var(--border-hairline)",
                        }
                  }
                >
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span
                      className="text-[0.7rem] font-medium uppercase tracking-wider"
                      style={{ color: "var(--text-muted)" }}
                    >
                      {s.session_type}
                    </span>
                    <span
                      className="text-[0.72rem] tabular-nums"
                      style={{ color: "var(--text-muted)" }}
                    >
                      {formatTimestamp(s.updated_at)}
                    </span>
                  </div>
                  <div
                    className="text-[0.84rem] font-medium line-clamp-2"
                    style={{ color: "var(--text-primary)" }}
                  >
                    {title}
                  </div>
                  <div
                    className="text-[0.74rem] mt-1 tabular-nums"
                    style={{ color: "var(--text-secondary)" }}
                  >
                    {s.message_count} messages
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>
    </div>
  );
}
