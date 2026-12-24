"use client";

import { useState } from "react";
import { NameForm } from "@/components/name-form";
import { RelativeTime } from "@/components/time";
import { BUTTON, QUIET_BUTTON } from "@/components/ui";
import { ApiError, type Conversation, send } from "@/lib/api";
import { explain } from "@/lib/labels";
import { useOperatorName } from "@/lib/operator";

const LOOKS = {
  assistant: "bg-accent-soft",
  waiting: "bg-bad-soft",
  operator: "bg-human-soft",
  off: "bg-line/40",
};

/** Who has the chat, and the buttons to change that. The backend decides whether a change is allowed. */
export function Control({ chat, mine, onChange }: { chat: Conversation; mine: boolean; onChange: () => void }) {
  const me = useOperatorName();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function act(action: "take-over" | "release", body: object) {
    setBusy(true);
    setError("");
    try {
      await send(`/operations/conversations/${encodeURIComponent(chat.ndr_id)}/${action}`, body);
    } catch (problem) {
      const code = problem instanceof ApiError ? problem.code : undefined;
      setError(code ? explain(code) : "It is not clear whether this worked. Check who has the chat.");
    } finally {
      setBusy(false);
      onChange();
    }
  }

  const theirs = chat.agent === "operator" && !mine;
  const canTake = chat.status !== "opted_out" && !mine;

  return (
    <div className={`border-b border-line px-4 py-3 text-sm sm:px-6 ${LOOKS[chat.agent]}`}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="min-w-52 flex-1">{sentence(chat, mine)}</p>
        <div className="flex flex-wrap gap-2">
          {canTake && !me && (
            <div>
              <p className="mb-1.5">To take over, enter your name:</p>
              <NameForm />
            </div>
          )}
          {canTake && me && (
            <button
              type="button"
              disabled={busy}
              className={BUTTON}
              onClick={() => act("take-over", theirs ? { from_owner: chat.owner } : {})}
            >
              {theirs ? `Take over from ${chat.owner}` : "Take over"}
            </button>
          )}
          {mine && (
            <>
              <button
                type="button"
                disabled={busy || !!chat.not_to_assistant}
                className={QUIET_BUTTON}
                onClick={() => act("release", { to: "assistant" })}
              >
                Give back to assistant
              </button>
              <button type="button" disabled={busy} className={QUIET_BUTTON} onClick={() => act("release", { to: "team" })}>
                {chat.status === "completed" ? "Close" : "Return to queue"}
              </button>
            </>
          )}
        </div>
      </div>
      {mine && chat.not_to_assistant && <p className="mt-2 text-muted">{explain(chat.not_to_assistant)}</p>}
      {error && (
        <p role="alert" className="mt-2 font-medium text-bad">
          {error}
        </p>
      )}
    </div>
  );
}

function sentence(chat: Conversation, mine: boolean): React.ReactNode {
  if (chat.status === "opted_out") return "The customer said STOP. Nobody can message them any more.";
  switch (chat.agent) {
    case "assistant":
      return "The assistant is answering this customer.";
    case "waiting":
      return (
        <>
          <strong className="font-semibold text-bad">Waiting for a person.</strong>{" "}
          {chat.handoff_reason ? explain(chat.handoff_reason) : "A colleague returned it to the queue."}
        </>
      );
    case "operator":
      return (
        <>
          <strong className="font-semibold text-human">
            {mine ? "You have this chat." : `${chat.owner} has this chat.`}
          </strong>{" "}
          The assistant is silent{chat.owned_since && " since "}
          {chat.owned_since && <RelativeTime value={chat.owned_since} />}.
        </>
      );
  }
  return "This chat is finished.";
}
