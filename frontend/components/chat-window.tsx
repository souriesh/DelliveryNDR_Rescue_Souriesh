"use client";

import { useEffect, useRef, useState } from "react";
import { type AddressPart, type Chat, type ChatMessage, request } from "@/lib/api";
import { listen } from "@/lib/live";
import { Bubbles } from "@/components/bubbles";
import { Icon } from "@/components/icons";
import { FIELD } from "@/components/ui";
import { Listen, Microphone } from "@/components/voice";

const PARTS: AddressPart[] = ["line1", "landmark", "pincode"];

const WHO = { bot: "Automatic assistant", team: "Our team replies here", ended: "Chat ended" };

/** The customer chat. Fills its parent, so the parent sets the size. */
export function ChatWindow({ token }: { token: string }) {
  const [chat, setChat] = useState<Chat | null>(null);
  const [problem, setProblem] = useState<"link" | "connection" | "send" | null>(null);
  const [busy, setBusy] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);

  // The backend sends the chat now, and again each time something changes.
  useEffect(
    () =>
      listen("/chat/live", { "X-Chat-Token": token }, {
        onData: (data) => {
          setChat(JSON.parse(data) as Chat);
          setProblem(null);
        },
        onProblem: ({ code }) => setProblem(code === "unknown_chat" || !token ? "link" : "connection"),
      }),
    [token],
  );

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
      // The open connection may already have brought something newer.
      setChat((old) => (lastId(updated) > lastId(old) ? updated : old));
      setProblem(null);
      return true;
    } catch {
      setProblem("send");
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!chat) {
    return (
      <div className="flex h-full items-center justify-center px-8 text-center text-muted">
        {problem === "link"
          ? "This link does not work. Please open the full link from your message."
          : problem === "connection"
            ? "We cannot connect right now. Trying again…"
            : "Loading…"}
      </div>
    );
  }

  return (
    <div lang={chat.language === "hinglish" ? "hi-Latn" : chat.language} className="flex h-full flex-col bg-chat">
      <header className="flex items-center gap-3 bg-chat-green px-4 py-2.5 text-white">
        <span aria-hidden="true" className="flex size-10 items-center justify-center rounded-full bg-white text-chat-green">
          <Icon name="parcel" />
        </span>
        <div>
          <h1 className="leading-5 font-semibold">Dellivery</h1>
          <p lang="en" className="text-xs">
            {WHO[chat.status]}
          </p>
        </div>
      </header>

      <div ref={scroller} className="flex-1 overflow-y-auto px-3 pb-4 sm:px-5">
        <Bubbles
          messages={chat.messages.map((message) => ({
            ...message,
            ours: message.sender === "customer",
            key: message.sender,
          }))}
          lang={chat.language}
          body={({ body }) => <WithLinks text={body} />}
          below={({ id, sender }) => sender === "bot" && <Listen token={token} id={id} label={chat.labels.listen} />}
        />
        {chat.thinking && <Typing />}

        <div className="mt-3 space-y-3">
          {chat.address_form && (
            <AddressFields key={count} form={chat.address_form} send={send} label={chat.labels.send} busy={busy} />
          )}
          {chat.slots.length > 0 && <Slots slots={chat.slots} send={send} busy={busy} />}
          {chat.choices.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {chat.choices.map(({ value, label }) => (
                <button key={value} type="button" disabled={busy} onClick={() => send({ type: "choice", value })} className={CHIP}>
                  {label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {problem && (
        <p role="alert" className="bg-bad-soft px-5 py-2 text-sm text-bad">
          {problem === "send" ? "That was not sent. Please try again." : "We cannot connect right now. Trying again…"}
        </p>
      )}
      {chat.status !== "ended" && <TextBox token={token} chat={chat} send={send} busy={busy} />}
    </div>
  );
}

export const SEND =
  "flex size-11 shrink-0 items-center justify-center rounded-full bg-chat-green text-white disabled:opacity-50";
const CHIP =
  "rounded-lg bg-background px-4 py-2.5 text-sm font-medium text-chat-green shadow-xs enabled:hover:bg-side disabled:opacity-50";

function Typing() {
  return (
    <div className="mt-3 flex">
      <p className="flex gap-1 rounded-lg rounded-tl-none bg-background px-3.5 py-3 shadow-xs">
        <span className="sr-only">…</span>
        {[0, 1, 2].map((dot) => (
          <span
            key={dot}
            className="size-1.5 animate-[typing_1.2s_infinite] rounded-full bg-muted"
            style={{ animationDelay: `${dot * 0.15}s` }}
          />
        ))}
      </p>
    </div>
  );
}

/** One row for each day. A label is "Monday, 28 December, morning" in the customer's language. */
function Slots({
  slots,
  send,
  busy,
}: {
  slots: Chat["slots"];
  send: (message: ChatMessage) => Promise<boolean>;
  busy: boolean;
}) {
  const days = [...new Set(slots.map(({ date }) => date))];
  const cut = (label: string) => label.lastIndexOf(", ");
  return (
    <div className="max-w-sm divide-y divide-line rounded-lg bg-background shadow-xs">
      {days.map((day) => {
        const options = slots.filter(({ date }) => date === day);
        return (
          <div key={day} className="px-4 py-3">
            <p className="mb-2 text-sm font-semibold">{options[0].label.slice(0, cut(options[0].label))}</p>
            <div className="grid grid-cols-3 gap-2">
              {options.map(({ date, slot, label }) => (
                <button
                  key={slot}
                  type="button"
                  disabled={busy}
                  aria-label={label}
                  onClick={() => send({ type: "slot", date, slot })}
                  className="rounded border border-line px-1 py-2 text-sm font-medium text-chat-green first-letter:uppercase enabled:hover:bg-side disabled:opacity-50"
                >
                  {label.slice(cut(label) + 2)}
                </button>
              ))}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function lastId(chat: Chat | null): number {
  return chat?.messages.at(-1)?.id ?? 0;
}

function TextBox({
  token,
  chat: { labels, voice },
  send,
  busy,
}: {
  token: string;
  chat: Chat;
  send: (message: ChatMessage) => Promise<boolean>;
  busy: boolean;
}) {
  const [text, setText] = useState("");

  async function submit(event: React.SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (text.trim() && (await send({ type: "text", text }))) setText("");
  }

  return (
    <form
      onSubmit={submit}
      className="relative flex items-center gap-2 px-3 pt-1 pb-[max(0.75rem,env(safe-area-inset-bottom))]"
    >
      <div className="composer min-w-0 flex-1 rounded-full bg-background px-4 shadow-xs">
        <input
          value={text}
          onChange={(event) => setText(event.target.value)}
          maxLength={1000}
          aria-label={labels.write}
          placeholder={labels.write}
          className="w-full bg-transparent py-2.5 text-base placeholder:text-muted"
        />
      </div>
      {voice && (
        <Microphone token={token} labels={labels} onText={(said) => setText((old) => `${old} ${said}`.trim().slice(0, 1000))} />
      )}
      <button type="submit" aria-label={labels.send} disabled={busy || !text.trim()} className={SEND}>
        <Icon name="send" className="size-5" />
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
    <form onSubmit={submit} className="max-w-sm space-y-3 rounded-lg bg-background p-4 shadow-xs">
      {PARTS.map((part) => (
        <label key={part} className="block text-sm font-medium first-letter:uppercase">
          {form.labels[part]}
          <input
            name={part}
            required
            maxLength={200}
            defaultValue={form.values[part]}
            inputMode={part === "pincode" ? "numeric" : undefined}
            className={`mt-1 font-normal ${FIELD}`}
          />
        </label>
      ))}
      <button type="submit" disabled={busy} className="w-full rounded bg-chat-green px-4 py-2 text-sm font-medium text-white disabled:opacity-50">
        {label}
      </button>
    </form>
  );
}

/** Only the bot sends links, but a customer's own text is shown the same way. */
function WithLinks({ text }: { text: string }) {
  return text.split(/(https:\/\/\S+)/).map((piece, index) =>
    piece.startsWith("https://") ? (
      <a key={index} href={piece} target="_blank" rel="noreferrer" className="text-accent-strong underline underline-offset-2">
        {piece}
      </a>
    ) : (
      piece
    ),
  );
}
