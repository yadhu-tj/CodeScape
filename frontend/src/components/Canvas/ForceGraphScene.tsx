import { Focus, ZoomOut } from "lucide-react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import ForceGraph3D, { type ForceGraphMethods, type LinkObject, type NodeObject } from "react-force-graph-3d";
import { Raycaster, Vector2 } from "three";
import type { TrackballControls } from "three/addons/controls/TrackballControls.js";

import { useHudStore, type CanvasController, type HudStore } from "../../store/useHudStore";
import type { GraphNode, RepositoryGraph, VisualNodeState } from "../../types/codescape";
import { createParticleEngine } from "./ParticleEngine";
import { createCameraFlight, createSceneObjects, layoutTicks, sceneColors, type ResolvedEdge } from "./sceneObjects";

type GraphMethods = ForceGraphMethods<NodeObject<GraphNode>, LinkObject<GraphNode, ResolvedEdge>>;

const nodeLabel = ({ qualified_name }: GraphNode) =>
  qualified_name.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");

function Legend({ store }: { store: HudStore }) {
  const impact = useHudStore(store, (state) => state.blastRadius);
  const summary = useHudStore(store, (state) => state.summary);

  const repo = useHudStore(store, state => state.repository);
  const verified = useHudStore(store, state => state.patch?.status === "verified");
  const runId = useHudStore(store, state => state.run?.id);
  const selected = useHudStore(store, state => state.selectedId);
  const showUnresolved = useHudStore(store, state => state.showUnresolved);
  const [expanded, setExpanded] = useState(true);
  const impacted = impact && [...Object.values(impact.impacted_nodes_by_depth),
    ...Object.values(impact.impacted_test_callers_by_depth)].flat().length;

  return <>
    <div className="scene-caption">
      {verified && runId ? `Run #${runId} · Patch verified`
        : impact ? `Blast radius · ${impacted} callers · ${impact.impacted_entrypoints.length} ${impact.impacted_entrypoints.length === 1 ? "entrypoint" : "entrypoints"}`
        : `${repo.name} #${repo.id} · ${summary.route_count} routes`}
    </div>
    <div className="scene-legend">
      <div className="legend-heading">
        {summary.node_count} symbols
        <button className="text-button" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? "Hide key" : "Show key"}
        </button>
      </div>
      {expanded && <>
        <div className="legend-row">Nodes
          <span><i className="directory-key" />By folder</span>
          {selected !== null && <span><i style={{ background: sceneColors.focused }} />Selected</span>}
          {impact && <>
            <span><i style={{ background: sceneColors.impacted }} />Impacted</span>
            <span><i style={{ background: sceneColors.tests }} />Test callers</span>
          </>}
        </div>
        <div className="legend-row confidence-legend">Edges
          <span><i />Confirmed</span><span><i />Probable</span>
          <button className="text-button" aria-pressed={showUnresolved}
            onClick={() => store.setState({ showUnresolved: !showUnresolved })}>
            <i />Unresolved ({summary.calls_by_confidence.unresolved ?? 0})
          </button>
        </div>
      </>}
    </div>
    <div className="graph-hint">
      <span>Left-drag to rotate · Scroll to zoom · Right-drag to pan</span>
      <span>Drag to rotate · Pinch to zoom · Tap to inspect</span>
    </div>
  </>;
}

const Canvas = memo(function Canvas({ graph, store }: { graph: RepositoryGraph; store: HudStore }) {
  const viewport = useRef<HTMLDivElement>(null);
  const tooltip = useRef<HTMLDivElement>(null);
  const graphRef = useRef<GraphMethods>();
  const stopFocus = useRef<() => void>();
  const stubPick = useRef<(event: MouseEvent) => boolean>();
  const [size, setSize] = useState({ width: 0, height: 0 });
  const objects = useMemo(() => createSceneObjects(graph), [graph]);
  const ready = size.width > 0 && size.height > 0;

  useEffect(() => {
    const container = viewport.current!;
    const observer = new ResizeObserver(([entry]) => setSize({
      width: Math.floor(entry.contentRect.width),
      height: Math.floor(entry.contentRect.height),
    }));
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  useEffect(() => () => objects.dispose(), [objects]);

  useEffect(() => {
    const instance = graphRef.current;
    if (!ready || !instance || !viewport.current || !tooltip.current) return;
    const surface = viewport.current;
    const label = tooltip.current;

    // Reduce the drawing buffer only on software WebGL. Keep CSS dimensions
    // and camera coordinates unchanged for picking and orbit controls.
    const renderer = instance.renderer();
    const gl = renderer.getContext();
    const info = gl.getExtension("WEBGL_debug_renderer_info");
    if (info && /SwiftShader|llvmpipe/i.test(gl.getParameter(info.UNMASKED_RENDERER_WEBGL))) {
      renderer.setPixelRatio(0.75);
    }
    const scene = instance.scene();
    const camera = instance.camera();
    const controls = instance.controls() as TrackballControls;
    // The library's tween cancellation can throw when a second node is selected mid-flight.
    const cameraFlight = createCameraFlight(camera.position, () => controls.target);
    const effects = createParticleEngine(objects.data.links.length);
    scene.add(objects.group, effects.group);
    // The layout tick precedes the library's node transform updates. Upload
    // only once those transforms are final for the current render.
    const previousRender = scene.onBeforeRender;
    scene.onBeforeRender = function (...args) {
      previousRender.apply(this, args);
      objects.sync();
    };
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const simulatedNodes = new Map(objects.data.nodes.map((node) => [node.id, node as NodeObject<GraphNode>]));
    const position = (id: number) => objects.nodes.get(id)?.object.position;
    let focusRequest = store.getState().selectedId;
    let activeId: number | null = null;
    let activeState: VisualNodeState = "IDLE";
    let affected: ResolvedEdge[] = [];
    let showUnresolved = store.getState().showUnresolved;
    function cancelFlight() {
      focusRequest = null;
      cameraFlight.cancel();
    }
    stopFocus.current = cancelFlight;
    controls.addEventListener("start", cancelFlight);

    const controller: CanvasController = {
      flyToNode(id) {
        focusRequest = id;
        if (window.matchMedia("(max-width: 879px)").matches) {
          surface.scrollIntoView({ block: "nearest", behavior: motion.matches ? "instant" : "smooth" });
        }
      },
      setNodeState(id, state) {
        if (id === activeId && state === "CONFIRMED_DEFECT" && activeState !== state) effects.startShockwave();
        if (id === activeId) activeState = state;
        objects.paintNode(id, state);
      },
    };
    store.canvasControllerRef.current = controller;

    function repaint(state: ReturnType<HudStore["getState"]>) {
      const impact = state.blastRadius;
      const search = !impact && state.search?.anchor_node?.id === state.selectedId ? state.search : null;
      const impacted = new Set(Object.values(impact?.impacted_nodes_by_depth ?? {}).flat().map(({ id }) => id));
      const testCallers = new Set(Object.values(impact?.impacted_test_callers_by_depth ?? {}).flat().map(({ id }) => id));
      const directCalls = [...(search?.callers ?? []), ...(search?.callees ?? [])];
      const neighbors = new Set(directCalls.map(({ node_id }) => node_id));
      const neighborEdges = new Set(directCalls.map(({ id }) => id));
      const affectedEdges = new Set(impact?.affected_edges.map(({ id }) => id));
      const affectedTestEdges = new Set(impact?.affected_test_edges.map(({ id }) => id));
      affected = objects.data.links.filter(({ id }) => affectedEdges.has(id) || affectedTestEdges.has(id));
      showUnresolved = state.showUnresolved;
      objects.stubLines.visible = showUnresolved;
      if (!showUnresolved) label.hidden = true;
      if (activeId !== state.selectedId) activeState = "IDLE";
      activeId = state.selectedId;

      for (const [id] of objects.nodes) {
        const color = impacted.has(id) ? sceneColors.impacted
          : testCallers.has(id) ? sceneColors.tests
          : neighbors.has(id) ? sceneColors.neighbor
          : impact ? sceneColors.dim : undefined;
        if (id !== activeId) objects.paintNode(id, "IDLE", color);
      }
      if (activeId !== null) {
        controller.setNodeState(activeId, state.patch?.status === "verified" ? "VERIFIED_FIX"
          : state.testing ? "TESTING"
          : state.run?.classification === "CONFIRMED_DEFECT" ? "CONFIRMED_DEFECT"
          : state.impactLoading ? "ANALYZING" : "FOCUSED");
      }
      for (const edge of objects.data.links) {
        const color = affectedEdges.has(edge.id) ? sceneColors.impacted
          : affectedTestEdges.has(edge.id) ? sceneColors.tests
          : neighborEdges.has(edge.id) ? sceneColors.neighbor
          : impact ? sceneColors.dim : undefined;
        objects.paintEdge(edge, color, Boolean(impact && edge.kind !== "calls"));
      }
    }
    repaint(store.getState());
    const unsubscribe = store.subscribe((state, previous) => {
      if (state.blastRadius && state.blastRadius !== previous.blastRadius) {
        focusRequest = state.blastRadius.target_node.id;
      }
      if (state.selectedId !== previous.selectedId || state.blastRadius !== previous.blastRadius ||
          state.search !== previous.search || state.impactLoading !== previous.impactLoading ||
          state.testing !== previous.testing || state.run !== previous.run || state.patch !== previous.patch ||
          state.showUnresolved !== previous.showUnresolved) repaint(state);
    });

    const raycaster = new Raycaster();
    const pointer = new Vector2();
    const nodeBodies = [...objects.nodes.values()].map(({ body }) => body);
    raycaster.params.Line = { threshold: 0.9 };
    function hitStub(event: MouseEvent) {
      if (!showUnresolved || !objects.stubs.length) return undefined;
      const { left, top, width, height } = surface.getBoundingClientRect();
      pointer.set(2 * (event.clientX - left) / width - 1, 1 - 2 * (event.clientY - top) / height);
      raycaster.setFromCamera(pointer, camera);
      const hit = raycaster.intersectObject(objects.stubLines, false)[0];
      if (!hit) return undefined;
      const occluder = raycaster.intersectObjects(nodeBodies, false)[0];
      if (occluder && occluder.distance < hit.distance) return undefined;
      return hit.index === undefined ? undefined : objects.stubs[hit.index / 2]?.edge;
    }
    stubPick.current = (event) => {
      const edge = hitStub(event);
      if (edge) store.selectNode(edge.src_node_id, edge.call_site_line);
      return Boolean(edge);
    };
    function hideTooltip() { label.hidden = true; }
    let hoverFrame = 0;
    function hoverStub(event: PointerEvent) {
      cancelAnimationFrame(hoverFrame);
      if (event.buttons) return hideTooltip();
      hoverFrame = requestAnimationFrame(() => updateTooltip(event));
    }
    function updateTooltip(event: PointerEvent) {
      const edge = event.buttons ? undefined : hitStub(event);
      if (!edge) return hideTooltip();
      const { left, top, width } = surface.getBoundingClientRect();
      label.textContent = (edge.raw_callee_expr ?? "Unresolved call") +
        (edge.call_site_line === null ? "" : ` · Line ${edge.call_site_line}`);
      label.style.left = `${Math.max(0, Math.min(event.clientX - left + 10, width - 220))}px`;
      label.style.top = `${event.clientY - top + 12}px`;
      label.hidden = false;
    }
    surface.addEventListener("pointermove", hoverStub);
    function leave() {
      cancelAnimationFrame(hoverFrame);
      hideTooltip();
    }
    surface.addEventListener("pointerleave", leave);

    let frame: number;
    function animate(now: number) {
      if (focusRequest !== null) {
        const target = simulatedNodes.get(focusRequest);
        if (target && Number.isFinite(target.x) && Number.isFinite(target.y) && Number.isFinite(target.z)) {
          const center = objects.nodes.get(focusRequest)!.object.position;
          const tracing = store.getState().blastRadius?.target_node.id === focusRequest;
          cameraFlight.start(center, now, tracing ? Math.max(72, camera.position.distanceTo(center)) : 40);
          focusRequest = null;
        }
      }
      cameraFlight.tick(now, motion.matches);
      const active = activeId === null ? undefined : objects.nodes.get(activeId);
      if (active && !motion.matches) {
        if (activeState === "ANALYZING") active.body.material.emissiveIntensity = 0.45 + 0.3 * Math.sin(now / 170);
        if (activeState === "TESTING") active.body.material.emissiveIntensity = now % 550 < 150 ? 0.9 : 0.28;
      }
      const defect = active && activeState === "CONFIRMED_DEFECT"
        ? { position: active.object.position, radius: active.radius } : null;
      effects.tick(now, camera, motion.matches, defect, affected, position);
      frame = requestAnimationFrame(animate);
    }
    frame = requestAnimationFrame(animate);
    return () => {
      cancelAnimationFrame(frame);
      unsubscribe();
      stopFocus.current = undefined;
      controls.removeEventListener("start", cancelFlight);
      surface.removeEventListener("pointermove", hoverStub);
      surface.removeEventListener("pointerleave", leave);
      leave();
      stubPick.current = undefined;
      store.canvasControllerRef.current = null;
      scene.onBeforeRender = previousRender;
      scene.remove(objects.group, effects.group);
      effects.dispose();
    };
  }, [graph, objects, ready, store]);

  return <div className="scene-viewport" ref={viewport}>
    {ready && <ForceGraph3D<GraphNode, ResolvedEdge>
      ref={graphRef}
      rendererConfig={{ antialias: false }}
      graphData={objects.data}
      width={size.width}
      height={size.height}
      backgroundColor="#070f18"
      showNavInfo={false}
      controlType="trackball"
      warmupTicks={40}
      nodeThreeObject={objects.nodeObject}
      linkVisibility={false}
      cooldownTicks={layoutTicks(graph.nodes.length)}
      onEngineTick={objects.invalidate}
      onEngineStop={objects.invalidate}
      onNodeDrag={objects.invalidate}
      onNodeDragEnd={objects.invalidate}
      nodeLabel={nodeLabel}
      onNodeClick={(node, event) => {
        if (!stubPick.current?.(event)) store.selectNode(node.id);
      }}
      onLinkClick={(_edge, event) => stubPick.current?.(event)}
      onBackgroundClick={(event) => stubPick.current?.(event)}
    />}
    <div className="graph-tools">
      <button className="icon" title="Reset camera framing" aria-label="Reset camera framing"
        onClick={() => { stopFocus.current?.(); graphRef.current?.zoomToFit(0, 48); }}><Focus size={16} /></button>
      <button className="icon" title="Zoom out" aria-label="Zoom out" onClick={() => {
        const graph = graphRef.current;
        if (!graph) return;
        stopFocus.current?.();
        const target = (graph.controls() as TrackballControls).target;
        const position = graph.camera().position.clone().sub(target).multiplyScalar(1.25).add(target);
        graph.cameraPosition(position, target, 0);
      }}><ZoomOut size={16} /></button>
    </div>
    <div className="stub-tooltip" ref={tooltip} role="tooltip" hidden />
  </div>;
});

export default function ForceGraphScene({ graph, store }: { graph: RepositoryGraph; store: HudStore }) {
  return <section className="scene" aria-label="3D dependency graph">
    <Canvas graph={graph} store={store} />
    <Legend store={store} />
  </section>;
}
