"use client";

import { useSyncExternalStore } from "react";
import { ChatWindow } from "@/components/chat-window";

/** The chat token sits after the # of the link, which browsers never send to a server. */
function useToken(): string | null {
  return useSyncExternalStore(
    (changed) => {
      window.addEventListener("hashchange", changed);
      return () => window.removeEventListener("hashchange", changed);
    },
    () => window.location.hash.slice(1),
    () => null,
  );
}

export function ChatFromLink() {
  const token = useToken();
  return (
    <main className="mx-auto h-dvh w-full max-w-2xl sm:border-x sm:border-line">
      {token !== null && <ChatWindow key={token} token={token} />}
    </main>
  );
}
