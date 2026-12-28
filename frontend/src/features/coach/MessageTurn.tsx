import { isRemote } from "../../api/client";
import { createContext, useContext, isValidElement, useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { ChevronRight, Wrench, SquareCode } from "lucide-react";
import { MessageVisualization, type QnaSubmissionMeta } from "./MessageVisualizations";

interface MessageTurnProps {
  onEditCode?: (code: string) => void;
  cardPrefix?: string;
  role: "user" | "assistant";
  content: string;
  thinking?: string | null;
  toolsUsed?: string[];
  isStreaming?: boolean;
  onQnaAnswer?: (answer: string, meta?: QnaSubmissionMeta) => void | boolean | Promise<boolean>;
  answeredQna?: Record<string, string>;
}

const MarkdownContext = createContext<
  Pick<
    MessageTurnProps,
    "cardPrefix" | "isStreaming" | "content" | "onQnaAnswer" | "answeredQna"
  > & { editButton: (code: string) => React.ReactNode }
>({ content: "", editButton: () => null });
const markdownComponents: Components = {
  code: function Code({ className, children, ...props }) {
    const { content, cardPrefix, isStreaming, onQnaAnswer, answeredQna } =
      useContext(MarkdownContext);
    const language = className?.replace("language-", "");
    if (language === "mermaid" || language === "dsviz" || language === "qna") {
      return (
        <div data-coach-visualization="true">
          <MessageVisualization
            cardKey={cardPrefix + "." + props.node?.position?.start.offset}
            language={language}
            source={String(children).replace(/\n$/, "")}
            isStreaming={
              isStreaming &&
              (language === "qna" ||
                !/\n\s*(?:\x60{3,}|~{3,})\s*$/.test(
                  content.slice(
                    props.node?.position?.start.offset,
                    props.node?.position?.end.offset
                  )
                ))
            }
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
  pre: function Pre({ children, node }) {
    const { editButton } = useContext(MarkdownContext);
    const block = node?.children[0];
    if (block?.type === "element" && block.tagName === "code") {
      const lang = String(block.properties.className || "")
        .replace("language-", "")
        .toLowerCase();
      if (["qna", "mermaid", "dsviz"].includes(lang)) return <div>{children}</div>;
      const snippet = block.children.map((n) => (n.type === "text" ? n.value : "")).join("");
      if (
        ["python", "python3", "py"].includes(lang) ||
        (!lang && /^(def |class |import |from |print\(|for |while |[a-z_]\w*\s*=)/m.test(snippet))
      ) {
        return (
          <section className="studio-python">
            <header>
              <span>Python</span>
              {editButton(snippet)}
            </header>
            <pre>{children}</pre>
          </section>
        );
      }
    }
    if (
      isValidElement<{ "data-coach-visualization"?: string }>(children) &&
      children.props["data-coach-visualization"]
    ) {
      return children;
    }
    return <pre>{children}</pre>;
  },
};

export function MessageTurn({
  onEditCode,
  role,
  content,
  thinking,
  toolsUsed,
  isStreaming = false,
  onQnaAnswer,
  cardPrefix,
  answeredQna,
}: MessageTurnProps) {
  const [showThought, setShowThought] = useState(false);

  const editButton = (code: string) =>
    onEditCode && !isRemote() && !isStreaming && code.trim() ? (
      <button type="button" className="studio-edit-code" onClick={() => onEditCode(code)}>
        <SquareCode size={15} aria-hidden />
        Open in editor
      </button>
    ) : null;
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
          {/^(def |class |import |from |print\()/m.test(content.trim()) &&
            !content.includes("```") && <div>{editButton(content)}</div>}
          {Array.from(content.matchAll(/```(?:python3?|py)?[ \t]*\n([\s\S]*?)```/gi), (m, i) => (
            <div key={i}>{editButton(m[1])}</div>
          ))}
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
              className={`w-3.5 h-3.5 transition-transform ${showThought ? "rotate-90" : ""}`}
              aria-hidden="true"
            />
            <span>{isStreaming && !content ? "Thinking…" : "Thought · reasoning"}</span>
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
          <MarkdownContext.Provider
            value={{ content, cardPrefix, isStreaming, onQnaAnswer, answeredQna, editButton }}
          >
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
              {content}
            </ReactMarkdown>
          </MarkdownContext.Provider>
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
