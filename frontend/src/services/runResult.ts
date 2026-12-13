import type { ChaosRunReport } from "../types/codescape";

export async function waitForRunResult(
  runId: number,
  signal: AbortSignal,
  readRun: (runId: number, signal: AbortSignal) => Promise<ChaosRunReport>,
  canRetry: (error: unknown) => boolean,
  setReconnecting: (reconnecting: boolean) => void,
): Promise<ChaosRunReport> {
  let delay = 500;
  while (true) {
    await new Promise((resolve) => setTimeout(resolve, delay));
    signal.throwIfAborted();
    try {
      const result = await readRun(runId, signal);
      signal.throwIfAborted();
      setReconnecting(false);
      if (result.status !== "queued" && result.status !== "running") return result;
      delay = 500;
    } catch (error) {
      signal.throwIfAborted();
      if (!canRetry(error)) throw error;
      setReconnecting(true);
      delay = Math.min(delay * 2, 4000);
    }
  }
}
