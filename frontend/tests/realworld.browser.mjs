import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";
import { withChrome } from "./chrome.mjs";

const origin = "http://127.0.0.1:5173";
async function get(path) {
  const res = await fetch(origin + "/api/v1" + path);
  assert(res.ok, path + " " + res.status);
  return (await res.json()).data;
}
assert.equal((await get("/health")).demo_mode, false);

// Compare server traversal with shortest reverse distances in the exported graph.
async function checkImpact(graph, target) {
  const depths = new Map([[target.id, 0]]);
  for (let d = 1; d <= 6; d++) {
    for (const e of graph.edges) {
      if (e.kind === "calls" && depths.get(e.dst_node_id) === d - 1 && !depths.has(e.src_node_id))
        depths.set(e.src_node_id, d);
    }
  }
  depths.delete(target.id);
  const impact = await get("/nodes/" + target.id + "/blast-radius");
  const actual = new Map();
  for (const group of [impact.impacted_nodes_by_depth, impact.impacted_test_callers_by_depth])
    for (const [d, nodes] of Object.entries(group))
      for (const n of nodes) actual.set(n.id, Number(d));
  assert.deepEqual(actual, depths);
  return actual.size;
}

const renderers = {
  gtx: /NVIDIA GeForce GTX 1650\b/i,
  radeon: /AMD Radeon/i,
  software: /SwiftShader/i,
  hardware: /Radeon|NVIDIA|Intel/i,
};

async function benchmark(spec, mode) {
  const [project, revision] = spec.split("@");
  assert(Object.hasOwn(renderers, mode));
  const source = "https://github.com/" + project;
  const before = await get("/repos");
  await withChrome(mode !== "software", async ({ call, evaluate, poll, waitText, clickText, exceptions }) => {
    await call("Page.navigate", { url: origin });
    await waitText("Import GitHub");
    await poll(() => evaluate('[...document.querySelectorAll("button")].some(b => b.textContent.trim() === "Import GitHub" && !b.disabled)'), "ready");
    let repo;
    let start = Date.now();
    if (revision) {
      assert.match(revision, /^[0-9a-f]{8,40}$/);
      repo = before.findLast(r => r.source_url === source && r.commit_sha?.startsWith(revision));
      assert(repo, "Missing stored revision " + spec);
      await evaluate(`{
        const selector = document.querySelector("#repository");
        selector.value = "${repo.id}";
        selector.dispatchEvent(new Event("change", { bubbles: true }));
      }`);
    } else {
      await clickText("Import GitHub");
      await evaluate('document.querySelector("#git-source").value = ' + JSON.stringify(source));
      // Interrupt the request before it reaches the API. Retry from the same dialog.
      await call("Network.enable");
      await call("Network.setBlockedURLs", { urls: ["*/api/v1/repos"] });
      await clickText("Import repository");
      await waitText("CodeScape API is unavailable.");
      assert.equal(await evaluate('document.querySelector("#git-source").value'), source);
      await call("Network.setBlockedURLs", { urls: [] });
      start = Date.now();
      await clickText("Import repository");
      await poll(async () => {
        const error = await evaluate('document.querySelector(".git-import [role=alert]")?.textContent');
        if (error) throw new Error(error);
        return evaluate('!document.querySelector(".git-import").open');
      }, "import", 90000);
      repo = (await get("/repos")).at(-1);
      assert.equal(repo.source_url, source);
      assert(!before.some(r => r.id === repo.id));
    }
    await poll(() => evaluate('document.querySelector("#repository").value === "' + repo.id + '" && !!document.querySelector(".scene canvas")'), "new canvas", 60000);
    const ms = Date.now() - start;
    const graph = await get("/repos/" + repo.id + "/graph");
    const readRenderer = () => evaluate(`(() => {
      const gl=document.querySelector(".scene canvas").getContext("webgl2");
      return gl.getParameter(gl.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL);
    })()`);
    const renderer = await readRenderer();
    console.log(mode, project, repo.commit_sha, graph.nodes.length, graph.edges.length, ms, renderer);
    assert.match(renderer, renderers[mode]);
    if (mode !== "software") assert.doesNotMatch(renderer, /SwiftShader|software|llvmpipe|Basic Render/i);
    const counts = new Map();
    for (const e of graph.edges) if (e.kind === "calls" && e.confidence === "confirmed")
      counts.set(e.dst_node_id, (counts.get(e.dst_node_id) ?? 0) + 1);
    const targets = graph.nodes.filter(n => n.kind === "function" && !/test/.test(n.file_path) &&
      counts.has(n.id) && graph.nodes.filter(m => m.qualified_name === n.qualified_name).length === 1)
      .sort((a,b) => counts.get(b.id) - counts.get(a.id)).slice(0,3);
    assert.equal(targets.length, 3);
    const file = graph.nodes.find(n => n.kind === "file" && n.file_path === targets[0].file_path);
    assert(file);
    await evaluate(`{
      const filter = document.querySelector('.file-rail input[type=search]');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(filter, ${JSON.stringify(file.file_path)});
      filter.dispatchEvent(new Event("input", { bubbles: true }));
    }`);
    await evaluate(`[...document.querySelectorAll(".file-list summary")].find(s => s.title === ${JSON.stringify(file.file_path)}).click()`);
    await poll(() => evaluate('document.querySelector(".inspector-title h2")?.textContent === ' + JSON.stringify(file.qualified_name)), "file selection");
    await evaluate('document.querySelector("[aria-label=\'Reset camera framing\']").click()');
    for (const target of targets) {
      const name = JSON.stringify(target.qualified_name);
      await evaluate(`{
        const field = document.querySelector("#search-query");
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(field, ${name});
        field.dispatchEvent(new Event("input", { bubbles: true }));
      }`);
      await clickText("Search");
      await poll(() => evaluate('document.querySelector(".inspector-title h2")?.textContent === ' + name), "search " + name);
      await evaluate('document.querySelector(".search-results-heading button").click()');
      console.log(target.qualified_name, await checkImpact(graph,target));
    }
    await clickText("Simulate blast radius");
    await waitText("Clear blast radius");
    await delay(2500);
    const profile = process.env.BENCH_PROFILE === "1" && process.env.BENCH_PHASES !== "1";
    if (profile) {
      await call("Profiler.enable");
      await call("Profiler.start");
      await evaluate(`{
        const gl = document.querySelector(".scene canvas").getContext("webgl2");
        const timer = gl.getExtension("EXT_disjoint_timer_query_webgl2");
        window.draws = 0;
        window.gpuMs = [];
        for (const key of ["drawArrays","drawElements","drawElementsInstanced","drawArraysInstanced"]) {
          const draw = gl[key].bind(gl);
          gl[key] = (...args) => { window.draws++; draw(...args); };
        }
        if (timer) requestAnimationFrame(function sample() {
          const q = gl.createQuery();
          gl.beginQuery(timer.TIME_ELAPSED_EXT, q);
          requestAnimationFrame(() => {
            gl.endQuery(timer.TIME_ELAPSED_EXT);
            function read() {
              if (!gl.getQueryParameter(q, gl.QUERY_RESULT_AVAILABLE)) return requestAnimationFrame(read);
              if (!gl.getParameter(timer.GPU_DISJOINT_EXT)) window.gpuMs.push(gl.getQueryParameter(q, gl.QUERY_RESULT) / 1e6);
              gl.deleteQuery(q);
              requestAnimationFrame(sample);
            }
            requestAnimationFrame(read);
          });
        });
      }`);
    }
    const [x,y] = await evaluate(`(() => {const r=document.querySelector(".scene canvas").getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
    if (process.env.BENCH_PHASES === "1") {
      // Use actual DragControls state. A center press can hit either a node or empty space.
      const sample = (name, values) => {
        assert(values.length > 0, name);
        values.sort((a,b) => a-b);
        const total = values.reduce((a,b) => a+b, 0);
        console.log(name, "fps/p95/max/>50ms", (1000*values.length/total).toFixed(1),
          values[Math.ceil(values.length*.95)-1].toFixed(1), values.at(-1).toFixed(1),
          values.filter(ms => ms > 50).length);
      };
      for (const kind of ["orbit", "node", "node", "node"]) {
        const mouse = (type, dx, dy, pressed) => call("Input.dispatchMouseEvent", {
          type, x:x+dx, y:y+dy, button:pressed || type==="mouseReleased" ? "left" : "none",
          buttons:pressed ? 1 : 0, clickCount:1,
        });
        const offsets = kind === "orbit" ? [[-150,-220],[150,210],[150,-180]] :
          Array.from({length:169}, (_,i) => [((i+6)%13-6)*23, (Math.floor(i/13+6)%13-6)*23]);
        let start;
        for (const [dx,dy] of offsets) {
          await mouse("mouseMoved",dx,dy,false);
          await delay(90);
          if (await evaluate('Boolean(document.querySelector(".scene .float-tooltip-kap")?.textContent)') === (kind === "node")) {
            start = [dx,dy];
            break;
          }
        }
        assert(start, "no target for " + kind);
        const [dx,dy] = start;
        await evaluate(`{
          window.intervals = [];
          let last = performance.now();
          window.handle = requestAnimationFrame(function frame() {
            const now = performance.now();
            window.intervals.push(now-last);
            last = now;
            window.handle = requestAnimationFrame(frame);
          });
        }`);
        await mouse("mousePressed",dx,dy,true);
        assert.equal(await evaluate('Boolean(document.querySelector(".scene canvas.grabbable"))'), kind === "node", kind);
        const begin = performance.now();
        while (performance.now()-begin < 1500) {
          await mouse("mouseMoved",dx+45*Math.sin((performance.now()-begin)*Math.PI/750),dy,true);
          await delay(16);
        }
        await mouse("mouseMoved",dx+8,dy,true);
        sample(kind, await evaluate("window.intervals.splice(0)"));
        await mouse("mouseReleased",dx+8,dy,false);
        await delay(2500);
        sample(kind + "-release", await evaluate("cancelAnimationFrame(window.handle);window.intervals"));
        assert.equal(await readRenderer(),renderer);
      }
      assert.deepEqual(exceptions,[]);
      return;
    }
    for (let run=0; run<3; run++) {
      await evaluate(`{
        const frames = window.framesMs = [];
        window.draws = 0;
        let previous;
        window.frameId = requestAnimationFrame(function sample(now) {
          if (previous !== undefined) frames.push(now - previous);
          previous = now;
          window.frameId = requestAnimationFrame(sample);
        });
      }`);
      const mouse = (type,offset) => call("Input.dispatchMouseEvent",{type,x:x+offset,y,button:"left",buttons:type==="mouseReleased"?0:1,clickCount:1});
      await mouse("mousePressed",0);
      const begin=performance.now();
      while (performance.now()-begin<4000) {
        await mouse("mouseMoved",Math.sin((performance.now()-begin)*Math.PI/1000)*80);
        await delay(16);
      }
      await mouse("mouseReleased",0);
      const frames=await evaluate("cancelAnimationFrame(window.frameId);window.framesMs");
      assert(frames.length > 0);
      const duration = frames.reduce((a,b) => a+b, 0);
      assert(Math.abs(duration - (performance.now() - begin)) < 1000, "Invalid frame sampling window");
      frames.sort((a,b)=>a-b);
      assert.equal(await readRenderer(), renderer);
      if (profile) console.log("draws/frame", Math.round(await evaluate("window.draws") / frames.length));
      console.log(mode, project, run+1, frames.length, (1000*frames.length/duration).toFixed(2),
        frames[Math.ceil(frames.length*.95)-1].toFixed(2));
    }
    if (profile) {
      const { profile: cpu } = await call("Profiler.stop");
      console.log("GPU interval ms", await evaluate("window.gpuMs.sort((a,b)=>a-b)[Math.floor(window.gpuMs.length/2)] ?? 'unavailable'"));
      console.log("CPU self samples", cpu.nodes.sort((a,b) => b.hitCount-a.hitCount).slice(0,12)
        .map(n => [n.callFrame.functionName, n.callFrame.columnNumber, n.hitCount]));
    }
    assert.deepEqual(exceptions,[]);
  }, mode === "gtx");
}
const projects = process.argv.slice(2);
assert(projects.length > 0, "Provide GitHub owner/repository pairs");
const modes = (process.env.BENCH_RENDERERS ?? "hardware").split(",");
for (const project of projects) {
  for (const mode of modes) {
    try { await benchmark(project, mode); }
    catch (error) { console.error(mode, project, error.message.slice(0,250)); process.exitCode=1; }
  }
  modes.push(modes.shift());
}
