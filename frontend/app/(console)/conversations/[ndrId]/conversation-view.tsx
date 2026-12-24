"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef } from "react";
import { Composer } from "@/app/(console)/conversations/[ndrId]/composer";
import { Control } from "@/app/(console)/conversations/[ndrId]/control";
import { Details } from "@/app/(console)/conversations/[ndrId]/details";
import { AgentTag } from "@/app/(console)/conversations/chat-status";
import { DateTime, RelativeTime } from "@/components/time";
import { Empty } from "@/components/ui";
import type { Conversation, ConversationList } from "@/lib/api";
import { INTENTS } from "@/lib/labels";
import { useOperatorName } from "@/lib/operator";
import { useLive } from "@/lib/use-api";

export function ConversationView() {
  const { ndrId } = useParams<{ ndrId: string }>();
  const me = useOperatorName();
  const { data: chat, failed, reload } = useLive<Conversation>(
    `/operations/conversations/${encodeURIComponent(ndrId)}`,
    2000,
  );

  if (!chat || chat.ndr_id !== ndrId) {
    return (
      <main className="px-4 sm:px-8">
        {failed ? (
          <Empty title="This conversation could not be loaded">
            There may be no chat for {ndrId} yet. Open the NDR under Failed deliveries to start one.
          </Empty>
        ) : (
          <Empty title="Loading conversation…" />
        )}
      </main>
    );
  }
  const mine = chat.agent === "operator" && !!me && chat.owner === me;

  return (
    <main className="grid flex-1 xl:h-[calc(100dvh-3.8rem)] xl:grid-cols-[17rem_minmax(0,1fr)_23rem] xl:overflow-hidden">
      <Others current={ndrId} />
      <section aria-label="Chat" className="flex min-h-0 flex-col border-line xl:border-x">
        <header className="border-b border-line bg-surface px-4 py-3 sm:px-6">
          <Link href="/conversations" className="text-sm text-accent-strong underline underline-offset-2 xl:hidden">
            All conversations
          </Link>
          <h1 className="text-lg font-semibold tracking-tight">{chat.customer_name || "No name"}</h1>
          <p className="text-sm text-muted">
            {chat.brand} · AWB <span className="font-mono">{chat.awb}</span>
          </p>
        </header>
        <Control chat={chat} mine={mine} onChange={reload} />
        {failed && (
          <p role="alert" className="bg-bad-soft px-6 py-2 text-sm text-bad">
            The connection was lost, so this may be out of date. Trying again…
          </p>
        )}
        <Thread chat={chat} />
        {mine && <Composer key={ndrId} ndrId={ndrId} onSent={reload} />}
      </section>
      <Details chat={chat} mine={mine} onChange={reload} />
    </main>
  );
}

/** The latest chats, to move between them without going back to the table. */
function Others({ current }: { current: string }) {
  const { data } = useLive<ConversationList>("/operations/conversations?limit=30", 4000);
  return (
    <nav aria-label="Latest conversations" className="hidden overflow-y-auto bg-surface xl:block">
      <Link href="/conversations" className="block border-b border-line px-4 py-3 text-sm text-accent-strong underline underline-offset-2">
        All conversations
      </Link>
      <ul className="divide-y divide-line">
        {data?.items.map((chat) => (
          <li key={chat.ndr_id}>
            <Link
              href={`/conversations/${chat.ndr_id}`}
              aria-current={chat.ndr_id === current ? "page" : undefined}
              className="block px-4 py-3 text-sm hover:bg-accent-soft/50 aria-[current]:bg-accent-soft"
            >
              <span className="flex items-baseline justify-between gap-2">
                <span className="truncate font-medium">{chat.customer_name || "No name"}</span>
                <span className="text-xs text-muted">
                  <RelativeTime value={chat.last_message_at} />
                </span>
              </span>
              <span className="mt-0.5 block truncate text-muted">{chat.last_message}</span>
              <span className="mt-1.5 block">
                <AgentTag chat={chat} />
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

const BUBBLES = {
  customer: "rounded-bl-md border border-line bg-surface",
  bot: "rounded-br-md bg-accent-soft",
  operator: "rounded-br-md bg-human-soft",
};

function Thread({ chat }: { chat: Conversation }) {
  const scroller = useRef<HTMLDivElement>(null);
  const count = chat.messages.length;
  useEffect(() => {
    // Only the chat scrolls, never the page around it.
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [count]);

  return (
    <div ref={scroller} className="max-h-[70dvh] min-h-80 flex-1 overflow-y-auto px-4 py-5 sm:px-6 xl:max-h-none xl:min-h-0">
      <ol aria-live="polite" className="space-y-4">
        {chat.messages.map(({ id, sender, operator, body, intent, at }) => (
          <li key={id} className={`flex flex-col ${sender === "customer" ? "items-start" : "items-end"}`}>
            <p
              lang={chat.language === "hinglish" ? "hi-Latn" : chat.language}
              className={`max-w-[80%] rounded-2xl px-4 py-2.5 text-[0.9375rem] break-words whitespace-pre-line ${BUBBLES[sender]}`}
            >
              {body}
            </p>
            <p className="mt-1 px-1 text-xs text-muted">
              <span className={sender === "operator" ? "font-medium text-human" : ""}>
                {sender === "customer" ? "Customer" : sender === "bot" ? "Assistant" : (operator ?? "Operator")}
              </span>{" "}
              · <DateTime value={at} />
              {intent && ` · Understood as: ${INTENTS[intent] ?? intent}`}
            </p>
          </li>
        ))}
      </ol>
    </div>
  );
}
