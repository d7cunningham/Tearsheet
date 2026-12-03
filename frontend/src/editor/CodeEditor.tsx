import { useEffect, useRef } from "react";

import { monaco } from "./monaco";
import { rem } from "../report/TimeChart";

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSave: () => void;
  onRun: () => void;
  /** A line to mark as wrong. */
  problem: { line: number; message: string } | null;
}

export function CodeEditor({ value, onChange, onSave, onRun, problem }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const editor = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  // The editor is created once, so its handlers look up the latest functions here.
  const handlers = useRef({ onChange, onSave, onRun });
  handlers.current = { onChange, onSave, onRun };
  const initial = useRef(value);

  useEffect(() => {
    if (!container.current) return;
    const created = monaco.editor.create(container.current, {
      value: initial.current,
      language: "python",
      theme: "tearsheet",
      ariaLabel: "Strategy code",
      automaticLayout: true,
      fontSize: Math.round(rem()),
      lineHeight: Math.round(rem() * 1.65),
      fontFamily: 'ui-monospace, "SF Mono", Menlo, monospace',
      minimap: { enabled: false },
      scrollBeyondLastLine: false,
      // Lets the page scroll once the code has reached its end.
      scrollbar: { alwaysConsumeMouseWheel: false },
      padding: { top: 14, bottom: 14 },
      renderLineHighlight: "line",
      rulers: [],
      wordBasedSuggestions: "currentDocument",
      fixedOverflowWidgets: true,
    });
    editor.current = created;
    created.onDidChangeModelContent(() => handlers.current.onChange(created.getValue()));
    created.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => handlers.current.onSave());
    created.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter, () => handlers.current.onRun());
    return () => {
      editor.current = null;
      created.getModel()?.dispose();
      created.dispose();
    };
  }, []);

  useEffect(() => {
    if (editor.current && editor.current.getValue() !== value) editor.current.setValue(value);
  }, [value]);

  useEffect(() => {
    const model = editor.current?.getModel();
    if (!model) return;
    const line = problem && Math.min(problem.line, model.getLineCount());
    monaco.editor.setModelMarkers(
      model,
      "run",
      problem && line
        ? [
            {
              severity: monaco.MarkerSeverity.Error,
              message: problem.message,
              startLineNumber: line,
              endLineNumber: line,
              startColumn: model.getLineFirstNonWhitespaceColumn(line) || 1,
              endColumn: model.getLineMaxColumn(line),
            },
          ]
        : [],
    );
    if (line) editor.current?.revealLineInCenterIfOutsideViewport(line);
  }, [problem]);

  return <div className="code-editor" ref={container} />;
}
