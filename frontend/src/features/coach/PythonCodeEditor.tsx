import { useEffect, useRef } from "react";
import { Annotation, Compartment, EditorState } from "@codemirror/state";
import {
  EditorView,
  keymap,
  lineNumbers,
  highlightActiveLine,
  highlightActiveLineGutter,
} from "@codemirror/view";
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { python } from "@codemirror/lang-python";
import {
  autocompletion,
  type CompletionContext,
  type CompletionResult,
} from "@codemirror/autocomplete";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { tags as t } from "@lezer/highlight";
import { api } from "../../api/client";

interface PythonCodeEditorProps {
  value: string;
  onChange: (next: string) => void;
  theme: "light" | "dark";
  enableRemoteCompletions?: boolean;
  readOnly?: boolean;
}

const externalSyncAnnotation = Annotation.define<boolean>();

const lightHighlight = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.definitionKeyword], color: "#5146b9", fontWeight: "500" },
  { tag: [t.string, t.special(t.string)], color: "#1f6b48" },
  { tag: [t.number, t.bool, t.null], color: "#9a5b13" },
  { tag: [t.comment], color: "#63647a", fontStyle: "italic" },
  { tag: [t.function(t.variableName), t.className], color: "#5b3b8c" },
]);

const darkHighlight = HighlightStyle.define([
  { tag: [t.keyword, t.controlKeyword, t.definitionKeyword], color: "#bcb6ff", fontWeight: "500" },
  { tag: [t.string, t.special(t.string)], color: "#6fd19f" },
  { tag: [t.number, t.bool, t.null], color: "#e8b468" },
  { tag: [t.comment], color: "#b8b8ce", fontStyle: "italic" },
  { tag: [t.function(t.variableName), t.className], color: "#c9a6f5" },
]);

export function PythonCodeEditor({
  value,
  onChange,
  theme,
  enableRemoteCompletions = true,
  readOnly = false,
}: PythonCodeEditorProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const viewRef = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  const themeCompartment = useRef(new Compartment());
  const lastPropValue = useRef(value);

  onChangeRef.current = onChange;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const remoteSource = async (
      context: CompletionContext
    ): Promise<CompletionResult | null> => {
      if (!enableRemoteCompletions) return null;
      const word = context.matchBefore(/[\w.]*$/);
      if (!word || (word.from === word.to && !context.explicit)) return null;
      if (word.text.length < 2 && !word.text.includes(".") && !context.explicit) {
        return null;
      }

      const doc = context.state.doc;
      const lineObj = doc.lineAt(context.pos);
      const lineNumber = lineObj.number;
      const column = context.pos - lineObj.from;

      try {
        const res = await api.completeCode(doc.toString(), lineNumber, column);
        if (!res.items.length) return null;
        const dotIdx = word.text.lastIndexOf(".");
        const from = dotIdx >= 0 ? word.from + dotIdx + 1 : word.from;
        return {
          from,
          options: res.items.map((item) => ({
            label: item.label,
            type: item.type,
            detail: item.detail,
          })),
        };
      } catch {
        return null;
      }
    };

    const state = EditorState.create({
      doc: value,
      extensions: [
        EditorState.readOnly.of(readOnly),
        EditorView.editable.of(!readOnly),
        lineNumbers(),
        highlightActiveLine(),
        highlightActiveLineGutter(),
        history(),
        python(),
        autocompletion({
          override: [remoteSource],
          activateOnTyping: true,
        }),
        keymap.of([...defaultKeymap, ...historyKeymap, indentWithTab]),
        themeCompartment.current.of(
          syntaxHighlighting(theme === "dark" ? darkHighlight : lightHighlight)
        ),
        EditorView.updateListener.of((update) => {
          if (
            update.docChanged &&
            !update.transactions.some((tr) =>
              tr.annotation(externalSyncAnnotation)
            )
          ) {
            const next = update.state.doc.toString();
            lastPropValue.current = next;
            onChangeRef.current(next);
          }
        }),
        EditorView.contentAttributes.of({
          "aria-label": "Python solution editor",
        }),
      ],
    });

    const view = new EditorView({ state, parent: el });
    viewRef.current = view;

    return () => {
      view.destroy();
      viewRef.current = null;
    };
  }, [enableRemoteCompletions, readOnly]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view) return;
    view.dispatch({
      effects: themeCompartment.current.reconfigure(
        syntaxHighlighting(theme === "dark" ? darkHighlight : lightHighlight)
      ),
    });
  }, [theme]);

  useEffect(() => {
    const view = viewRef.current;
    if (!view || value === lastPropValue.current) return;
    lastPropValue.current = value;
    view.dispatch({
      changes: { from: 0, to: view.state.doc.length, insert: value },
      annotations: externalSyncAnnotation.of(true),
    });
  }, [value]);

  return (
    <div
      ref={containerRef}
      className="h-full w-full overflow-hidden"
      data-testid="python-code-editor"
    />
  );
}
