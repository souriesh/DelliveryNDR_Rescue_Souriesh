"use client";

import { useRef, useState } from "react";
import { SEND } from "@/components/chat-window";
import { Icon } from "@/components/icons";
import { ApiError, send } from "@/lib/api";
import { explain, LANGUAGES } from "@/lib/labels";
import { REPLIES } from "@/lib/replies";

export function Composer({
  ndrId,
  language,
  onSent,
}: {
  ndrId: string;
  language: string;
  onSent: () => void;
}) {
  const box = useRef<HTMLTextAreaElement>(null);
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
      className="border-t border-line bg-side px-3 pt-2 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:px-4"
    >
      {error && (
        <p role="alert" className="mb-2 text-sm font-medium text-bad">
          {error}
        </p>
      )}
      <div
        role="group"
        aria-label={`Ready-made replies in ${LANGUAGES[language] ?? "English"}`}
        className="mb-2 flex scrollbar-none gap-2 overflow-x-auto py-0.5"
      >
        {REPLIES.map(({ name, text: words }) => (
          <button
            key={name}
            type="button"
            title={words[language] ?? words.en}
            onClick={() => {
              const reply = words[language] ?? words.en;
              setText((old) => (old.trim() ? `${old.trimEnd()} ${reply}` : reply).slice(0, 1000));
              box.current?.focus();
            }}
            className="shrink-0 rounded border border-line bg-background px-2.5 py-1 text-xs font-medium hover:bg-soft"
          >
            {name}
          </button>
        ))}
      </div>
      <div className="flex items-end gap-2">
        <textarea
          ref={box}
          value={text}
          rows={1}
          maxLength={1000}
          aria-label="Message to the customer"
          placeholder="Write a message"
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault();
              void submit();
            }
          }}
          className="field-sizing-content max-h-40 min-h-11 min-w-0 flex-1 resize-none rounded-lg border border-line bg-background px-3 py-2.5 text-base placeholder:text-muted sm:text-[0.9375rem]"
        />
        <button type="submit" disabled={busy || !text.trim()} aria-label={busy ? "Sending" : "Send"} className={SEND}>
          <Icon name="send" className="size-5" />
        </button>
      </div>
      <p className="mt-2 px-1 text-xs text-muted">
        The buttons fill in a reply in {LANGUAGES[language] ?? "English"}. Never promise a refund, a discount or free delivery.
      </p>
    </form>
  );
}
