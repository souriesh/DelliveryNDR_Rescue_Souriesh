"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ChatList } from "@/app/(console)/conversations/view/chat-list";
import { Composer } from "@/app/(console)/conversations/view/composer";
import { Control } from "@/app/(console)/conversations/view/control";
import { Details } from "@/app/(console)/conversations/view/details";
import { Avatar } from "@/components/avatar";
import { Bubbles } from "@/components/bubbles";
import { CustomerLink } from "@/components/customer-link";
import { Icon } from "@/components/icons";
import { Empty } from "@/components/ui";
import type { Conversation } from "@/lib/api";
import { INTENTS } from "@/lib/labels";
import { useOperatorName } from "@/lib/operator";
import { useLive } from "@/lib/use-api";

export function ConversationView() {
  const query = useSearchParams();
  const ndrId = query.get("ndr") ?? "";
  const list = new URLSearchParams(query);
  list.delete("ndr");
  return (
    <main className="flex min-h-0 flex-1">
      <nav aria-label="Chats" className="hidden min-h-0 w-80 shrink-0 flex-col border-r border-line lg:flex">
        <ChatList current={ndrId} />
      </nav>
      <OpenChat key={ndrId} ndrId={ndrId} back={`/conversations${list.size ? `?${list}` : ""}`} />
    </main>
  );
}

function OpenChat({ ndrId, back }: { ndrId: string; back: string }) {
  const me = useOperatorName();
  const [info, setInfo] = useState(false); // only on smaller screens: a wide one always shows it
  const { data: chat, failed, reload } = useLive<Conversation>(
    `/operations/conversations/${encodeURIComponent(ndrId)}`,
    "chats",
  );

  if (!chat) {
    return (
      <div className="flex-1">
        {failed ? (
          <Empty title="This chat could not be loaded">
            There may be no chat for {ndrId} yet. Open it under Failed deliveries to start one.
          </Empty>
        ) : (
          <Empty title="Loading chat…" />
        )}
      </div>
    );
  }
  const mine = chat.agent === "operator" && !!me && chat.owner === me;

  return (
    <>
      <section aria-label="Chat" className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-line px-3 py-2 sm:px-4">
          <Link href={back} aria-label="All chats" className="-ml-1 rounded p-1.5 hover:bg-soft lg:hidden">
            <Icon name="back" />
          </Link>
          <Avatar name={chat.customer_name || "?"} />
          <div className="mr-auto min-w-0">
            <h1 className="truncate leading-5 font-semibold">{chat.customer_name || "No name"}</h1>
            <p className="truncate text-xs text-muted">
              {chat.brand} · {chat.awb}
            </p>
          </div>
          {chat.status !== "opted_out" && <CustomerLink ndrId={ndrId} />}
          <button
            type="button"
            aria-label="Details"
            aria-expanded={info}
            onClick={() => setInfo(!info)}
            className="rounded p-1.5 hover:bg-soft xl:hidden"
          >
            <Icon name="info" className={`size-5 ${info ? "text-accent-strong" : ""}`} />
          </button>
        </header>
        <Control chat={chat} mine={mine} onChange={reload} />
        {failed && (
          <p role="alert" className="bg-bad-soft px-6 py-2 text-sm text-bad">
            The connection was lost, so this may be out of date. Trying again…
          </p>
        )}
        <div className={`min-h-0 flex-1 flex-col ${info ? "hidden xl:flex" : "flex"}`}>
          <Thread chat={chat} />
          {mine && <Composer ndrId={ndrId} language={chat.language} onSent={reload} />}
        </div>
        {info && (
          <div className="min-h-0 flex-1 overflow-y-auto xl:hidden">
            <Details chat={chat} mine={mine} onChange={reload} />
          </div>
        )}
      </section>
      <div className="hidden w-84 shrink-0 overflow-y-auto border-l border-line xl:block">
        <Details chat={chat} mine={mine} onChange={reload} />
      </div>
    </>
  );
}

/** The customer on the left, us on the right, like in any inbox. */
function Thread({ chat }: { chat: Conversation }) {
  const scroller = useRef<HTMLDivElement>(null);
  const count = chat.messages.length;
  useEffect(() => {
    // Only the chat scrolls, never the page around it.
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [count]);

  return (
    <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto bg-chat px-3 pb-4 sm:px-6">
      <Bubbles
        messages={chat.messages.map((message) => ({
          ...message,
          ours: message.sender !== "customer",
          key: `${message.sender} ${message.operator}`,
        }))}
        lang={chat.language}
        name={({ sender, operator }) =>
          sender !== "customer" && (
            <p className={`text-xs font-semibold ${sender === "bot" ? "text-chat-green" : "text-human"}`}>
              {sender === "bot" ? "Assistant" : (operator ?? "Staff")}
            </p>
          )
        }
        body={({ body }) => body}
        below={({ intent }) =>
          intent && <p className="mt-1 text-xs text-muted">Understood as: {INTENTS[intent] ?? intent}</p>
        }
      />
    </div>
  );
}
