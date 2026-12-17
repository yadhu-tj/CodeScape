interface RunEvent {
  run_id: number;
  seq: number;
  event: string;
  ts: string;
  payload: Record<string, unknown>;
}

export type StreamStatus = "connecting" | "live" | "reconnecting" | "disconnected";

function parseEvent(raw: unknown, runId: number, cursor: number): RunEvent | null {
  if (typeof raw !== "string") return null;
  try {
    const value: Partial<RunEvent> | null = JSON.parse(raw);
    if (value?.run_id !== runId || typeof value.seq !== "number" ||
      !Number.isSafeInteger(value.seq) || value.seq <= cursor || typeof value.event !== "string" ||
      typeof value.ts !== "string" || !value.payload || typeof value.payload !== "object" ||
      Array.isArray(value.payload)) return null;
    return value as RunEvent;
  } catch {
    return null;
  }
}

export function streamRun(
  endpoint: string, runId: number, onEvent: (event: RunEvent) => void, onStatus: (status: StreamStatus) => void,
  afterSeq = 0,
) {
  const url = new URL(endpoint, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  let cursor = afterSeq;
  let attempts = 0;
  let timer: ReturnType<typeof setTimeout>;
  let socket: WebSocket;
  let disposed = false;

  function reconnect(event?: CloseEvent) {
    if (disposed) return;
    if (event?.code === 1008 || attempts >= 4) {
      disposed = true;
      onStatus("disconnected");
      return;
    }
    onStatus("reconnecting");
    timer = setTimeout(connect, 500 * 2 ** attempts++);
  }

  function connect() {
    url.searchParams.set("after_seq", String(cursor));
    try {
      socket = new WebSocket(url);
    } catch {
      reconnect();
      return;
    }
    socket.onopen = () => {
      if (!disposed) onStatus("live");
    };
    socket.onmessage = ({ data }) => {
      if (disposed) return;
      const event = parseEvent(data, runId, cursor);
      if (!event) return;
      cursor = event.seq;
      attempts = 0;
      onEvent(event);
    };
    socket.onclose = reconnect;
  }

  onStatus("connecting");
  connect();
  return () => {
    disposed = true;
    clearTimeout(timer);
    socket?.close();
  };
}
