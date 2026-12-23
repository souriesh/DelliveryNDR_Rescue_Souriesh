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
    <main className="mx-auto flex h-dvh w-full max-w-lg flex-col">
      <h1 className="bg-band px-5 py-4 font-semibold text-band-ink">Dellivery</h1>
      <div className="min-h-0 flex-1">{token !== null && <ChatWindow key={token} token={token} />}</div>
    </main>
  );
}
