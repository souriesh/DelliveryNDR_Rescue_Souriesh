"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, type IngestionStatus, type Problem, request } from "@/lib/api";
import { listen, onNews, tellScreens, type Topic } from "@/lib/live";

const RETRY_MS = 5000;

type Status = {
  status: IngestionStatus | null;
  problem: Problem | null;
  refresh: () => Promise<void>;
  /** The newest run when someone pressed the button, or null. */
  askedAfter: number | null;
  setAskedAfter: (run: number | null) => void;
};

const StatusContext = createContext<Status | null>(null);

/** Keeps one copy of the ingestion status for the whole app. */
export function StatusProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<IngestionStatus | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [askedAfter, setAskedAfter] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await request<IngestionStatus>("/ndrs/ingestion"));
      setProblem(null);
    } catch (error) {
      setProblem(error instanceof ApiError ? error.problem : "unknown");
    }
  }, []);

  // The only connection of the staff screens. It says what changed, and nothing is asked in between.
  useEffect(
    () =>
      listen("/operations/live", {}, {
        onOpen: () => tellScreens(["chats", "ingestion"]), // something may have changed before this
        onData: (data) => tellScreens(JSON.parse(data) as Topic[]),
        onProblem: () => void refresh(), // finds out what is wrong
      }),
    [refresh],
  );
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set after the reply
    void refresh();
  }, [refresh]);
  useEffect(() => onNews("ingestion", () => void refresh()), [refresh]);

  // Only while something is wrong: try again, and reload every screen once it works.
  useEffect(() => {
    if (!problem) return;
    const timer = setInterval(() => !document.hidden && void refresh(), RETRY_MS);
    return () => {
      clearInterval(timer);
      tellScreens(["chats", "ingestion"]);
    };
  }, [problem, refresh]);

  return (
    <StatusContext value={{ status, problem, refresh, askedAfter, setAskedAfter }}>{children}</StatusContext>
  );
}

export function useStatus(): Status {
  const value = useContext(StatusContext);
  if (!value) throw new Error("useStatus must be used inside StatusProvider");
  return value;
}
