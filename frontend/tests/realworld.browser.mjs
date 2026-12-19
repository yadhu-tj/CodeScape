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
    const [x,y] = await evaluate(`(() => {const r=document.querySelector(".scene canvas").getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
    for (let run=0; run<3; run++) {
      await evaluate(`{
        const frames = window.framesMs = [];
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
      console.log(mode, project, run+1, frames.length, (1000*frames.length/duration).toFixed(2),
        frames[Math.ceil(frames.length*.95)-1].toFixed(2));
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
