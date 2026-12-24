"use client";

import Link from "next/link";
import { useState } from "react";
import { ChatWindow } from "@/components/chat-window";
import { ApiError, request } from "@/lib/api";
import { explain } from "@/lib/labels";

/** The customer's side of the chat. The pilot has no SMS or WhatsApp, so staff play the customer here. */
export function CustomerChat({ ndrId }: { ndrId: string }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function start() {
    setBusy(true);
    setError("");
    try {
      const chat = await request<{ token: string }>("/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ndr_id: ndrId }),
      });
      setToken(chat.token);
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(code ? explain(code) : "The chat could not be started. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h2 className="font-semibold">Try the chat as the customer</h2>
      <p className="mt-1 text-muted">
        This is what the customer sees. Write as the customer to try it: choices they confirm are really
        written to the TMS.
      </p>
      {token ? (
        <>
          <div className="mt-3 h-[36rem] overflow-hidden rounded-lg border border-line">
            <ChatWindow token={token} />
          </div>
          <Link
            href={`/conversations/${ndrId}`}
            className="mt-2 mr-5 inline-block text-accent-strong underline underline-offset-2"
          >
            Open as operations
          </Link>
          <a
            href={`/chat#${token}`}
            target="_blank"
            className="mt-2 inline-block text-accent-strong underline underline-offset-2"
          >
            Open as the customer sees it
          </a>
        </>
      ) : (
        <button
          type="button"
          onClick={start}
          disabled={busy}
          className="mt-3 rounded-md bg-accent px-4 py-2.5 font-medium text-white hover:brightness-110 disabled:opacity-50"
        >
          {busy ? "Opening…" : "Open the chat"}
        </button>
      )}
      {error && (
        <p role="alert" className="mt-2 font-medium text-bad">
          {error}
        </p>
      )}
    </section>
  );
}
