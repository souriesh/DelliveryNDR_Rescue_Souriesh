"use client";

import { useCallback, useEffect, useState } from "react";
import { request } from "@/lib/api";

type State<T> = { path: string; data: T | null; failed: boolean };

/** Load a path, and again whenever refreshKey changes. Keeps the last data while loading. */
export function useApi<T>(path: string, refreshKey: unknown) {
  const [state, setState] = useState<State<T> | null>(null);

  useEffect(() => {
    const abort = new AbortController();
    request<T>(path, { signal: abort.signal })
      .then((data) => setState({ path, data, failed: false }))
      .catch(() => {
        if (!abort.signal.aborted) setState((old) => ({ path, data: old?.data ?? null, failed: true }));
      });
    return () => abort.abort();
  }, [path, refreshKey]);

  return { data: state?.data ?? null, failed: state?.failed ?? false, loading: state?.path !== path };
}

/** The same, again every few seconds while the page is visible. Call reload after a change. */
export function useLive<T>(path: string, everyMs: number) {
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((old) => old + 1), []);
  useEffect(() => {
    const timer = setInterval(() => !document.hidden && reload(), everyMs);
    return () => clearInterval(timer);
  }, [everyMs, reload]);
  return { ...useApi<T>(path, tick), reload };
}
