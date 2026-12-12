import { isValidElement, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ChevronRight, Wrench } from "lucide-react";
import { MessageVisualization, type QnaSubmissionMeta } from "./MessageVisualizations";

interface MessageTurnProps {
  role: "user" | "assistant";
  content: string;
  thinking?: string | null;
  toolsUsed?: string[];
  isStreaming?: boolean;
  onQnaAnswer?: (answer: string, meta?: QnaSubmissionMeta) => void;
  answeredQna?: Record<string, string>;
}

export function MessageTurn({
  role,
  content,
  thinking,
  toolsUsed,
  isStreaming = false,
  onQnaAnswer,
  answeredQna,
}: MessageTurnProps) {
  const [showThought, setShowThought] = useState(false);

  if (role === "user") {
    return (
      <div className="flex justify-end">
        <div
          className="max-w-[85%] rounded-2xl px-4 py-2.5 text-[0.94rem] leading-relaxed whitespace-pre-wrap border"
          style={{
            backgroundColor: "var(--bg-subtle)",
            borderColor: "var(--border-hairline)",
            color: "var(--text-primary)",
          }}
        >
          {content}
        </div>
      </div>
    );
  }

  return (
    <article className="space-y-2">
      {/* Collapsible thinking whisper */}
      {thinking && thinking.trim().length > 0 && (
        <div>
          <button
            type="button"
            onClick={() => setShowThought((v) => !v)}
            aria-expanded={showThought}
            className="inline-flex items-center gap-1 text-[0.76rem] font-medium cursor-pointer transition-opacity hover:opacity-80"
            style={{ color: "var(--text-muted)" }}
          >
            <ChevronRight
              className={`w-3.5 h-3.5 transition-transform ${
                showThought ? "rotate-90" : ""
              }`}
              aria-hidden="true"
            />
            <span>
              {isStreaming && !content ? "Thinking…" : "Thought · reasoning"}
            </span>
          </button>
          {showThought && (
            <div
              className="mt-1.5 pl-3 border-l-2 text-[0.82rem] leading-relaxed whitespace-pre-wrap"
              style={{
                borderColor: "var(--border-strong)",
                color: "var(--text-secondary)",
              }}
            >
              {thinking}
            </div>
          )}
        </div>
      )}

      {/* Quiet tool activity indicator */}
      {toolsUsed && toolsUsed.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {toolsUsed.map((name, idx) => (
            <span
              key={`${name}-${idx}`}
              className="inline-flex items-center gap-1 text-[0.72rem] font-mono px-2 py-0.5 rounded border"
              style={{
                backgroundColor: "var(--bg-subtle)",
                borderColor: "var(--border-hairline)",
                color: "var(--text-muted)",
              }}
            >
              <Wrench className="w-3 h-3" aria-hidden="true" />
              {name}
            </span>
          ))}
        </div>
      )}

      {/* Main coach prose */}
      {content ? (
        <div className="coach-prose">
          <ReactMarkdown
            remarkPlugins={[remarkGfm]}
            components={{
              code({ className, children, ...props }) {
                const language = className?.replace("language-", "");
                if (language === "mermaid" || language === "dsviz" || language === "qna") {
                  return (
                    <div data-coach-visualization="true">
                      <MessageVisualization
                        language={language}
                        source={String(children).replace(/\n$/, "")}
                        isStreaming={isStreaming}
                        onQnaAnswer={onQnaAnswer}
                        answeredQna={answeredQna}
                      />
                    </div>
                  );
                }
                return (
                  <code className={className} {...props}>
                    {children}
                  </code>
                );
              },
              pre({ children }) {
                if (
                  isValidElement<{ "data-coach-visualization"?: string }>(children) &&
                  children.props["data-coach-visualization"]
                ) {
                  return children;
                }
                return <pre>{children}</pre>;
              },
            }}
          >
            {content}
          </ReactMarkdown>
        </div>
      ) : isStreaming ? (
        <div
          className="inline-flex items-center gap-2 text-[0.86rem]"
          style={{ color: "var(--text-muted)" }}
        >
          <span
            className="w-2 h-2 rounded-full thinking-dot"
            style={{ backgroundColor: "var(--accent)" }}
            aria-hidden="true"
          />
          <span>Thinking…</span>
        </div>
      ) : null}
    </article>
  );
}
