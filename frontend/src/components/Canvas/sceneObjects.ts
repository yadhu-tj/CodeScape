import {
  BackSide, BufferGeometry, Group, Line, LineBasicMaterial, LineDashedMaterial, Mesh,
  MeshBasicMaterial, MeshLambertMaterial, SphereGeometry, Vector3,
} from "three";

import type { GraphEdge, GraphNode, RepositoryGraph, VisualNodeState } from "../../types/codescape";

export type ResolvedEdge = GraphEdge & { dst_node_id: number };

export const sceneColors = {
  focused: "#ffffff", analyzing: "#42dedf", testing: "#ffba73", defect: "#ef4766",
  verified: "#61e6a6", impacted: "#ffba73", tests: "#bda7fd", neighbor: "#78c9ff", dim: "#314258",
};

const directoryColors = ["#79e0ca", "#9faef1", "#f5bc87", "#7bbce2", "#ccb1de", "#b4d881"];

function directoryColor(file: string) {
  const folder = file.slice(0, Math.max(0, file.lastIndexOf("/")));
  let hash = 0;
  for (const char of folder) hash = (Math.imul(hash, 31) + char.charCodeAt(0)) >>> 0;
  return directoryColors[hash % directoryColors.length];
}

function edgeOpacity(edge: GraphEdge) {
  return edge.confidence === "probable" ? 0.42 : 1;
}

export function createSceneObjects(graph: RepositoryGraph) {
  const sphere = new SphereGeometry(1, 16, 16);
  const rimMaterial = new MeshBasicMaterial({ color: sceneColors.focused, side: BackSide });
  const dashMaterial = new LineDashedMaterial({
    color: "#b4c3d3", dashSize: 1.45, gapSize: 0.95, transparent: true, opacity: 0.76, depthWrite: false,
  });
  const nodes = new Map(graph.nodes.map((node) => {
    const radius = 3.2 * Math.cbrt(Math.max(1, node.complexity));
    const color = directoryColor(node.file_path);
    const body = new Mesh(sphere, new MeshLambertMaterial({ color }));
    body.scale.setScalar(radius);
    const rim = new Mesh(sphere, rimMaterial);
    rim.scale.setScalar(radius * 1.25);
    rim.visible = false;
    const object = new Group();
    object.add(body, rim);
    return [node.id, { object, body, rim, color, radius }];
  }));
  const links: (ResolvedEdge & { source: number; target: number })[] = [];
  const edgeLines = new Map<number, Line<BufferGeometry, LineBasicMaterial>>();
  const stubs: { edge: GraphEdge; line: Line<BufferGeometry, LineDashedMaterial> }[] = [];
  const stubGroup = new Group();
  const stubCounts = new Map<number, number>();
  for (const edge of graph.edges) {
    const source = nodes.get(edge.src_node_id);
    if (!source) continue;
    if (edge.dst_node_id !== null && edge.confidence !== "unresolved" && nodes.has(edge.dst_node_id)) {
      links.push({ ...edge, dst_node_id: edge.dst_node_id, source: edge.src_node_id, target: edge.dst_node_id });
      const material = new LineBasicMaterial({ transparent: true });
      edgeLines.set(edge.id, new Line(new BufferGeometry(), material));
    } else if (edge.kind === "calls" && edge.confidence === "unresolved") {
      const index = stubCounts.get(edge.src_node_id) ?? 0;
      stubCounts.set(edge.src_node_id, index + 1);
      const angle = edge.src_node_id * 0.44 + index * 2.399963;
      const direction = new Vector3(Math.cos(angle), Math.sin(angle), Math.sin(index * 1.7) * 0.6).normalize();
      const geometry = new BufferGeometry().setFromPoints([
        direction.clone().multiplyScalar(source.radius + 0.7),
        direction.multiplyScalar(source.radius + 9),
      ]);
      const line = new Line(geometry, dashMaterial);
      line.computeLineDistances();
      line.visible = false;
      stubGroup.add(line);
      stubs.push({ edge, line });
    }
  }

  function paintNode(id: number, state: VisualNodeState, contextualColor?: string) {
    const node = nodes.get(id);
    if (!node) return;
    const { body, rim, color } = node;
    const material = body.material;
    rim.visible = state === "FOCUSED";
    const activeColor = state === "ANALYZING" ? sceneColors.analyzing
      : state === "TESTING" ? sceneColors.testing
      : state === "CONFIRMED_DEFECT" ? sceneColors.defect
      : state === "VERIFIED_FIX" ? sceneColors.verified
      : undefined;
    material.color.set(activeColor ?? contextualColor ?? color);
    material.emissive.set(activeColor ?? 0x000000);
    material.emissiveIntensity = activeColor ? 0.48 : 0;
  }

  return {
    data: { nodes: graph.nodes.map((node) => ({ ...node })), links },
    nodes, edgeLines, stubGroup, stubs,
    nodeObject: (node: GraphNode) => nodes.get(node.id)!.object,
    linkObject: (edge: ResolvedEdge) => edgeLines.get(edge.id)!,
    paintNode,
    paintEdge(edge: ResolvedEdge, color?: string, hide = false) {
      const line = edgeLines.get(edge.id)!;
      line.visible = !hide;
      line.material.color.set(color ?? (edge.kind === "calls" ? "#79abbe" : "#435a72"));
      line.material.opacity = edgeOpacity(edge);
      line.material.depthWrite = line.material.opacity === 1;
    },
    dispose() {
      sphere.dispose();
      rimMaterial.dispose();
      dashMaterial.dispose();
      for (const { body } of nodes.values()) body.material.dispose();
      for (const line of edgeLines.values()) {
        line.geometry.dispose();
        line.material.dispose();
      }
      for (const { line } of stubs) line.geometry.dispose();
    },
  };
}

export function cameraStandoff(camera: Vector3, target: Vector3, distance = 40) {
  const direction = camera.clone().sub(target);
  if (direction.lengthSq() < 1e-8) direction.set(0, 0, 1);
  return direction.normalize().multiplyScalar(distance).add(target);
}

export function createCameraFlight(position: Vector3, getTarget: () => Vector3) {
  // Controls may replace their target after zoomToFit or cameraPosition.
  // Track the rendered node as the simulation settles, until manual navigation.
  let tracked: Vector3 | null = null;
  const previous = new Vector3();
  const delta = new Vector3();
  let flight: {
    started: number; from: Vector3; to: Vector3; fromTarget: Vector3; toTarget: Vector3;
  } | null = null;
  return {
    start(target: Vector3, now: number, distance = 40) {
      tracked = target;
      previous.copy(target);
      flight = {
        started: now, from: position.clone(), to: cameraStandoff(position, target, distance),
        fromTarget: getTarget().clone(), toTarget: target.clone(),
      };
    },
    tick(now: number, reducedMotion: boolean) {
      if (!tracked) return;
      const lookAt = getTarget();
      delta.subVectors(tracked, previous);
      previous.copy(tracked);
      if (!flight) {
        position.add(delta);
        lookAt.add(delta);
        return;
      }
      flight.to.add(delta);
      flight.toTarget.copy(tracked);
      const elapsed = reducedMotion ? 1 : Math.min(1, (now - flight.started) / 1200);
      const t = elapsed * elapsed * (3 - 2 * elapsed);
      position.lerpVectors(flight.from, flight.to, t);
      lookAt.lerpVectors(flight.fromTarget, flight.toTarget, t);
      if (elapsed === 1) flight = null;
    },
    cancel() { tracked = null; flight = null; },
  };
}
