import { withChrome } from "./chrome.mjs";
import assert from "node:assert/strict";

// Use a disposable live server with at least one populated repository.
const origin = "http://127.0.0.1:5173";
await withChrome(false, async ({ call, evaluate, poll, visible, waitText, exceptions }) => {
  await call("Network.enable");
  await call("Page.navigate", { url: origin });
  await poll(() => visible(".scene canvas"), "initial graph", 45000);
  const original = await evaluate('document.querySelector("#repository").selectedOptions[0].textContent');
  // Simulate a replacement database with the same ID, name and changed hash.
  await call("Page.addScriptToEvaluateOnNewDocument", { source: `
    const open = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function(method, path, ...rest) {
      if (method === "GET" && path.endsWith("/api/v1/repos")) {
        this.addEventListener("readystatechange", () => {
          if (this.readyState !== 4 || this.status !== 200) return;
          const body = JSON.parse(this.responseText);
          for (const repo of body.data) repo.source_sha256 = "changed";
          Object.defineProperty(this, "responseText", { value: JSON.stringify(body) });
        });
      }
      return open.call(this, method, path, ...rest);
    };
  ` });
  await call("Network.setBlockedURLs", { urls: ["*/graph"] });
  await call("Page.reload");
  await waitText("Could not load the workspace");
  assert.equal(await visible(".scene canvas"), false);
  // With the entire API offline the last good snapshot should remain available.
  await call("Network.setBlockedURLs", { urls: ["*/api/v1/*"] });
  await call("Page.reload");
  await waitText("Showing cached graph. The graph API could not refresh it.");
  await poll(() => visible(".scene canvas"), "offline graph", 45000);
  assert.equal(await evaluate('document.querySelector("#repository").selectedOptions[0].textContent'), original);
  assert.deepEqual(exceptions, []);
  console.log("Rejected stale graph and restored offline snapshot", original);
});
