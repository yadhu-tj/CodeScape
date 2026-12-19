// Run against the production preview with Payflow as the latest snapshot.
import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";
import { withChrome } from "./chrome.mjs";

await withChrome(true, async ({ call, evaluate, poll, visible, exceptions }) => {
  await call("Page.navigate", { url: "http://127.0.0.1:5173" });
  await poll(() => visible(".scene canvas"), "graph");
  await delay(3000);
  // Pick a solid patch of lit pixels. This also catches an empty draw buffer
  // even if the invisible hit targets and file navigation still work.
  const { data } = await call("Page.captureScreenshot", { format: "png" });
  const point = await evaluate(`(async () => {
    const image = new Image();
    image.src = "data:image/png;base64,${data}";
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(image, 0, 0);
    const graph = document.querySelector(".scene canvas");
    const r = graph.getBoundingClientRect();
    const pixels = ctx.getImageData(0, 0, image.width, image.height).data;
    let best = 0, result;
    for (let y = Math.ceil(r.top)+60; y < r.bottom-60; y+=2) {
      for (let x = Math.ceil(r.left)+40; x < r.right-40; x+=2) {
        const index = 4*(x+y*image.width);
        if (pixels[index+1] < 95) continue;
        let score = 0;
        for (let i=-4; i<=4; i++) for (let j=-4; j<=4; j++)
          score += pixels[index + 4*(i+j*image.width)+1] > 95;
        if (score > best && document.elementFromPoint(x,y) === graph) {
          best = score;
          result = { x, y };
        }
      }
    }
    return best >= 30 && result;
  })()`);
  assert(point, "no lit node found");
  const mouse = type => call("Input.dispatchMouseEvent", { type, ...point,
    button: type === "mouseMoved" ? "none" : "left", clickCount: 1 });
  await mouse("mouseMoved");
  const label = await poll(() => evaluate('document.querySelector(".float-tooltip-kap")?.textContent'), "hover label");
  await mouse("mousePressed");
  await mouse("mouseReleased");
  await poll(async () => await evaluate('document.querySelector(".inspector-title h2")?.textContent') === label, "picked node");
  assert.deepEqual(exceptions, []);
  console.log("Canvas hover and click matched inspector", label);
}, true);
