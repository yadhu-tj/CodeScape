// Run with a local production preview on 5173 and a disposable, seeded API.
import { createSceneObjects } from "../src/components/Canvas/sceneObjects.ts";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { join } from "node:path";
import { cpus, tmpdir } from "node:os";
import { setTimeout as delay } from "node:timers/promises";

const demo = process.argv.includes("--demo");
const origin = "http://127.0.0.1:" + (process.env.PREVIEW_PORT ?? "5173");
const get = async path => (await (await fetch(origin + "/api/v1" + path)).json()).data;
assert.equal((await get("/health")).demo_mode, demo);
const github = process.argv.includes("--github");
assert(!(github && demo), "GitHub import requires live mode");
const source = "https://github.com/yadhu-tj/payflow-core";
const previous = github ? await get("/repos") : [];
const profile = await mkdtemp(join(tmpdir(), "codescape-phase7-"));
const chrome = spawn(process.env.CHROME_PATH ?? "C:/Program Files/Google/Chrome/Application/chrome.exe", [
  "--headless=new", "--remote-debugging-port=0", "--window-size=1440,900", "--disable-background-networking",
  "--enable-unsafe-swiftshader", "--use-angle=swiftshader", `--user-data-dir=${profile}`, "about:blank",
], { windowsHide: true, stdio: "ignore" });
let ws;
async function poll(check, label, timeout = 15000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const value = await check();
    if (value) return value;
    await delay(80);
  }
  throw new Error(`Timed out checking ${label}`);
}
try {
  const port = await poll(async () => {
    try { return (await readFile(join(profile, "DevToolsActivePort"), "utf8")).split(/\r?\n/)[0]; }
    catch { return false; }
  }, "Chrome debugging port");
  const [page] = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).filter(({ type }) => type === "page");
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((done, reject) => {
    ws.addEventListener("open", done, { once: true });
    ws.addEventListener("error", reject, { once: true });
  });
  let id = 0;
  const requests = new Map();
  const exceptions = [];
  ws.addEventListener("message", ({ data }) => {
    const event = JSON.parse(data);
    if (event.method === "Runtime.exceptionThrown") {
      const detail = event.params.exceptionDetails;
      exceptions.push(detail.exception?.description ?? detail.text);
    }
    if (requests.has(event.id)) {
      requests.get(event.id)(event);
      requests.delete(event.id);
    }
  });
  function call(method, params = {}) {
    return new Promise((done, reject) => {
      const requestId = ++id;
      requests.set(requestId, (message) => message.error ? reject(message.error) : done(message.result));
      ws.send(JSON.stringify({ id: requestId, method, params }));
    });
  }
  async function evaluate(expression) {
    const result = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? "Evaluation failed");
    return result.result.value;
  }
  const visible = async (selector) => await evaluate(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
  const hasText = (term) => evaluate(`document.body.innerText.includes(${JSON.stringify(term)})`);
  const waitText = (term) => poll(() => hasText(term), term);
  const clickText = (label) => evaluate(`[...document.querySelectorAll("button")].find(b => b.textContent.trim() === ${JSON.stringify(label)}).click()`);
  await call("Page.enable");
  await call("Runtime.enable");
  await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await call("Page.addScriptToEvaluateOnNewDocument", { source: `

    window.framesMs = [];
    window.logsReceived = 0; window.verifyLines = []; window.completions = 0; window.seq = [];
    let last = null;
    const sample = now => {
      if (window.done) return;
      if (last !== null) window.framesMs.push(now - last);
      last = now;
      requestAnimationFrame(sample);
    };
    const Native = window.WebSocket;
    window.WebSocket = class extends Native {
      constructor(...args) {
        super(...args);
        this.addEventListener('message', ({data}) => {
          const {event,seq,payload} = JSON.parse(data);
          window.seq.push(seq);
          if (window.done && event === "container_log") window.verifyLines.push(payload.line);
          if (event === "patch_verification_completed") window.completions++;
          if (event === "container_log" && !window.logsReceived++) requestAnimationFrame(sample);
          if (event === "chaos_test_completed") window.done = true;
        });
      }
    };
  ` });
  if (demo) {
    // Exercise first-load failure and empty state before Chrome caches a graph.
    await call("Network.enable");
    await call("Network.setBlockedURLs", { urls: ["*/api/v1/repos"] });
    await call("Page.navigate", { url: origin });
    await waitText("Could not load the workspace");
    await call("Network.setBlockedURLs", { urls: [] });
    await call("Page.addScriptToEvaluateOnNewDocument", { source: `
      if (!sessionStorage.checkedEmpty) {
        sessionStorage.checkedEmpty = "1";
        const open = XMLHttpRequest.prototype.open;
        XMLHttpRequest.prototype.open = function(method, path, ...rest) {
          if (method === "GET" && path.endsWith("/api/v1/repos")) {
            const blob = new Blob([JSON.stringify({success:true,data:[]})],{type:"application/json"});
            path = URL.createObjectURL(blob);
          }
          return open.call(this,method,path,...rest);
        };
      }
    ` });
    await clickText("Retry connection");
    await waitText("Open a repository");
  }
  await call("Page.navigate", { url: origin });
  if (github) {
    await waitText("Import GitHub");
    await clickText("Import GitHub");
    await evaluate('document.querySelector("#git-source").value = "https://example.org/test/repo"');
    await clickText("Import repository");
    await waitText("Enter a public GitHub repository URL");
    await evaluate(`document.querySelector("#git-source").value = ${JSON.stringify(source)}`);
    await clickText("Import repository");
    await poll(() => evaluate('!document.querySelector(".git-import").open'), "GitHub import", 60000);
  }
  await poll(() => visible(".scene canvas"), "WebGL canvas");
  const repo = (await get("/repos")).at(-1);
  assert.equal(repo.name, "payflow-core");
  const graph = await get("/repos/" + repo.id + "/graph");
  const dispatcher = graph.nodes.find(n => n.qualified_name === "services.dispatcher.dispatch_event");
  assert(graph.edges.some(e => e.src_node_id === dispatcher.id && e.confidence === "unresolved" &&
    e.dst_node_id === null && e.raw_callee_expr === "handler(payload)"));
  const objects = createSceneObjects(graph);
  const stub = objects.stubs.find(({ edge }) => edge.src_node_id === dispatcher.id && edge.raw_callee_expr === "handler(payload)");
  assert(stub.line.material.isLineDashedMaterial && stub.line.geometry.getAttribute("lineDistance"));
  objects.dispose();
  if (github) {
    assert.equal(repo.source_url, source);
    assert.match(repo.commit_sha, /^[a-f0-9]{40}$/);
    assert(!previous.some(item => item.id === repo.id));
    assert.equal(graph.repo.source_sha256, "1f0148b81261f9703dc8982b86df5ce8309781f5bce3d2c9c019edb2ca514fe9");
    await poll(() => evaluate('document.querySelector("#repository").selectedOptions[0]?.textContent')
      .then(label => label?.includes("@" + repo.commit_sha.slice(0, 8) + " #" + repo.id)), "selected Git revision");
  }
  // Filename headers select their own file even with a symbol-only filter.
  const file = graph.nodes.find(n => n.kind === "file" && n.file_path === "services/auth.py");
  assert(file);
  await evaluate(`{
    const input = document.querySelector('input[aria-label="Filter files and symbols"]');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "verify_signature");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }`);
  await evaluate(`document.querySelector('[aria-label="Reset camera framing"]').click()`);
  await evaluate(`document.querySelector('summary[title="services/auth.py"]').click()`);
  await poll(() => evaluate("document.querySelector('.inspector-title h2')?.textContent")
    .then(name => name === file.qualified_name), "filtered file selection");
  await evaluate(`document.querySelector('[aria-label="Zoom out"]').click()`);
  await evaluate(`document.querySelector('summary[title="services/auth.py"]').click()`);
  await evaluate(`document.querySelector('.file-list button[title="services.auth.verify_signature"]').click()`);
  await poll(() => evaluate("document.querySelector('.inspector-title h2')?.textContent === 'services.auth.verify_signature'"), "symbol selection");
  await clickText("Calls");
  await waitText("Direct callers");
  await clickText("Source");
  for (const width of [390, 798, 1440]) {
    await call("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: false });
    await poll(() => evaluate("document.documentElement.scrollWidth <= innerWidth"), "fit viewport " + width);
  }
  assert.deepEqual(await evaluate(`[...document.querySelectorAll('button,input,select')].filter(el =>
    el.getClientRects().length && !el.innerText.trim() && !el.getAttribute('aria-label') && !el.labels?.length
  ).map(el => el.outerHTML.slice(0,100))`), []);
  const searchMode = await evaluate('document.querySelector(".search-controls select") !== null');
  assert(searchMode);
  await evaluate(`{
    const select = document.querySelector(".search-controls select");
    select.value = "replay";
    select.dispatchEvent(new Event("change", { bubbles: true }));
    const field = document.querySelector("#search-query");
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(field, "Where is webhook signature verification implemented?");
    field.dispatchEvent(new Event("input", { bubbles: true }));
  }`);
  const select = async () => {
    await clickText("Search");
    await poll(() => visible(".symbol-search li button"), "search result");
    await evaluate('document.querySelector(".symbol-search li button").click()');
    await waitText("Simulate blast radius");
    await delay(1200);
  };
  await select();
  await select();
  assert.equal(await evaluate('document.querySelector(".search-results-heading h3")?.textContent'), "Reviewed replay");
  await poll(() => visible(".inspector .monaco-editor"), "Monaco source");
  if (demo) {
    await evaluate(`{
      const field = document.querySelector("#search-query");
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(field, "verify_signature");
      field.dispatchEvent(new Event("input", { bubbles: true }));
    }`);
    await select();
    assert.equal(await evaluate('document.querySelector(".search-results-heading h3")?.textContent'), "Local text");
  }
  await evaluate(`document.querySelector('[aria-label="Dismiss results"]').click()`);
  await poll(async () => !await visible(".search-results-heading"), "dismiss search");
  await clickText("Simulate blast radius");
  await waitText("/api/v1/stripe");
  await clickText("Regression");
  await poll(() => visible('.inspector section[aria-label="Tests"]:not([hidden])'), "visible tests");
  await clickText(demo ? "Replay recorded regression" : "Run reviewed regression");
  await poll(() => evaluate("window.logsReceived > 0"), "first streamed log");
  const [x,y] = await evaluate(`(() => {
    const r = document.querySelector(".scene canvas").getBoundingClientRect();
    return [r.x + r.width / 2, r.y + r.height * .35];
  })()`);
  const mouse = (type, offset) => call("Input.dispatchMouseEvent", {
    type, x: x + offset, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1,
  });
  await mouse("mousePressed", 0);
  for (let step = 1; step <= 16; step++) {
    await mouse("mouseMoved", step * 5);
    await delay(24);
  }
  await mouse("mouseReleased", 80);
  // Three fresh containers may collectively exceed the default UI wait.
  await poll(() => hasText("CONFIRMED_DEFECT"), "confirmed regression", demo ? 15000 : 45000);
  await poll(() => evaluate("window.done"), "telemetry completion");
  await waitText("Function starts at services/auth.py:20");
  if (demo) await waitText("Traceback at services/auth.py:32");
  await clickText(demo ? "Open recorded patch" : "Prepare reviewed patch");
  await waitText("Patch review");
  await poll(() => visible(".diff-modal .monaco-editor"), "Monaco diff");
  await call("Emulation.setDeviceMetricsOverride", { width: 798, height: 850, deviceScaleFactor: 1, mobile: false });
  await poll(() => visible(".diff-modal .monaco-diff-editor:not(.side-by-side)"), "narrow inline diff");
  await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  const offlineVerification = !demo && process.argv.includes("--offline-verification");
  if (offlineVerification) {
    await evaluate('window.WebSocket = class { constructor() { throw new Error("Unavailable"); } }');
  } else if (!demo && process.argv.includes("--disconnect")) {
    await evaluate(`{
      const Native = window.WebSocket;
      window.WebSocket = class extends Native {
        constructor(...args) {
          super(...args);
          if (!window.interrupted) {
            window.interrupted = true;
            this.addEventListener("open", () => this.close());
          }
        }
      };
    }`);
  }
  await clickText(demo ? "Show recorded verification" : "Verify patch in sandbox");
  await waitText("11 tests passed");
  assert.equal(await evaluate("document.querySelector('.diff-modal a').textContent"), "Export .patch");
  assert(await evaluate(`(async () => {
    const response = await fetch(document.querySelector(".diff-modal a").href);
    return response.ok && await response.text() === document.querySelector(".patch-diff").textContent;
  })()`));
  if (offlineVerification) {
    await waitText("Verification logs may be incomplete");
  } else if (!demo) {
    if (process.argv.includes("--disconnect")) assert.equal(await evaluate("window.interrupted"), true);
    await poll(() => evaluate("window.completions === 1 && window.verifyLines.length > 0"), "verification events");
    await poll(() => evaluate(`document.querySelector('pre[aria-label="Verification logs"]')?.textContent === window.verifyLines.join("\\n")`), "verification log contents");
  }
  assert.equal(await evaluate("window.seq.every((seq,i) => seq === i+1)"), true);
  console.log(await evaluate("({events:window.seq.length,verificationLogs:window.verifyLines.length,completions:window.completions})"));
  const frames = await evaluate("window.framesMs");
  const logs = await evaluate("window.logsReceived");
  assert(logs > 0 && frames.length > 0);
  frames.sort((a,b) => a-b);
  const percentile = p => frames[Math.ceil(frames.length * p)-1];
  assert.deepEqual(exceptions, []);
  console.log(JSON.stringify({ demo, cpu: cpus()[0].model, browser: (await call("Browser.getVersion")).product,
    viewport: "1440x900", renderer: await evaluate(`(() => {
      const gl = document.querySelector(".scene canvas").getContext("webgl2");
      return gl.getParameter(gl.getExtension("WEBGL_debug_renderer_info").UNMASKED_RENDERER_WEBGL);
    })()`), nodes: graph.nodes.length, edges: graph.edges.length, logs, frames: frames.length,
    meanMs: frames.reduce((a,b) => a+b,0)/frames.length, medianMs: percentile(.5), p95Ms: percentile(.95) }));
} finally {
  ws?.close();
  chrome.kill();
  await rm(profile, { recursive: true, force: true, maxRetries: 5 });
}
