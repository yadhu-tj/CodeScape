import { useEffect, useRef, useState } from "react";
import Editor, { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";

import type { NodeDetail } from "./types/codescape";

window.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });
monaco.editor.defineTheme("codescape", {
  base: "vs-dark",
  inherit: true,
  rules: [],
  colors: {
    "editor.background": "#070F18",
    "editor.lineHighlightBackground": "#141C26",
    "editorLineNumber.foreground": "#8291A4",
    "editor.selectionBackground": "#005141",
  },
});

export function SourceDiff({ original, modified }: { original: string; modified: string }) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const originalModel = monaco.editor.createModel(original, "python");
    const modifiedModel = monaco.editor.createModel(modified, "python");
    const diffEditor = monaco.editor.createDiffEditor(container, {
      theme: "codescape",
      fontFamily: '"JetBrains Mono Variable", Consolas, monospace',
      fontSize: 12,
      readOnly: true,
      originalEditable: false,
      renderSideBySide: true,
      useInlineViewWhenSpaceIsLimited: true,
      renderSideBySideInlineBreakpoint: 850,
      diffWordWrap: "on",
      automaticLayout: true,
      minimap: { enabled: false },
      scrollBeyondLastLine: false,
    });
    let cancelled = false;
    const frame = requestAnimationFrame(() => {
      if (!cancelled) {
        diffEditor.setModel({ original: originalModel, modified: modifiedModel });
      }
    });

    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      diffEditor.dispose();
      originalModel.dispose();
      modifiedModel.dispose();
    };
  }, [original, modified]);

  return <div ref={containerRef} style={{ height: "min(48vh, 410px)", width: "100%" }} />;
}

export default function SourceEditor({ node, sourceLine }: { node: NodeDetail; sourceLine: number | null }) {
  const [editor, setEditor] = useState<monaco.editor.IStandaloneCodeEditor | null>(null);
  useEffect(() => {
    if (!editor || sourceLine === null) return;
    const line = sourceLine - node.start_line + 1;
    if (line < 1 || sourceLine > node.end_line) return;
    editor.setPosition({ lineNumber: line, column: 1 });
    editor.revealLineInCenter(line);
  }, [editor, node.start_line, node.end_line, sourceLine]);

  const lineCount = Math.max(1, node.end_line - node.start_line + 1);
  const editorHeight = Math.min(320, Math.max(96, lineCount * 19 + 20));

  return <div className="source-editor">
    <Editor
      onMount={setEditor}
      height={editorHeight}
      theme="codescape"
      language="python"
      value={node.body_text}
      options={{
        ariaLabel: `Source for ${node.qualified_name}`,
        readOnly: true,
        domReadOnly: true,
        fontFamily: '"JetBrains Mono Variable", Consolas, monospace',
        fontSize: 12,
        lineHeight: 19,
        lineNumbersMinChars: 3,
        lineNumbers: (line) => String(line + node.start_line - 1),
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        wordWrap: "on",
        wrappingIndent: "same",
      }}
    />
  </div>;
}
