import { FileCode2, Folder } from "lucide-react";
import { useMemo, useState } from "react";
import { useHudStore, type HudStore } from "../../store/useHudStore";
import type { GraphNode } from "../../types/codescape";

interface Directory {
  folders: Map<string, Directory>;
  files: Map<string, GraphNode[]>;
}

const directory = (): Directory => ({ folders: new Map(), files: new Map() });
const byName = <T,>([a]: [string, T], [b]: [string, T]) => a.localeCompare(b);

export function LeftFileRail({ nodes, store, children }: { children: React.ReactNode; nodes: GraphNode[]; store: HudStore }) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<GraphNode["kind"] | "">("");
  const selectedId = useHudStore(store, (state) => state.selectedId);
  const showUnresolved = useHudStore(store, (state) => state.showUnresolved);
  const filter = query.trim().toLowerCase();
  // A symbol filter can hide the file row without changing what its header represents.
  const files = useMemo(() => new Map(nodes.filter(n => n.kind === "file")
    .map(n => [n.file_path, n.id])), [nodes]);
  const tree = useMemo(() => {
    const root = directory();
    for (const node of nodes) {
      if (kind && node.kind !== kind) continue;
      if (!node.file_path.toLowerCase().includes(filter) && !node.qualified_name.toLowerCase().includes(filter)) continue;
      const segments = node.file_path.split("/");
      const filename = segments.pop()!;
      let folder = root;
      for (const segment of segments) {
        if (!folder.folders.has(segment)) folder.folders.set(segment, directory());
        folder = folder.folders.get(segment)!;
      }
      if (!folder.files.has(filename)) folder.files.set(filename, []);
      folder.files.get(filename)!.push(node);
    }
    return root;
  }, [nodes, filter, kind]);

  function select(node: GraphNode) {
    return <button title={node.qualified_name} aria-current={selectedId === node.id || undefined}
      onClick={() => store.selectNode(node.id, null)}>
      <span>{node.kind === "file" ? "View file" : node.qualified_name.split(".").at(-1)}</span>
      <small>{node.kind === "file" ? "file" : `L${node.start_line}`}</small>
    </button>;
  }

  const expanded = Boolean(filter || kind) || undefined;

  function renderDirectory(folder: Directory) {
    return <>
      {[...folder.folders].sort(byName).map(([name, child]) => <details key={name} open={expanded}>
        <summary><Folder size={14} />{name}/</summary>
        <div className="file-tree-indent">{renderDirectory(child)}</div>
      </details>)}
      {[...folder.files].sort(byName).map(([name, symbols]) => {
        const classes = symbols.filter((node) => node.kind === "class");
        const grouped = new Map<number | undefined, GraphNode[]>();
        for (const node of symbols) {
          const parent = classes.reduce<GraphNode | undefined>((current, candidate) =>
            node.id !== candidate.id && node.qualified_name.startsWith(candidate.qualified_name + ".") &&
            candidate.start_line <= node.start_line && candidate.end_line >= node.end_line &&
            (!current || candidate.qualified_name.length > current.qualified_name.length)
              ? candidate : current, undefined);
          const siblings = grouped.get(parent?.id) ?? [];
          siblings.push(node);
          grouped.set(parent?.id, siblings);
        }
        function renderSymbols(parent?: number) {
          return <ul className="symbol-list">
            {grouped.get(parent)?.map((node) => <li key={node.id}>
              {grouped.has(node.id) ? <details open={expanded}>
                <summary onClick={() => store.selectNode(node.id, null)}>{node.qualified_name.split(".").at(-1)}</summary>
                {select(node)}{renderSymbols(node.id)}
              </details> : select(node)}
            </li>)}
          </ul>;
        }
        const path = symbols[0].file_path;
        const fileId = files.get(path);
        return <details key={name} open={expanded}>
          <summary title={path} aria-current={fileId === selectedId || undefined}
            onClick={() => { if (fileId !== undefined) store.selectNode(fileId, null); }}><FileCode2 size={14} />{name}</summary>
          {renderSymbols()}
        </details>;
      })}
    </>;
  }

  return <aside className="file-rail" aria-label="Files and symbols">
    {children}
    <div className="rail-header">
      <h2>Files <small>{new Set(nodes.map(node => node.file_path)).size} files</small></h2>
      <input aria-label="Filter files and symbols" type="search" placeholder="Filter files and symbols"
        value={query} onChange={(event) => setQuery(event.target.value)} />
      <select aria-label="Symbol kind" value={kind} onChange={(event) => setKind(event.target.value as typeof kind)}>
        <option value="">All symbol kinds</option>
        <option value="file">Files</option>
        <option value="class">Classes</option>
        <option value="function">Functions</option>
      </select>
      <label><input type="checkbox" checked={showUnresolved}
        onChange={(event) => store.setState({ showUnresolved: event.target.checked })} /> Show unresolved calls</label>
    </div>
    <div className="file-list">
      {tree.folders.size === 0 && tree.files.size === 0 ? <p className="muted">No matching symbols</p>
        : renderDirectory(tree)}
    </div>
  </aside>;
}
