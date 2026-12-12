import { useEffect, useState } from "react";
import { Clock, Code2, EyeOff, History, Moon, Plus, Sparkles, Sun } from "lucide-react";
import type { SessionMode, SurfaceView } from "../api/types";

interface TopBarProps {
  view: SurfaceView;
  onChangeView: (view: SurfaceView) => void;
  dueCount: number;
  drawerOpen: boolean;
  onToggleDrawer: () => void;
  hasTrace: boolean;
  onOpenSessions: () => void;
  onNewSession: () => void;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  mode: SessionMode;
  blindMode: boolean;
  onToggleBlindMode: () => void;
  sessionStartedAt?: number | null;
}

const MODE_LABELS: Record<SessionMode, string> = {
  greeting: "Ready",
  learning: "Learning",
  practicing: "Practicing",
  reviewing: "Daily Review",
  simulating: "Mock Interview",
};

export function TopBar({
  view,
  onChangeView,
  dueCount,
  drawerOpen,
  onToggleDrawer,
  hasTrace,
  onOpenSessions,
  onNewSession,
  theme,
  onToggleTheme,
  mode,
  blindMode,
  onToggleBlindMode,
  sessionStartedAt,
}: TopBarProps) {
  const [elapsedSec, setElapsedSec] = useState(0);
  const showMockClock = mode === "simulating" && Boolean(sessionStartedAt);

  useEffect(() => {
    if (!showMockClock || !sessionStartedAt) {
      setElapsedSec(0);
      return;
    }
    const tick = () =>
      setElapsedSec(Math.max(0, Math.floor((Date.now() - sessionStartedAt) / 1000)));
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [showMockClock, sessionStartedAt]);

  const mins = Math.floor(elapsedSec / 60);
  const secs = elapsedSec % 60;
  const formattedClock = `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  const isOverBudget = mins >= 45;
  return (
    <header
      className="h-[52px] shrink-0 flex items-center justify-between px-4 sm:px-6 border-b"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderColor: "var(--border-hairline)",
      }}
    >
      {/* Left: Brand monogram + 2-surface segmented switcher */}
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2.5 select-none">
          <svg
            width="24"
            height="24"
            viewBox="0 0 24 24"
            fill="none"
            aria-hidden="true"
            className="shrink-0"
          >
            <rect
              x="1.5"
              y="1.5"
              width="21"
              height="21"
              rx="6"
              fill="var(--accent)"
            />
            <path
              d="M7.5 16.5L12 7.5L16.5 16.5"
              stroke="var(--accent-text)"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle cx="12" cy="14" r="1.4" fill="var(--accent-text)" />
          </svg>
          <span className="font-semibold text-[0.95rem] tracking-[-0.015em]">
            DSA Coach
          </span>
        </div>

        <nav
          aria-label="Primary surfaces"
          className="flex items-center p-0.5 rounded-lg border"
          style={{
            backgroundColor: "var(--bg-subtle)",
            borderColor: "var(--border-hairline)",
          }}
        >
          <button
            type="button"
            onClick={() => onChangeView("coach")}
            aria-current={view === "coach" ? "page" : undefined}
            className="px-3 py-1 text-[0.82rem] font-medium rounded-md transition-colors cursor-pointer"
            style={
              view === "coach"
                ? {
                    backgroundColor: "var(--bg-surface)",
                    color: "var(--text-primary)",
                    boxShadow: "var(--shadow-subtle)",
                  }
                : { color: "var(--text-secondary)" }
            }
          >
            Coach
          </button>
          <button
            type="button"
            onClick={() => onChangeView("progress")}
            aria-current={view === "progress" ? "page" : undefined}
            className="px-3 py-1 text-[0.82rem] font-medium rounded-md transition-colors flex items-center gap-1.5 cursor-pointer"
            style={
              view === "progress"
                ? {
                    backgroundColor: "var(--bg-surface)",
                    color: "var(--text-primary)",
                    boxShadow: "var(--shadow-subtle)",
                  }
                : { color: "var(--text-secondary)" }
            }
          >
            <span>Progress</span>
            {dueCount > 0 && (
              <span
                className="tabular-nums text-[0.7rem] font-semibold px-1.5 py-0.2 rounded-full"
                style={{
                  backgroundColor: "var(--status-warn-bg)",
                  color: "var(--status-warn)",
                }}
                aria-label={`${dueCount} reviews due`}
              >
                {dueCount}
              </span>
            )}
          </button>
        </nav>

        {view === "coach" && (
          <span
            className="hidden md:inline-flex items-center text-[0.75rem] font-medium px-2 py-0.5 rounded-md border"
            style={{
              backgroundColor: "var(--bg-subtle)",
              borderColor: "var(--border-hairline)",
              color: "var(--text-secondary)",
            }}
          >
            {MODE_LABELS[mode]}
          </span>
        )}

        {view === "coach" && showMockClock && (
          <span
            data-testid="mock-timer-pill"
            className="hidden sm:inline-flex items-center gap-1 text-[0.73rem] font-mono tabular-nums px-2 py-0.5 rounded-md border"
            style={
              isOverBudget
                ? {
                    backgroundColor: "var(--status-warn-bg)",
                    borderColor: "var(--status-warn)",
                    color: "var(--status-warn)",
                  }
                : {
                    backgroundColor: "var(--bg-subtle)",
                    borderColor: "var(--border-hairline)",
                    color: "var(--text-secondary)",
                  }
            }
          >
            <Clock className="w-3 h-3" aria-hidden="true" />
            {formattedClock} / 45m
          </span>
        )}
      </div>

      {/* Right: Quiet contextual controls */}
      <div className="flex items-center gap-1.5">
        {view === "coach" && (
          <>
            <button
              type="button"
              onClick={onNewSession}
              aria-label="Start new session"
              title="Start a fresh coaching session"
              className="inline-flex items-center gap-1 px-2.5 py-1.5 text-[0.78rem] font-medium rounded-md border transition-colors cursor-pointer"
              style={{
                backgroundColor: "transparent",
                borderColor: "var(--border-hairline)",
                color: "var(--text-secondary)",
              }}
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">New</span>
            </button>
            <button
              type="button"
              onClick={onToggleBlindMode}
              aria-pressed={blindMode}
              title="Blind Mode hides pattern labels so you practice recognizing them cold"
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[0.78rem] font-medium rounded-md border transition-colors cursor-pointer"
              style={
                blindMode
                  ? {
                      backgroundColor: "var(--accent-soft)",
                      borderColor: "var(--accent)",
                      color: "var(--accent)",
                    }
                  : {
                      backgroundColor: "transparent",
                      borderColor: "transparent",
                      color: "var(--text-secondary)",
                    }
              }
            >
              <EyeOff className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">
                {blindMode ? "Blind On" : "Blind"}
              </span>
            </button>

            <button
              type="button"
              onClick={onToggleDrawer}
              aria-expanded={drawerOpen}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[0.78rem] font-medium rounded-md border transition-colors cursor-pointer"
              style={
                drawerOpen
                  ? {
                      backgroundColor: "var(--accent-soft)",
                      borderColor: "var(--accent)",
                      color: "var(--accent)",
                    }
                  : {
                      backgroundColor: "transparent",
                      borderColor: "var(--border-hairline)",
                      color: "var(--text-primary)",
                    }
              }
            >
              {hasTrace && !drawerOpen ? (
                <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
              ) : (
                <Code2 className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              <span>{hasTrace ? "Workbench" : "Code"}</span>
            </button>
          </>
        )}

        <button
          type="button"
          onClick={onOpenSessions}
          aria-label="Open sessions history"
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[0.78rem] font-medium rounded-md transition-colors cursor-pointer hover:opacity-85"
          style={{ color: "var(--text-secondary)" }}
        >
          <History className="w-3.5 h-3.5" aria-hidden="true" />
          <span className="hidden sm:inline">Sessions</span>
        </button>

        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={theme === "light" ? "Switch to dark study theme" : "Switch to warm paper theme"}
          className="p-1.5 rounded-md transition-colors cursor-pointer hover:opacity-80"
          style={{ color: "var(--text-secondary)" }}
        >
          {theme === "light" ? (
            <Moon className="w-4 h-4" aria-hidden="true" />
          ) : (
            <Sun className="w-4 h-4" aria-hidden="true" />
          )}
        </button>
      </div>
    </header>
  );
}
