import { ArrowRight, CircleCheck, CodeXml, FlaskConical, GitFork, Radar } from "lucide-react";
import { lazy, Suspense, useEffect, useRef } from "react";

import type { BlastRadiusResponse, Call, NodeDetail, GraphNode, RepositoryGraph } from "./types/codescape";
import { CheckoutReview } from "./CheckoutReview";
import { useHudStore, type HudStore } from "./store/useHudStore";

const SourceEditor = lazy(() => import("./SourceEditor"));

interface Props {
  graph: RepositoryGraph;
  store: HudStore;
  terminal: HTMLElement | null;
  node: NodeDetail | null;
  nodeLoading: boolean;
  nodeError: string | null;
  impact: BlastRadiusResponse | null;
  impactLoading: boolean;
  impactError: string | null;
  showImpact: boolean;
  onToggleImpact: () => void;
  onSelect: (id: number) => void;
  searchSummary: string | null;
}

function renderInlineMarkdown(text: string): Array<string | JSX.Element> {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((token, index) => {
    if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
      return <strong key={index}>{token.slice(2, -2)}</strong>;
    }
    if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
      return <code key={index}>{token.slice(1, -1)}</code>;
    }
    return token;
  });
}

function SummaryMarkdown({ text }: { text: string }) {
  const blocks: JSX.Element[] = [];
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  let listItems: string[] = [];

  function flushList(key: string) {
    if (listItems.length === 0) return;
    blocks.push(<ul key={key}>
      {listItems.map((item, idx) => <li key={idx}>{renderInlineMarkdown(item)}</li>)}
    </ul>);
    listItems = [];
  }

  lines.forEach((rawLine, index) => {
    const line = rawLine.trim();
    if (!line) {
      flushList(`list-${index}`);
      return;
    }
    const bullet = line.match(/^[-*•]\s+(.+)$/);
    if (bullet) {
      listItems.push(bullet[1]);
      return;
    }
    flushList(`list-${index}`);
    const heading = line.match(/^#{1,4}\s+(.+)$/);
    if (heading) {
      blocks.push(<p key={`h-${index}`}><strong>{renderInlineMarkdown(heading[1])}</strong></p>);
      return;
    }
    blocks.push(<p key={`p-${index}`}>{renderInlineMarkdown(line)}</p>);
  });
  flushList("list-end");
  return <div className="search-summary">{blocks}</div>;
}

function Calls({ title, calls, onSelect }: { title: string; calls: Call[]; onSelect: Props["onSelect"] }) {
  return <section className="inspector-section">
    <h3>{title}</h3>
    {calls.length > 0 ? <ul className="symbol-list">
      {calls.map((call) => <li key={call.id}>
        <button title={call.qualified_name} onClick={() => onSelect(call.node_id)}>
          <span>{call.qualified_name}</span><small>{call.confidence}</small>
        </button>
      </li>)}
    </ul> : <p className="muted">None detected</p>}
  </section>;
}

function ImpactGroups({ title, groups, onSelect }: {
  title: string;
  groups: Record<string, GraphNode[]>;
  onSelect: Props["onSelect"];
}) {
  return <section className="inspector-section">
    <h3>{title}</h3>
    {Object.keys(groups).length === 0 && <p className="muted">None detected</p>}
    {Object.entries(groups).map(([depth, nodes]) => <ul className="symbol-list" key={depth}>
      {nodes.map((node) => <li key={node.id}>
        <button title={node.qualified_name} onClick={() => onSelect(node.id)}>
          <span>{node.route_path ?? node.qualified_name}</span>
          <small>{depth} {depth === "1" ? "hop" : "hops"}</small>
        </button>
      </li>)}
    </ul>)}
  </section>;
}

function Overview({ graph, onSelect }: Pick<Props, "graph" | "onSelect">) {
  const { repo, nodes, summary } = graph;
  const routes = nodes.filter(node => node.route_path);
  return <>
    <div className="inspector-title overview">
      <h2>Repository overview <small><CircleCheck size={13} /> Indexed</small></h2>
      <strong>{repo.name} #{repo.id}</strong>
      <p className="muted">Select a symbol in the 3D graph or file tree to inspect its source, call graph, and blast radius.</p>
      <div className="metrics">
        <div><b>{summary.node_count}</b>Symbols</div>
        <div><b>{summary.calls_by_confidence.confirmed ?? 0}</b>Confirmed</div>
        <div><b>{summary.calls_by_confidence.unresolved ?? 0}</b>Unresolved</div>
      </div>
    </div>
    <section className="inspector-section">
      <h3>HTTP entrypoints <small>{routes.length} routes</small></h3>
      {routes.length === 0 && <p className="muted">None detected</p>}
      <ul className="routes">
        {routes.map(node => <li key={node.id}>
          <button onClick={() => onSelect(node.id)}>
            <span>{node.route_path}<small>{node.qualified_name}</small></span><ArrowRight size={15} />
          </button>
        </li>)}
      </ul>
    </section>
  </>;
}

export function Inspector(props: Props) {
  const { node, nodeError, nodeLoading, impact, impactLoading, impactError, onSelect } = props;
  const tab = useHudStore(props.store, (state) => state.inspectorTab);
  const sourceLine = useHudStore(props.store, (state) => state.sourceLine);
  const panel = useRef<HTMLElement>(null);
  useEffect(() => { panel.current?.scrollTo(0, 0); }, [node?.id]);
  return <aside ref={panel} className="inspector" aria-label="Symbol inspector">
    {!node && !nodeLoading && !nodeError && <Overview graph={props.graph} onSelect={onSelect} />}
    {!node && (nodeLoading || nodeError) && <div className="inspector-title">
      <h2>Inspector</h2>
      {nodeError ? <p role="alert">{nodeError}</p> :
        <p className="muted">{nodeLoading ? "Loading source…" : "Choose a symbol in the graph or file list."}</p>}
    </div>}
    {node && <>
      <div className="inspector-title">
        <div className="symbol-kind">{node.kind} · McCabe complexity {node.complexity}</div>
        <h2>{node.qualified_name}</h2>
        <p className="source-location">{node.file_path}:{node.start_line}–{node.end_line}</p>
        {node.route_path && <p className="route-label">{node.route_path}</p>}
        <button className="primary-button" aria-pressed={props.showImpact} onClick={props.onToggleImpact}>
          <Radar size={15} />{props.showImpact ? "Clear blast radius" : "Simulate blast radius"}
        </button>
      </div>
      {tab !== "regression" && props.searchSummary && <section className="inspector-section">
        <h3>AI summary</h3><SummaryMarkdown text={props.searchSummary} />
      </section>}
      {props.showImpact && <div aria-live="polite">
        {impactLoading && <p className="inspector-section muted">Tracing callers…</p>}
        {impactError && <p className="inspector-section" role="alert">{impactError}</p>}
        {impact && <details className="impact-details" open={tab !== "regression"}>
          <summary>Blast radius details</summary>
          <ImpactGroups title="Application impact" groups={impact.impacted_nodes_by_depth} onSelect={onSelect} />
          <ImpactGroups title="Test callers" groups={impact.impacted_test_callers_by_depth} onSelect={onSelect} />
          <section className="inspector-section">
            <h3>Confirmed entrypoints</h3>
            {impact.impacted_entrypoints.length > 0 ? <ul className="symbol-list">
              {impact.impacted_entrypoints.map((entry) => <li key={entry.id}>
                <button onClick={() => onSelect(entry.id)}>
                  <span>{entry.route_path ?? entry.qualified_name}</span><small>{entry.entrypoint_kind}</small>
                </button>
              </li>)}
            </ul> : <p className="muted">None detected</p>}
            <p className="completeness"><strong>{impact.unresolved_touch_count} unresolved call sites.</strong>{" "}
              {impact.completeness_note}</p>
          </section>
        </details>}
      </div>}
      <div className="inspector-tabs" role="group" aria-label="Inspector view">
        <button aria-pressed={tab === "source"} onClick={() => props.store.setState({ inspectorTab: "source" })}><CodeXml size={15} />Source</button>
        <button aria-pressed={tab === "calls"} onClick={() => props.store.setState({ inspectorTab: "calls" })}><GitFork size={15} />Calls</button>
        {node.kind === "function" && <button aria-pressed={tab === "regression"}
          onClick={() => props.store.setState({ inspectorTab: "regression" })}>
          <FlaskConical size={15} />Regression
        </button>}
      </div>
      {tab === "source" && <section className="inspector-section" aria-label="Read-only source">
        <h3>Source <small>Python · Lines {node.start_line}–{node.end_line}</small></h3>
        {sourceLine !== null && <p className="muted">Unresolved call on line {sourceLine}</p>}
        <Suspense fallback={<pre className="source-loading">{node.body_text}</pre>}>
          <SourceEditor node={node} sourceLine={sourceLine} />
        </Suspense>
      </section>}
      {node.kind === "function" && <section className="inspector-section" aria-label="Tests" hidden={tab !== "regression"}>
        <h3>Regression</h3>
        {node.checkout_case || node.signature_case || node.reviewed_baseline
          ? <CheckoutReview key={node.id} store={props.store} node={node} terminal={props.terminal} />
          : <p className="muted">No reviewed test available for this symbol.</p>}
      </section>}
      {tab === "calls" && <>
      <Calls title="Direct callers" calls={node.callers} onSelect={onSelect} />
      <Calls title="Direct callees" calls={node.callees} onSelect={onSelect} />
      {node.unresolved_calls.length > 0 && <section className="inspector-section">
        <h3>Unresolved outgoing calls</h3>
        <ul className="symbol-list">
          {node.unresolved_calls.map((edge) => <li key={edge.id}>
            <button onClick={() => props.store.selectNode(node.id, edge.call_site_line)}>
              <span>{edge.raw_callee_expr ?? "Unresolved call"}</span>
              {edge.call_site_line !== null && <small>Line {edge.call_site_line}</small>}
            </button>
          </li>)}
        </ul>
      </section>}
      </>}
    </>}
  </aside>;
}
