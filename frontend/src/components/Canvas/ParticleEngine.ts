import {
  BufferAttribute, BufferGeometry, DynamicDrawUsage, Group, Mesh, MeshBasicMaterial,
  Points, PointsMaterial, RingGeometry, type Camera, type Vector3,
} from "three";

export function createParticleEngine(linkCount: number) {
  const group = new Group();
  const ring = new Mesh(
    new RingGeometry(0.88, 1, 32),
    new MeshBasicMaterial({ color: "#ff5471", transparent: true, depthWrite: false }),
  );
  const geometry = new BufferGeometry();
  const positions = new BufferAttribute(new Float32Array(linkCount * 3), 3).setUsage(DynamicDrawUsage);
  geometry.setAttribute("position", positions);
  const particles = new Points(geometry, new PointsMaterial({
    color: "#ffba73", size: 1.5, transparent: true, opacity: 0.9, depthWrite: false,
  }));
  particles.frustumCulled = false;
  particles.visible = false;
  ring.visible = false;
  group.add(ring, particles);
  let waveStart = -Infinity;

  return {
    group,
    startShockwave() {
      waveStart = performance.now();
    },
    tick(
      now: number, camera: Camera, reducedMotion: boolean,
      defect: { position: Vector3; radius: number } | null,
      affected: readonly { id: number; src_node_id: number; dst_node_id: number }[],
      position: (id: number) => Vector3 | undefined,
    ) {
      const progress = Math.max(0, (now - waveStart) / 900);
      ring.visible = !reducedMotion && Boolean(defect) && progress < 1;
      if (ring.visible && defect) {
        ring.position.copy(defect.position);
        ring.quaternion.copy(camera.quaternion);
        ring.scale.setScalar(defect.radius * (1 + progress * 3));
        ring.material.opacity = (1 - progress) * 0.85;
      }
      let count = 0;
      if (!reducedMotion) {
        for (const edge of affected) {
          const caller = position(edge.src_node_id);
          const callee = position(edge.dst_node_id);
          if (!caller || !callee) continue;
          const t = (now / 1400 + (edge.id % 17) / 17) % 1;
          positions.setXYZ(count++,
            callee.x + (caller.x - callee.x) * t,
            callee.y + (caller.y - callee.y) * t,
            callee.z + (caller.z - callee.z) * t,
          );
        }
      }
      particles.visible = count > 0;
      if (count) {
        geometry.setDrawRange(0, count);
        positions.needsUpdate = true;
      }
    },
    dispose() {
      ring.geometry.dispose();
      ring.material.dispose();
      geometry.dispose();
      particles.material.dispose();
    },
  };
}
