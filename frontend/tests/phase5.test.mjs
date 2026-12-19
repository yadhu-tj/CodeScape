import assert from "node:assert/strict";
import { test } from "node:test";
import { Color, Raycaster, Vector3 } from "three";

import { cameraStandoff, createCameraFlight, createSceneObjects, layoutTicks } from "../src/components/Canvas/sceneObjects.ts";
import { createHudStore } from "../src/store/useHudStore.ts";

test("dense graphs never restart live layout on drag release", () => {
  assert.deepEqual([0, 299, 300, 999, 1000, 3201].map(layoutTicks),
    [Infinity, Infinity, 45, 45, 0, 0]);
});

const repo = { id: 1, name: "fixture", source_sha256: null };
const summary = { node_count: 2, edge_count: 3, calls_by_confidence: { unresolved: 1 } };

test("camera standoff uses the fallback axis both at and within epsilon of the target", () => {
  const target = new Vector3(1, 2, 3);
  assert.deepEqual(cameraStandoff(target, target).toArray(), [1, 2, 43]);
  assert.deepEqual(cameraStandoff(new Vector3(1.00001, 2, 3), target).toArray(), [1, 2, 43]);
  assert.deepEqual(cameraStandoff(new Vector3(61, 2, 3), target).toArray(), [41, 2, 3]);
  assert.deepEqual(cameraStandoff(target, target, 72).toArray(), [1, 2, 75]);
});

test("a new camera flight starts from the current position and can be interrupted", () => {
  const position = new Vector3(0, 0, 100);
  const lookAt = new Vector3();
  const flight = createCameraFlight(position, () => lookAt);
  flight.start(new Vector3(), 0);
  flight.tick(600, false);
  assert.deepEqual(position.toArray(), [0, 0, 70]);
  const target = new Vector3(20, 30, 40);
  flight.start(target, 600);
  flight.tick(600, false);
  assert.deepEqual(position.toArray(), [0, 0, 70]);
  flight.tick(1800, false);
  assert.ok(Math.abs(position.distanceTo(target) - 40) < 1e-8);
  assert.deepEqual(lookAt.toArray(), target.toArray());
  const previous = position.toArray();
  flight.start(new Vector3(), 1800);
  flight.cancel();
  flight.tick(2400, false);
  assert.deepEqual(position.toArray(), previous);
});

test("selection follows settling nodes and uses the current controls target after reset", () => {
  const camera = new Vector3(0, 0, 100);
  let target = new Vector3();
  const flight = createCameraFlight(camera, () => target);
  target = new Vector3(5, 5, 5);
  const node = new Vector3(10, 20, 30);
  flight.start(node, 0);
  node.x += 10;
  flight.tick(1200, false);
  assert.deepEqual(target, node);
  node.y += 2;
  flight.tick(1300, false);
  assert.deepEqual(target, node);
  assert.ok(Math.abs(camera.distanceTo(node) - 40) < 1e-8);
  flight.cancel();
  node.y += 3;
  flight.tick(1400, false);
  assert.notDeepEqual(target, node);
});

test("batched node and stub hits map to source objects after layout changes", () => {
  const graph = createSceneObjects({
    nodes: [1, 2].map(id => ({ id, complexity: 1, file_path: id + ".py" })),
    edges: [1, 2].map(id => ({ id, src_node_id: id, dst_node_id: null, kind: "calls", confidence: "unresolved" })),
  });
  try {
    const second = graph.nodes.get(2);
    second.object.position.x = 50;
    second.object.updateMatrixWorld();
    graph.sync();
    const ray = new Raycaster(new Vector3(50, 0, 20), new Vector3(0, 0, -1));
    assert.equal(ray.intersectObject(second.object)[0].object, second.body);
    const { origin, start, end } = graph.stubs[1];
    const middle = start.clone().lerp(end, 0.5).add(origin);
    ray.ray.origin.copy(middle).z += 20;
    const hit = ray.intersectObject(graph.stubLines)[0];
    assert.equal(graph.stubs[hit.index / 2].edge.src_node_id, 2);
    graph.paintNode(2, "IDLE", "#ffba73");
    const color = new Color();
    graph.instances.getColorAt(1, color);
    assert.equal(color.getHexString(), "ffba73");
    graph.paintNode(2, "TESTING");
    graph.sync();
    assert.equal(second.body.visible, true);
    assert.equal(graph.instances.instanceMatrix.array[16], 0);
    graph.paintNode(2, "IDLE");
    graph.sync();
    assert.equal(second.body.visible, false);
    assert.ok(graph.instances.instanceMatrix.array[16] > 0);
  } finally {
    graph.dispose();
  }
});

test("geometry is shared and unresolved calls never enter the force graph", () => {
  const nodes = [
    { id: 1, complexity: 1, file_path: "one.py" },
    { id: 2, complexity: 8, file_path: "two.py" },
  ];
  const edges = [
    { id: 1, src_node_id: 1, dst_node_id: 2, kind: "calls", confidence: "confirmed" },
    { id: 2, src_node_id: 2, dst_node_id: 1, kind: "calls", confidence: "probable" },
    { id: 3, src_node_id: 1, dst_node_id: null, kind: "calls", confidence: "unresolved" },
  ];
  const objects = createSceneObjects({ repo, nodes, edges, summary });
  try {
    const first = objects.nodes.get(1);
    const second = objects.nodes.get(2);
    assert.equal(first.body.geometry, second.body.geometry);
    assert.equal(first.body.geometry.parameters.widthSegments, 16);
    assert.equal(second.radius, first.radius * 2);
    assert.notEqual(objects.data.nodes[0], nodes[0]);
    assert.deepEqual(objects.data.links.map(({ id, target }) => [id, target]), [[1, 2], [2, 1]]);
    assert.equal(objects.stubs.length, 1);
    assert.equal(objects.stubLines.material.isLineDashedMaterial, true);
    for (const edge of objects.data.links) objects.paintEdge(edge);
    assert.equal(objects.solid.lines.material.opacity, 1);
    assert.ok(objects.probable.lines.material.opacity < 1);
    first.object.position.set(1, 2, 3);
    second.object.position.set(7, 8, 9);
    objects.sync();
    assert.deepEqual([...objects.solid.positions.array], [1, 2, 3, 7, 8, 9]);
    assert.deepEqual([...objects.probable.positions.array], [7, 8, 9, 1, 2, 3]);
    assert.equal(objects.group.children.length, 4);
    const version = objects.instances.instanceMatrix.version;
    objects.sync();
    assert.equal(objects.instances.instanceMatrix.version, version);
    const stub = objects.stubLines.geometry.getAttribute("position");
    const start = stub.getX(0);
    first.object.position.x += 5;
    objects.invalidate();
    objects.paintEdge(objects.data.links[0], undefined, true);
    objects.sync();
    assert.deepEqual([...objects.solid.positions.array], [6, 2, 3, 6, 2, 3]);
    assert.ok(Math.abs(stub.getX(0) - start - 5) < 1e-5);
    assert.equal(objects.instances.instanceMatrix.array[12], 6);
    objects.paintNode(1, "FOCUSED");
    assert.equal(first.rim.visible, true);
    assert.equal(first.rim.scale.x, first.radius * 1.25);
    objects.paintNode(1, "VERIFIED_FIX");
    assert.equal(first.rim.visible, false);
    assert.equal(first.body.material.emissive.getHexString(), "61e6a6");
  } finally {
    objects.dispose();
  }
});

test("HUD batches logs every 100 ms and discards pending logs on a node change", (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const store = createHudStore(repo, summary);
  const flights = [];
  store.canvasControllerRef.current = { flyToNode: (id) => flights.push(id) };
  store.selectNode(1);
  store.selectNode(1, 7);
  assert.deepEqual(flights, [1, 1]);
  assert.equal(store.getState().sourceLine, 7);
  store.appendLogLines(["one"]);
  context.mock.timers.tick(45);
  store.appendLogLines(["two"]);
  context.mock.timers.tick(54);
  assert.deepEqual(store.getState().logLines, []);
  context.mock.timers.tick(1);
  assert.deepEqual(store.getState().logLines, ["one", "two"]);
  store.appendLogLines(["previous node"]);
  store.selectNode(2);
  context.mock.timers.tick(100);
  assert.deepEqual(store.getState().logLines, []);
  assert.equal(store.getState().sourceLine, null);
  store.dispose();
});
