import { useEffect, useState } from "react";
import Editor, { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";

import type { NodeDetail } from "./types/codescape";

window.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });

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
      theme="vs-dark"
      language="python"
      value={node.body_text}
      options={{
        ariaLabel: `Source for ${node.qualified_name}`,
        readOnly: true,
        domReadOnly: true,
        fontSize: 12,
        lineNumbers: (line) => String(line + node.start_line - 1),
        minimap: { enabled: false },
        scrollBeyondLastLine: false,
        wordWrap: "on",
        wrappingIndent: "same",
      }}
    />
  </div>;
}
