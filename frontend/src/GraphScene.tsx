import { useEffect, useMemo, useRef, useState } from "react";
import ForceGraph3D from "react-force-graph-3d";

import type { BlastRadius, GraphSearch, RepositoryGraph, SymbolNode } from "./api";

const colors = { file: "#597290", class: "#a792f1", function: "#79e0ca" };

interface Props {
  graph: RepositoryGraph;
  selectedId: number | null;
  impact: BlastRadius | null;
  search: GraphSearch | null;
  onSelect: (id: number) => void;
}

export default function GraphScene({ graph, selectedId, impact, search, onSelect }: Props) {
  const surface = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    const container = surface.current;
    if (!container) return;
    const observer = new ResizeObserver(([entry]) => setSize({
      width: Math.floor(entry.contentRect.width),
      height: Math.floor(entry.contentRect.height),
    }));
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  const graphData = useMemo(() => ({
    nodes: graph.nodes.map((node) => ({ ...node })),
    links: graph.edges.flatMap((edge) => edge.dst_node_id === null ? [] : [{
      ...edge, source: edge.src_node_id, target: edge.dst_node_id,
    }]),
  }), [graph]);
  const impacted = useMemo(
    () => new Set(Object.values(impact?.impacted_nodes_by_depth ?? {}).flat().map(({ id }) => id)), [impact],
  );
  const testCallers = useMemo(
    () => new Set(Object.values(impact?.impacted_test_callers_by_depth ?? {}).flat().map(({ id }) => id)), [impact],
  );
  const affected = new Set(impact?.affected_edges.map(({ id }) => id));
  const testEdges = new Set(impact?.affected_test_edges.map(({ id }) => id));
  const neighbors = impact ? [] : [...(search?.callers ?? []), ...(search?.callees ?? [])];
  const neighborIds = new Set(neighbors.map((call) => call.node_id));
  const neighborEdges = new Set(neighbors.map((call) => call.id));

  function nodeColor(node: SymbolNode) {
    if (node.id === selectedId) return "#f6faff";
    if (impacted.has(node.id)) return "#ffba73";
    if (testCallers.has(node.id)) return "#bda7fd";
    if (neighborIds.has(node.id)) return "#78c9ff";
    return impact ? "#26394a" : colors[node.kind];
  }

  return <section className="scene" aria-label="3D dependency graph">
    <div className="scene-viewport" ref={surface}>
      {size.width > 0 && size.height > 0 && <ForceGraph3D
        graphData={graphData}
        width={size.width}
        height={size.height}
        backgroundColor="#101b28"
        nodeVal={(node) => node.kind === "file" ? 2 : Math.max(1, node.complexity)}
        nodeResolution={12}
        nodeOpacity={0.9}
        nodeColor={nodeColor}
        nodeLabel={(node) => node.qualified_name
          .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")}
        onNodeClick={(node) => onSelect(node.id)}
        linkColor={(edge) => {
          if (affected.has(edge.id)) return "#ffba73";
          if (testEdges.has(edge.id)) return "#bda7fd";
          if (neighborEdges.has(edge.id)) return "#78c9ff";
          return !impact && edge.kind === "calls" ? "#79abbe" : "#32485f";
        }}
        linkWidth={(edge) => affected.has(edge.id) || testEdges.has(edge.id) || neighborEdges.has(edge.id) ? 1.4 : 0.35}
        linkDirectionalArrowLength={(edge) => affected.has(edge.id) || testEdges.has(edge.id) ? 3 : 0}
        linkOpacity={0.55}
        linkVisibility={(edge) => impact === null || edge.kind === "calls"}
      />}
    </div>
    <div className="scene-legend" aria-hidden="true">
      {impact ? <>
        <span><i style={{ background: "#f6faff" }} /> Selected</span>
        <span><i style={{ background: "#ffba73" }} /> Impacted</span>
        <span><i style={{ background: "#bda7fd" }} /> Test callers</span>
      </> : search ? <>
        <span><i style={{ background: "#f6faff" }} /> Search anchor</span>
        <span><i style={{ background: "#78c9ff" }} /> Direct calls</span>
      </> : Object.entries(colors).map(([kind, color]) =>
        <span key={kind}><i style={{ background: color }} /> {kind}</span>
      )}
    </div>
  </section>;
}
