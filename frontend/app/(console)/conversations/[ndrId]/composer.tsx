"use client";

import { useRef, useState } from "react";
import { BUTTON, FIELD } from "@/components/ui";
import { ApiError, send } from "@/lib/api";
import { explain } from "@/lib/labels";

export function Composer({ ndrId, onSent }: { ndrId: string; onSent: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Kept until the message is saved, so that trying again after a lost connection cannot send it twice.
  const pending = useRef<{ id: string; text: string } | null>(null);

  async function submit() {
    const wanted = text.trim();
    if (!wanted || busy) return;
    if (pending.current?.text !== wanted) pending.current = { id: crypto.randomUUID(), text: wanted };
    setBusy(true);
    setError("");
    try {
      await send(`/operations/conversations/${encodeURIComponent(ndrId)}/messages`, {
        text: wanted,
        client_id: pending.current.id,
      });
      pending.current = null;
      setText("");
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(code ? explain(code) : "It is not clear whether this was sent. Send it again: it cannot arrive twice.");
    } finally {
      setBusy(false);
      onSent();
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
      className="border-t border-line bg-surface px-4 py-3 sm:px-6"
    >
      {error && (
        <p role="alert" className="mb-2 text-sm font-medium text-bad">
          {error}
        </p>
      )}
      <div className="flex items-end gap-2">
        <textarea
          value={text}
          rows={2}
          maxLength={1000}
          aria-label="Message to the customer"
          placeholder="Write to the customer"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              void submit();
            }
          }}
          className={`resize-none ${FIELD}`}
        />
        <button type="submit" disabled={busy || !text.trim()} className={BUTTON}>
          {busy ? "Sending…" : "Send"}
        </button>
      </div>
      <p className="mt-2 text-xs text-muted">Never promise a refund, a discount or free delivery.</p>
    </form>
  );
}
