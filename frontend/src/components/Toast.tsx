interface ToastProps {
  message: string | null;
  tone?: "info" | "success" | "error";
}

export function Toast({ message, tone = "info" }: ToastProps) {
  if (!message) return null;

  const palette =
    tone === "success"
      ? {
          bg: "var(--status-ok-bg)",
          color: "var(--status-ok)",
          border: "var(--status-ok)",
        }
      : tone === "error"
      ? {
          bg: "var(--status-danger-bg)",
          color: "var(--status-danger)",
          border: "var(--status-danger)",
        }
      : {
          bg: "var(--bg-elevated)",
          color: "var(--text-primary)",
          border: "var(--border-strong)",
        };

  return (
    <div
      role="status"
      aria-live="polite"
      className="studio-feedback fixed bottom-5 right-5 z-50 px-3.5 py-2 rounded-lg border text-[0.82rem] font-medium"
      style={{
        backgroundColor: palette.bg,
        color: palette.color,
        borderColor: palette.border,
        boxShadow: "var(--shadow-popover)",
      }}
    >
      {message}
    </div>
  );
}
