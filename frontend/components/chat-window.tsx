"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { type AddressPart, ApiError, type Chat, type ChatMessage, request } from "@/lib/api";

const REFRESH_MS = 1500;
const PARTS: AddressPart[] = ["line1", "landmark", "pincode"];

/** The customer chat. Fills its parent, so the parent sets the size. */
export function ChatWindow({ token }: { token: string }) {
  const [chat, setChat] = useState<Chat | null>(null);
  const [problem, setProblem] = useState<"link" | "connection" | null>(null);
  const [busy, setBusy] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      setChat(await request<Chat>("/chat", { headers: { "X-Chat-Token": token } }));
      setProblem(null);
    } catch (error) {
      const unknown = error instanceof ApiError && (error.code === "unknown_chat" || !token);
      setProblem(unknown ? "link" : "connection");
    }
  }, [token]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    async function loop() {
      if (!document.hidden) await load();
      if (!stopped) timer = setTimeout(loop, REFRESH_MS);
    }
    void loop();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [load]);

  const count = chat?.messages.length;
  useEffect(() => {
    // Only the chat scrolls, never the page around it.
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [count, chat?.thinking]);

  /** Returns whether the message was saved, so that the text box is only cleared then. */
  async function send(message: ChatMessage): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    try {
      const updated = await request<Chat>("/chat/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Chat-Token": token },
        body: JSON.stringify(message),
      });
      setChat(updated);
      setProblem(null);
      return true;
    } catch {
      setProblem("connection");
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!chat) {
    return (
      <div className="px-6 py-24 text-center">
        <p className="text-muted">
          {problem === "link"
            ? "This link does not work. Please open the full link from your message."
            : problem === "connection"
              ? "We cannot connect right now. Trying again…"
              : "Loading…"}
        </p>
      </div>
    );
  }

  const chip =
    "rounded-full border border-accent bg-surface px-4 py-2.5 text-accent-strong hover:bg-accent-soft disabled:opacity-50";

  return (
    <div lang={chat.language === "hinglish" ? "hi-Latn" : chat.language} className="flex h-full flex-col text-base">

      <div ref={scroller} className="flex-1 overflow-y-auto px-4 py-5">
        <ol aria-live="polite" className="space-y-3">
          {chat.messages.map(({ id, sender, body }) => (
            <li key={id} className={`flex ${sender === "customer" ? "justify-end" : ""}`}>
              <p
                className={`max-w-[85%] rounded-2xl px-4 py-2.5 break-words whitespace-pre-line ${
                  sender === "customer" ? "rounded-br-md bg-accent text-white" : "rounded-bl-md bg-accent-soft"
                }`}
              >
                <WithLinks text={body} />
              </p>
            </li>
          ))}
        </ol>
        {chat.thinking && <p className="mt-3 animate-pulse text-muted motion-reduce:animate-none">•••</p>}

        <div className="mt-4 space-y-4">
          {chat.address_form && (
            <AddressFields key={count} form={chat.address_form} send={send} label={chat.labels.send} busy={busy} />
          )}
          {chat.slots.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {chat.slots.map(({ date, slot, label }) => (
                <button key={label} type="button" disabled={busy} onClick={() => send({ type: "slot", date, slot })} className={chip}>
                  {label}
                </button>
              ))}
            </div>
          )}
          {chat.choices.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {chat.choices.map(({ value, label }) => (
                <button key={value} type="button" disabled={busy} onClick={() => send({ type: "choice", value })} className={chip}>
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {problem && (
        <p role="alert" className="bg-bad-soft px-5 py-2 text-sm text-bad">
          We cannot connect right now. Trying again…
        </p>
      )}
      {chat.status !== "ended" && <TextBox labels={chat.labels} send={send} busy={busy} />}
    </div>
  );
}

function TextBox({
  labels,
  send,
  busy,
}: {
  labels: Chat["labels"];
  send: (message: ChatMessage) => Promise<boolean>;
  busy: boolean;
}) {
  const [text, setText] = useState("");

  async function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (text.trim() && (await send({ type: "text", text }))) setText("");
  }

  return (
    <form onSubmit={submit} className="flex gap-2 border-t border-line p-3">
      <input
        value={text}
        onChange={(event) => setText(event.target.value)}
        maxLength={1000}
        aria-label={labels.write}
        placeholder={labels.write}
        className="min-w-0 flex-1 rounded-full border border-line bg-surface px-4 py-2.5"
      />
      <button
        type="submit"
        disabled={busy || !text.trim()}
        className="rounded-full bg-accent px-5 font-medium text-white disabled:opacity-50"
      >
        {labels.send}
      </button>
    </form>
  );
}

function AddressFields({
  form,
  send,
  label,
  busy,
}: {
  form: NonNullable<Chat["address_form"]>;
  send: (message: ChatMessage) => Promise<boolean>;
  label: string;
  busy: boolean;
}) {
  function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget)) as Record<AddressPart, string>;
    void send({ type: "address", ...values });
  }

  return (
    <form onSubmit={submit} className="space-y-3 rounded-2xl border border-line p-4">
      {PARTS.map((part) => (
        <label key={part} className="block text-sm first-letter:uppercase">
          {form.labels[part]}
          <input
            name={part}
            required
            maxLength={200}
            defaultValue={form.values[part]}
            inputMode={part === "pincode" ? "numeric" : undefined}
            className="mt-1 w-full rounded-md border border-line bg-surface px-3 py-2.5 text-base"
          />
        </label>
      ))}
      <button type="submit" disabled={busy} className="rounded-md bg-accent px-5 py-2.5 font-medium text-white disabled:opacity-50">
        {label}
      </button>
    </form>
  );
}

/** Only the bot sends links, but a customer's own text is shown the same way. */
function WithLinks({ text }: { text: string }) {
  return text.split(/(https:\/\/\S+)/).map((piece, index) =>
    piece.startsWith("https://") ? (
      <a key={index} href={piece} target="_blank" rel="noreferrer" className="underline underline-offset-2">
        {piece}
      </a>
    ) : (
      piece
    ),
  );
}
