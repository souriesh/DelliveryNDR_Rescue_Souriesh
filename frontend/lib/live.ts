"use client";

import { ApiError, open } from "@/lib/api";

const SILENT_MS = 40_000; // the backend says something every 15 seconds
const LONGEST_WAIT_MS = 10_000;

type Handlers = {
  onData: (data: string) => void;
  onOpen?: () => void;
  /** The connection failed and is tried again, except when the backend refused it. */
  onProblem: (error: ApiError) => void;
};

/**
 * Keep one request open, over which the backend sends news. Returns a function that ends it.
 * Not EventSource, because that cannot send the chat token in a header. Closed while the tab is hidden,
 * as a browser allows only 6 open requests to one address.
 */
export function listen(path: string, headers: HeadersInit, { onData, onOpen, onProblem }: Handlers): () => void {
  let abort: AbortController | null = null;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let wait = 1000;

  async function connect() {
    const current = new AbortController();
    abort = current;
    let watchdog: ReturnType<typeof setTimeout> | undefined;
    const alive = () => {
      clearTimeout(watchdog);
      watchdog = setTimeout(() => current.abort("silent"), SILENT_MS);
    };
    try {
      alive();
      const response = await open(path, { headers, signal: current.signal });
      onOpen?.();
      const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
      let text = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        alive();
        wait = 1000;
        const events = (text + value).split("\n\n");
        text = events.pop()!;
        for (const event of events) if (event.startsWith("data: ")) onData(event.slice(6));
      }
      throw new ApiError("backend"); // the backend stopped
    } catch (error) {
      if (abort !== current) return; // ended on purpose
      const problem = error instanceof ApiError ? error : new ApiError("backend");
      onProblem(problem);
      if (problem.code && problem.code !== "too_many_open_pages") return;
      retry = setTimeout(connect, wait);
      wait = Math.min(wait * 2, LONGEST_WAIT_MS);
    } finally {
      clearTimeout(watchdog);
    }
  }

  function close() {
    clearTimeout(retry);
    const current = abort;
    abort = null;
    current?.abort();
  }

  function followTab() {
    close();
    if (!document.hidden) void connect();
  }

  followTab();
  document.addEventListener("visibilitychange", followTab);
  return () => {
    document.removeEventListener("visibilitychange", followTab);
    close();
  };
}

// News for the staff screens: which kind of data changed. Each screen then loads what it shows.

export type Topic = "chats" | "ingestion";
type Reload = () => void;

const screens = new Map<Reload, Topic | "both">();
const TOGETHER_MS = 500; // one save can come right after another

/** `reload` runs when this kind of data changed. */
export function onNews(topic: Topic | "both", reload: Reload): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const soon: Reload = () => {
    timer ??= setTimeout(() => {
      timer = undefined;
      reload();
    }, TOGETHER_MS);
  };
  screens.set(soon, topic);
  return () => {
    clearTimeout(timer);
    screens.delete(soon);
  };
}

export function tellScreens(topics: Topic[]) {
  for (const [reload, topic] of screens) if (topic === "both" || topics.includes(topic)) reload();
}
