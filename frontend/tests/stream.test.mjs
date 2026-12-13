import test from "node:test";
import assert from "node:assert/strict";
import { streamRun } from "../src/services/ws.ts";

test("stream resumes at the last sequence and bounds unsuccessful retries", t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  let socket;
  globalThis.window = { location: { href: "http://localhost/" } };
  globalThis.WebSocket = class {
    constructor(url) { socket = this; this.cursor = url.searchParams.get("after_seq"); }
    close() { this.onclose({code: 1000}); }
  };
  t.after(() => { delete globalThis.window; delete globalThis.WebSocket; });
  const states = [], events = [];
  const open = () => streamRun("/stream", 7, e => events.push(e.seq), state => states.push(state));
  const stop = open();
  const data = JSON.stringify({run_id: 7, seq: 1, event: "container_log", ts: "now", payload: {}});
  socket.onmessage({data});
  socket.close();
  t.mock.timers.tick(500);
  assert.equal(socket.cursor, "1");
  socket.onmessage({data});
  assert.deepEqual(events, [1]);
  for (const delay of [1000, 2000, 4000]) {
    socket.close();
    t.mock.timers.tick(delay);
  }
  socket.close();
  assert.equal(states.at(-1), "disconnected");
  stop();
  const cancel = open();
  socket.onclose({code: 1008});
  assert.equal(states.at(-1), "disconnected");
  cancel();
});
