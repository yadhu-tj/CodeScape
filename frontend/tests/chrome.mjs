import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { setTimeout as delay } from "node:timers/promises";

export async function withChrome(hardware, run, highPerformance = false) {
  const profile = await mkdtemp(join(tmpdir(), "codescape-phase7-"));
  const chrome = spawn(process.env.CHROME_PATH ?? "C:/Program Files/Google/Chrome/Application/chrome.exe", [
    "--headless=new", "--remote-debugging-port=0", "--window-size=1440,900", "--disable-background-networking",
    ...(highPerformance ? ["--force-high-performance-gpu"] : []),
    ...(hardware ? ["--enable-gpu", "--use-angle=d3d11"] : ["--enable-unsafe-swiftshader", "--use-angle=swiftshader"]),
    `--user-data-dir=${profile}`, "about:blank",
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
        const timer = setTimeout(() => {
          requests.delete(requestId);
          reject(new Error("Chrome did not respond to " + method));
        }, 60000);
        requests.set(requestId, (message) => {
          clearTimeout(timer);
          if (message.error) reject(new Error(message.error.message));
          else done(message.result);
        });
        ws.send(JSON.stringify({ id: requestId, method, params }));
      });
    }
    async function evaluate(expression) {
      const result = await call("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? "Evaluation failed");
      return result.result.value;
    }
    const visible = async (selector) => await evaluate(`Boolean(document.querySelector(${JSON.stringify(selector)}))`);
    const hasText = (term) => evaluate(`document.body?.innerText.includes(${JSON.stringify(term)})`);
    const waitText = (term) => poll(() => hasText(term), term);
    const clickText = (label) => evaluate(`[...document.querySelectorAll("button")].find(b => b.textContent.trim() === ${JSON.stringify(label)}).click()`);
    await call("Page.enable");
    await call("Runtime.enable");
    await call("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await run({ call, evaluate, poll, visible, waitText, clickText, hasText, exceptions });
  } finally {
    ws?.close();
    if (chrome.exitCode === null && chrome.signalCode === null) {
      const exited = new Promise(resolve => chrome.once("exit", resolve));
      chrome.kill();
      await exited;
    }
    await rm(profile, { recursive: true, force: true, maxRetries: 10 });
  }
}
