"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, type IngestionStatus, type Problem, request } from "@/lib/api";

const REFRESH_MS = 4000;

type Status = {
  status: IngestionStatus | null;
  problem: Problem | null;
  refresh: () => Promise<void>;
};

const StatusContext = createContext<Status | null>(null);

/** Keeps one live copy of the ingestion status for the whole app. */
export function StatusProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<IngestionStatus | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await request<IngestionStatus>("/ndrs/ingestion"));
      setProblem(null);
    } catch (error) {
      setProblem(error instanceof ApiError ? error.problem : "unknown");
    }
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    async function loop() {
      if (!document.hidden) await refresh();
      if (!stopped) timer = setTimeout(loop, REFRESH_MS);
    }
    void loop();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [refresh]);

  return <StatusContext value={{ status, problem, refresh }}>{children}</StatusContext>;
}

export function useStatus(): Status {
  const value = useContext(StatusContext);
  if (!value) throw new Error("useStatus must be used inside StatusProvider");
  return value;
}
