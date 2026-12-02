/** Monaco with Python and the features a short file needs, instead of every language. */

import * as monaco from "monaco-editor/editor/editor.api";
import EditorWorker from "monaco-editor/editor/editor.worker?worker";
// The package's own "suggest" feature leaves out the pop-up list.
import "monaco-editor/editor/contrib/suggest/browser/suggestController";
import "monaco-editor/features/bracketMatching/register";
import "monaco-editor/features/caretOperations/register";
import "monaco-editor/features/clipboard/register";
import "monaco-editor/features/comment/register";
import "monaco-editor/features/contextmenu/register";
import "monaco-editor/features/cursorUndo/register";
import "monaco-editor/features/find/register";
import "monaco-editor/features/folding/register";
import "monaco-editor/features/hover/register";
import "monaco-editor/features/indentation/register";
import "monaco-editor/features/linesOperations/register";
import "monaco-editor/features/multicursor/register";
import "monaco-editor/features/wordHighlighter/register";
import "monaco-editor/features/wordOperations/register";
import "monaco-editor/languages/definitions/python/register";

import { REFERENCE } from "./reference";

self.MonacoEnvironment = { getWorker: () => new EditorWorker() };

monaco.editor.defineTheme("tearsheet", {
  base: "vs-dark",
  inherit: true,
  rules: [
    { token: "comment", foreground: "7d8681" },
    { token: "keyword", foreground: "1fd286" },
    { token: "string", foreground: "e5c07b" },
    { token: "number", foreground: "7cc7ff" },
  ],
  colors: {
    "editor.background": "#101312",
    "editor.foreground": "#f2f5f3",
    "editorLineNumber.foreground": "#5a635e",
    "editorLineNumber.activeForeground": "#98a19c",
    "editor.lineHighlightBackground": "#171b19",
    "editor.lineHighlightBorder": "#00000000",
    "editor.selectionBackground": "#1fd28640",
    "editorCursor.foreground": "#1fd286",
    "editorWidget.background": "#171b19",
    "focusBorder": "#00000000",
  },
});

monaco.languages.registerCompletionItemProvider("python", {
  triggerCharacters: ["."],
  provideCompletionItems(model, position) {
    const word = model.getWordUntilPosition(position);
    const before = model.getLineContent(position.lineNumber).slice(0, word.startColumn - 1);
    const owner = /(\w+)\.$/.exec(before)?.[1];
    const group = REFERENCE.find((g) => owner && g.on.includes(owner));
    return {
      suggestions: (group?.entries ?? []).map((entry) => ({
        label: entry.code.split("(")[0] ?? entry.code,
        kind: entry.code.includes("(")
          ? monaco.languages.CompletionItemKind.Method
          : monaco.languages.CompletionItemKind.Property,
        detail: entry.code,
        documentation: entry.meaning,
        insertText: entry.code,
        range: {
          startLineNumber: position.lineNumber,
          endLineNumber: position.lineNumber,
          startColumn: word.startColumn,
          endColumn: word.endColumn,
        },
      })),
    };
  },
});

export { monaco };
