import Editor, { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor/esm/vs/editor/editor.api";
import "monaco-editor/esm/vs/basic-languages/python/python.contribution";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";

import type { NodeDetail } from "./api";

window.MonacoEnvironment = { getWorker: () => new EditorWorker() };
loader.config({ monaco });

export default function SourceEditor({ node }: { node: NodeDetail }) {
  return <div className="source-editor">
    <Editor
      height={240}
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
