import { useEffect, useState } from "react";
import axios from "axios";
import type { AxiosRequestConfig } from "axios";

const base = import.meta.env.VITE_API_BASE_URL ?? "";

export class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
  }
}

export async function api<T>(
  path: string, options?: Pick<AxiosRequestConfig, "method" | "data" | "signal">,
): Promise<T> {
  try {
    const { data, status, headers } = await axios.request<{
      success: boolean; data: T; message: string;
    }>({ ...options, url: apiUrl(path), validateStatus: () => true });
    if (!String(headers["content-type"]).includes("application/json") || !data) {
      throw new ApiError("CodeScape API is unavailable.", status);
    }
    if (status >= 400 || !data.success) throw new ApiError(data.message || "The request failed.", status);
    return data.data;
  } catch (error) {
    if (axios.isAxiosError(error) && !axios.isCancel(error)) {
      throw new ApiError("CodeScape API is unavailable.", error.response?.status);
    }
    throw error;
  }
}

export function apiUrl(path: string) {
  return base + "/api/v1" + path;
}

type Resource<T> = { data: T | null; error: string | null; loading: boolean };

export function useResource<T>(path: string | null, revision = 0): Resource<T> {
  const [result, setResult] = useState<(Resource<T> & { path: string; revision: number }) | null>(null);
  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    api<T>(path, { signal: controller.signal }).then(
      (data) => {
        if (!controller.signal.aborted) {
          setResult({ path, revision, data, error: null, loading: false });
        }
      },
      (error: Error) => {
        if (!controller.signal.aborted) {
          setResult({ path, revision, data: null, error: error.message, loading: false });
        }
      },
    );
    return () => controller.abort();
  }, [path, revision]);
  if (result && result.path === path && result.revision === revision) return result;
  return { data: null, error: null, loading: path !== null };
}
