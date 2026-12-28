import { useEffect, useRef, useState } from "react";
import {
  Clock,
  Code2,
  Ellipsis,
  Layers2,
  EyeOff,
  History,
  Moon,
  Plus,
  Sparkles,
  Sun,
} from "lucide-react";
import type { SessionMode, SurfaceView } from "../api/types";

interface TopBarProps {
  review?: { left: number; done: boolean; open: () => void };
  view: SurfaceView;
  onChangeView: (view: SurfaceView) => void;
  dueCount: number;
  /** False until the session has loaded: it decides if the Workbench is open. */
  sessionReady: boolean;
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
  review,
  view,
  onChangeView,
  dueCount,
  sessionReady,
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
  const [expanded, setExpanded] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const controls = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!expanded) return;
    const outside = (event: Event) => {
      if (!controls.current?.contains(event.target as Node)) setExpanded(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setExpanded(false);
        toggle.current?.focus();
      }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [expanded]);

  const act = (handler: () => void) => () => {
    if (expanded) {
      setExpanded(false);
      toggle.current?.focus();
    }
    handler();
  };

  return (
    <header className="studio-header">
      <div className="studio-brand">
        <span className="studio-mark">
          <Layers2 size={19} aria-hidden />
        </span>
        <span className="hidden sm:inline">DSA Coach</span>
      </div>
      <nav aria-label="Primary surfaces">
        <button
          aria-current={view === "coach" ? "page" : undefined}
          onClick={() => onChangeView("coach")}
        >
          Coach
        </button>
        <button
          aria-current={view === "progress" ? "page" : undefined}
          onClick={() => onChangeView("progress")}
        >
          Progress
          {dueCount > 0 && (
            <span className="studio-count" aria-label={dueCount + " reviews due"}>
              {dueCount}
            </span>
          )}
        </button>
      </nav>
      {view === "coach" && review && (
        <button
          id="review-trigger"
          aria-haspopup="dialog"
          aria-label={"Open reviews · " + (review.done ? "complete" : review.left + " left")}
          onClick={review.open}
          style={{ color: "var(--accent)", background: "var(--accent-soft)" }}
        >
          <span className="hidden sm:inline">Reviews · </span>
          {review.done ? "Done" : review.left + " left"}
        </button>
      )}
      {view === "coach" && !review && mode !== "greeting" && (
        <span className="hidden lg:inline text-xs">{MODE_LABELS[mode]}</span>
      )}
      {view === "coach" && showMockClock && (
        <span
          data-testid="mock-timer-pill"
          className="studio-clock"
          style={isOverBudget ? { color: "var(--status-warn)" } : undefined}
        >
          <Clock size={14} aria-hidden /> {isOverBudget ? "Overtime " : ""}
          {formattedClock}
          <span className="hidden sm:inline"> / 45m</span>
        </span>
      )}
      <div className="studio-tools" ref={controls}>
        <button
          className="studio-more"
          ref={toggle}
          aria-label="More actions"
          aria-expanded={expanded}
          aria-controls="studio-actions"
          onClick={() => setExpanded(!expanded)}
        >
          <Ellipsis size={20} aria-hidden />
        </button>
        <div id="studio-actions" data-open={expanded}>
          {view === "coach" && (
            <>
              <button onClick={act(onNewSession)} aria-label="Start new session">
                <Plus size={16} aria-hidden />
                New
              </button>
              <button
                disabled={mode === "simulating" || (!!review && (!blindMode || review.done))}
                onClick={act(onToggleBlindMode)}
                aria-pressed={blindMode}
                title="Hide the pattern while you practice"
              >
                <EyeOff size={16} aria-hidden />
                {blindMode ? "Blind On" : "Blind"}
              </button>
              <button
                disabled={!sessionReady}
                onClick={act(onToggleDrawer)}
                aria-expanded={drawerOpen}
              >
                {hasTrace && !drawerOpen ? (
                  <Sparkles size={16} aria-hidden />
                ) : (
                  <Code2 size={16} aria-hidden />
                )}
                Workbench
              </button>
            </>
          )}
          <button onClick={act(onOpenSessions)} aria-label="Open sessions history">
            <History size={16} aria-hidden />
            Sessions
          </button>
          <button
            onClick={act(onToggleTheme)}
            aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
          >
            {theme === "light" ? <Moon size={16} aria-hidden /> : <Sun size={16} aria-hidden />}
            <span className="studio-theme-label">{theme === "light" ? "Dark" : "Light"} theme</span>
          </button>
        </div>
      </div>
    </header>
  );
}
