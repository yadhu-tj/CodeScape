import assert from "node:assert/strict";
import { test } from "node:test";
import { waitForRunResult } from "../src/services/runResult.ts";
import { streamRun } from "../src/services/ws.ts";

test("the run stream resumes from its last accepted sequence and ignores duplicate replay", (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const sockets = [];
  context.mock.method(globalThis, "WebSocket", function (url) {
    const socket = { url: new URL(url), close() { this.onclose(); } };
    sockets.push(socket);
    return socket;
  });
  Object.defineProperty(globalThis, "window", {
    configurable: true, value: { location: { href: "https://localhost/" } },
  });
  context.after(() => delete globalThis.window);

  const received = [];
  const statuses = [];
  const stop = streamRun("/api/v1/runs/3/stream", 3,
    (event) => received.push(event.seq), (status) => statuses.push(status));
  context.after(stop);

  const message = (seq, run_id = 3) => ({
    data: JSON.stringify({ run_id, seq, event: "container_log", ts: "2026-12-07T00:00:00Z", payload: { line: "queued" } }),
  });

  assert.equal(sockets[0].url.protocol, "wss:");
  assert.equal(sockets[0].url.searchParams.get("after_seq"), "0");
  sockets[0].onopen();
  sockets[0].onmessage(message(1));
  sockets[0].onmessage(message(9, 4));
  sockets[0].onmessage({ data: '{"run_id":3,"seq":9}' });
  sockets[0].close();
  context.mock.timers.tick(500);

  assert.equal(sockets[1].url.searchParams.get("after_seq"), "1");
  sockets[1].onopen();
  sockets[1].onmessage(message(1));
  sockets[1].onmessage(message(2));
  stop();
  sockets[1].onmessage(message(3));
  context.mock.timers.tick(8000);
  assert.equal(sockets.length, 2);
  assert.deepEqual(received, [1, 2]);
  assert.deepEqual(statuses, ["connecting", "live", "reconnecting", "live"]);
});

test("status polling recovers the final report for the same run after disconnect", async (context) => {
  context.mock.timers.enable({ apis: ["setTimeout"] });
  const offline = new Error("Offline");
  const terminalReport = { id: 3, status: "completed", classification: "PASSED", patch: null };
  const responses = [{ id: 3, status: "running" }, offline, offline, terminalReport];
  const reads = [];
  const reconnecting = [];
  const signal = new AbortController().signal;
  const pending = waitForRunResult(3, signal, async (id, requestSignal) => {
    reads.push(id);
    assert.equal(requestSignal, signal);
    const response = responses.shift();
    if (response === offline) throw offline;
    return response;
  }, (error) => error === offline, (status) => reconnecting.push(status));
  for (const delay of [500, 500, 1000, 2000]) {
    context.mock.timers.tick(delay);
    await Promise.resolve();
    await Promise.resolve();
  }
  assert.equal(await pending, terminalReport);
  assert.deepEqual(reads, [3, 3, 3, 3]);
  assert.deepEqual(reconnecting, [false, true, true, false]);
});
