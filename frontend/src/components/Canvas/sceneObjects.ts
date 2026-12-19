import {
  BackSide, BufferAttribute, BufferGeometry, Color, DynamicDrawUsage, Group, InstancedMesh,
  LineBasicMaterial, LineDashedMaterial, LineSegments, Matrix4, Mesh, MeshBasicMaterial,
  MeshLambertMaterial, Sphere, SphereGeometry, Vector3, type Intersection, type Raycaster,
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

function segments(count: number, material: LineBasicMaterial) {
  const geometry = new BufferGeometry();
  const positions = new BufferAttribute(new Float32Array(count * 6), 3).setUsage(DynamicDrawUsage);
  geometry.setAttribute("position", positions);
  const lines = new LineSegments(geometry, material);
  lines.frustumCulled = false;
  return { lines, positions };
}

function coloredSegments(count: number, opacity: number) {
  const batch = segments(count, new LineBasicMaterial({
    vertexColors: true, transparent: true, opacity, depthWrite: opacity === 1,
  }));
  const colors = new BufferAttribute(new Float32Array(count * 6), 3);
  batch.lines.geometry.setAttribute("color", colors);
  return { ...batch, colors, used: 0 };
}

// DragControls restarts cooldown even on release. Dense graphs use the initial
// warmup layout, then only the node moved by the user changes position.
// With zero live ticks the library still publishes transforms on engine stop.
export function layoutTicks(count: number) {
  return count >= 1000 ? 0 : count >= 300 ? 45 : Infinity;
}

// Picking needs the sphere surface, not a triangle scan of the render mesh.
const bounds = new Sphere();
const point = new Vector3();
function pickSphere(this: Mesh, raycaster: Raycaster, hits: Intersection[]) {
  bounds.center.setFromMatrixPosition(this.matrixWorld);
  bounds.radius = this.matrixWorld.getMaxScaleOnAxis();
  if (!raycaster.ray.intersectSphere(bounds, point)) return;
  const distance = raycaster.ray.origin.distanceTo(point);
  if (distance >= raycaster.near && distance <= raycaster.far) {
    hits.push({ distance, point: point.clone(), object: this });
  }
}

export function createSceneObjects(graph: RepositoryGraph) {
  const sphere = new SphereGeometry(1, 16, 16);
  const rimMaterial = new MeshBasicMaterial({ color: sceneColors.focused, side: BackSide });
  const group = new Group();
  const instances = new InstancedMesh(sphere, new MeshLambertMaterial(), graph.nodes.length);
  instances.instanceMatrix.setUsage(DynamicDrawUsage);
  instances.frustumCulled = false;
  group.add(instances);
  const nodes = new Map(graph.nodes.map((node, index) => {
    const radius = 3.2 * Math.cbrt(Math.max(1, node.complexity));
    const color = directoryColor(node.file_path);
    // The graph library still owns each transform, hit target and drag handle.
    // Only emissive states need a separate material in the rendered scene.
    const body = new Mesh(sphere, new MeshLambertMaterial({ color }));
    body.scale.setScalar(radius);
    body.updateMatrix();
    body.matrixAutoUpdate = false;
    body.raycast = pickSphere;
    body.visible = false;
    instances.setColorAt(index, body.material.color);
    const rim = new Mesh(sphere, rimMaterial);
    rim.scale.setScalar(radius * 1.25);
    rim.updateMatrix();
    rim.matrixAutoUpdate = false;
    rim.visible = false;
    rim.raycast = () => {};
    const object = new Group();
    object.add(body, rim);
    return [node.id, { object, body, rim, color, radius, index }];
  }));
  const links: (ResolvedEdge & { source: number; target: number })[] = [];
  const stubs: { edge: GraphEdge; origin: Vector3; start: Vector3; end: Vector3 }[] = [];
  const stubCounts = new Map<number, number>();
  for (const edge of graph.edges) {
    const source = nodes.get(edge.src_node_id);
    if (!source) continue;
    if (edge.dst_node_id !== null && edge.confidence !== "unresolved" && nodes.has(edge.dst_node_id)) {
      links.push({ ...edge, dst_node_id: edge.dst_node_id, source: edge.src_node_id, target: edge.dst_node_id });
    } else if (edge.kind === "calls" && edge.confidence === "unresolved") {
      const index = stubCounts.get(edge.src_node_id) ?? 0;
      stubCounts.set(edge.src_node_id, index + 1);
      const angle = edge.src_node_id * 0.44 + index * 2.399963;
      const direction = new Vector3(Math.cos(angle), Math.sin(angle), Math.sin(index * 1.7) * 0.6).normalize();
      stubs.push({ edge, origin: source.object.position,
        start: direction.clone().multiplyScalar(source.radius + 0.7),
        end: direction.multiplyScalar(source.radius + 9) });
    }
  }

  const dashed = segments(stubs.length, new LineDashedMaterial({
    color: "#b4c3d3", dashSize: 1.45, gapSize: 0.95, transparent: true, opacity: 0.76, depthWrite: false,
  }));
  const distances = new BufferAttribute(new Float32Array(stubs.length * 2), 1);
  stubs.forEach(({ start, end }, i) => distances.setX(i * 2 + 1, start.distanceTo(end)));
  dashed.lines.geometry.setAttribute("lineDistance", distances);
  const probableCount = links.filter(edge => edge.confidence === "probable").length;
  const solid = coloredSegments(links.length - probableCount, 1);
  const probable = coloredSegments(probableCount, 0.42);
  group.add(solid.lines, probable.lines, dashed.lines);
  const edgeLines = new Map(links.map(edge => {
    const batch = edge.confidence === "probable" ? probable : solid;
    return [edge.id, { batch, offset: 2 * batch.used++, visible: true,
      from: nodes.get(edge.src_node_id)!.object.position, to: nodes.get(edge.dst_node_id)!.object.position }];
  }));

  const matrix = new Matrix4();
  const tint = new Color();
  let dirty = true;
  function invalidate() { dirty = true; }
  function sync() {
    if (!dirty) return;
    dirty = false;
    for (const { object, body, radius, index } of nodes.values()) {
      const scale = body.visible ? 0 : radius;
      instances.setMatrixAt(index, matrix.makeScale(scale, scale, scale).setPosition(object.position));
    }
    instances.instanceMatrix.needsUpdate = true;
    for (const { batch, offset, from, to, visible } of edgeLines.values()) {
      const end = visible ? to : from;
      batch.positions.setXYZ(offset, from.x, from.y, from.z);
      batch.positions.setXYZ(offset + 1, end.x, end.y, end.z);
    }
    for (let i = 0; i < stubs.length; i++) {
      const { origin, start, end } = stubs[i];
      dashed.positions.setXYZ(2*i, origin.x + start.x, origin.y + start.y, origin.z + start.z);
      dashed.positions.setXYZ(2*i+1, origin.x + end.x, origin.y + end.y, origin.z + end.z);
    }
    for (const batch of [solid, probable, dashed]) batch.positions.needsUpdate = true;
    // Three lazily rebuilds this bound on the next stub pick.
    dashed.lines.geometry.boundingSphere = null;
  }

  return {
    data: { nodes: graph.nodes.map(node => ({ ...node })), links },
    nodes, group, instances, stubLines: dashed.lines, stubs, solid, probable, sync, invalidate,
    nodeObject: (node: GraphNode) => nodes.get(node.id)!.object,
    paintNode(id: number, state: VisualNodeState, contextualColor?: string) {
      const node = nodes.get(id);
      if (!node) return;
      const { body, rim, color, index } = node;
      rim.visible = state === "FOCUSED";
      const activeColor = state === "ANALYZING" ? sceneColors.analyzing
        : state === "TESTING" ? sceneColors.testing
        : state === "CONFIRMED_DEFECT" ? sceneColors.defect
        : state === "VERIFIED_FIX" ? sceneColors.verified : undefined;
      if (body.visible !== Boolean(activeColor)) invalidate();
      body.visible = Boolean(activeColor);
      body.material.color.set(activeColor ?? contextualColor ?? color);
      body.material.emissive.set(activeColor ?? 0x000000);
      body.material.emissiveIntensity = activeColor ? 0.48 : 0;
      instances.setColorAt(index, body.material.color);
      instances.instanceColor!.needsUpdate = true;
    },
    paintEdge(edge: ResolvedEdge, color?: string, hide = false) {
      const line = edgeLines.get(edge.id)!;
      if (line.visible === hide) invalidate();
      line.visible = !hide;
      tint.set(color ?? (edge.kind === "calls" ? "#79abbe" : "#435a72"));
      const { colors } = line.batch;
      colors.setXYZ(line.offset, tint.r, tint.g, tint.b);
      colors.setXYZ(line.offset + 1, tint.r, tint.g, tint.b);
      colors.needsUpdate = true;
    },
    dispose() {
      instances.dispose();
      instances.material.dispose();
      sphere.dispose();
      rimMaterial.dispose();
      for (const { body } of nodes.values()) body.material.dispose();
      for (const { lines } of [solid, probable, dashed]) {
        lines.geometry.dispose();
        lines.material.dispose();
      }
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
