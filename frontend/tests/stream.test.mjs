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
  // Verification on the same run resumes without replaying earlier logs.
  const verify = streamRun("/stream", 7, e => events.push(e.seq), () => {}, events.at(-1));
  assert.equal(socket.cursor, "1");
  socket.onmessage({data});
  socket.onmessage({data: data.replace('"seq":1', '"seq":2')});
  assert.deepEqual(events, [1, 2]);
  socket.close();
  verify();
  const previous = socket;
  t.mock.timers.tick(8000);
  assert.equal(socket, previous);
  // A later attempt on the same run ignores a duplicate, even after cancellation.
  const again = streamRun("/stream", 7, e => events.push(e.seq), () => {}, events.at(-1));
  assert.equal(socket.cursor, "2");
  socket.onmessage({data: data.replace('"seq":1', '"seq":2')});
  socket.onmessage({data: data.replace('"seq":1', '"seq":3')});
  again();
  socket.onmessage({data: data.replace('"seq":1', '"seq":4')});
  assert.deepEqual(events, [1, 2, 3]);
  const cancel = open();
  assert.equal(socket.cursor, "0");
  socket.onmessage({data: data.replace('"run_id":7', '"run_id":8')});
  assert.deepEqual(events, [1, 2, 3]);
  socket.onclose({code: 1008});
  assert.equal(states.at(-1), "disconnected");
  cancel();
});
